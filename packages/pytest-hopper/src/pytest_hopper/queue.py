"""Queue mode: workers share one suite by claiming whole files from a coordinator.

Each worker collects the full suite once and stays in one pytest session. It
replaces pytest's run loop with one that claims a file, runs it, reports every
test's outcome and claims the next, until the coordinator says every file in
the build is accounted for.

Fixture lifetimes follow from ``nextitem``: pytest tears down every fixture the
next item does not share. The runner claims the next file *before* running the
last test it holds, so session fixtures survive from one file to the next. It
only passes ``nextitem=None`` when no work is left to claim.
"""

from __future__ import annotations

import contextlib
import platform
import sys
import threading
import time
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from . import manifest as manifest_mod
from .client import Client, Conflict, HopperError, Unavailable

RETRYABLE = frozenset({"failed", "error"})


@dataclass
class _Slot:
    item: pytest.Item
    lease: str
    path: str


@dataclass
class _Outcome:
    outcome: str | None = None
    duration: float = 0.0


# eq=False keeps the default identity hash: pytest before 9 hashes plugins.
@dataclass(eq=False)
class QueueRunner:
    client: Client
    durations: Mapping[str, float]
    status: dict[str, Any] | None = None
    ran_tests: int = 0
    ran_files: int = 0
    # Time the test thread spent blocked on claims and reports, and the part
    # of it spent waiting for other workers' files when none were free.
    blocked_s: float = 0.0
    waited_s: float = 0.0
    # Keyed by lease too: if this worker's lease on a file expires while it
    # runs it and it is granted the same file again, the two runs must not
    # overwrite each other's outcomes.
    _outcomes: dict[tuple[str, str], _Outcome] = field(default_factory=dict)
    _running: _Slot | None = None
    _held: set[str] = field(default_factory=set)
    _lease_tests: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _stop: threading.Event = field(default_factory=threading.Event)
    _heartbeat_s: float = 5.0

    # -- pytest hooks ------------------------------------------------------

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> bool:
        if session.testsfailed and not session.config.option.continue_on_collection_errors:
            raise session.Interrupted(f"{session.testsfailed} error(s) during collection")
        if session.config.option.collectonly:
            return True
        try:
            self._join(session.items)
            heartbeat = threading.Thread(target=self._beat, name="hopper-heartbeat", daemon=True)
            heartbeat.start()
            try:
                self._run(session)
            finally:
                self._stop.set()
                self._release_held()
            self._finish()
        except Unavailable as exc:
            pytest.exit(f"hopper: {exc}. Test coverage for this build cannot be confirmed.", returncode=3)
        except Conflict as exc:
            pytest.exit(f"hopper: {exc}", returncode=4)
        except HopperError as exc:
            pytest.exit(f"hopper: {exc}", returncode=3)
        return True

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        slot = self._running
        if slot is None or slot.item.nodeid != report.nodeid:
            return
        o = self._outcomes.setdefault((slot.lease, report.nodeid), _Outcome())
        o.duration += report.duration
        xfail = hasattr(report, "wasxfail")
        if report.when == "setup":
            if report.failed:
                o.outcome = "error"
            elif report.skipped:
                o.outcome = "xfailed" if xfail else "skipped"
        elif report.when == "call":
            if report.failed:
                o.outcome = "failed"
            elif report.skipped:
                o.outcome = "xfailed" if xfail else "skipped"
            else:
                o.outcome = "xpassed" if xfail else "passed"
        elif report.failed and o.outcome not in RETRYABLE:
            o.outcome = "error"

    # -- the loop ----------------------------------------------------------

    def _join(self, items: list[pytest.Item]) -> None:
        self._items = {item.nodeid: item for item in items}
        self._order = {item.nodeid: i for i, item in enumerate(items)}
        manifest = manifest_mod.build(self._items, self.durations)
        environment = {
            "python": platform.python_version(),
            "implementation": sys.implementation.name,
            "platform": sys.platform,
            "pytest": pytest.__version__,
        }
        joined = self.client.join(manifest.to_json(), environment)
        self._heartbeat_s = max(0.2, joined.get("heartbeat_ms", 5000) / 1000)

    def _run(self, session: pytest.Session) -> None:
        queue: deque[_Slot] = deque()
        left: dict[tuple[str, str], int] = {}
        complete = False

        def claim(block: bool) -> bool:
            nonlocal complete
            while True:
                start = time.monotonic()
                answer = self.client.claim()
                self.blocked_s += time.monotonic() - start
                kind = answer.get("kind")
                if kind == "lease":
                    self._accept(answer["lease"], queue, left)
                    return True
                if kind == "complete":
                    complete = True
                    return False
                if kind != "wait":
                    raise HopperError(f"unexpected claim answer {kind!r}")
                if not block:
                    return False
                # Other workers still hold files. Wait: if one of them dies its
                # lease expires and the file comes back to us.
                pause = answer.get("retry_ms", 500) / 1000
                time.sleep(pause)
                self.blocked_s += pause
                self.waited_s += pause

        while True:
            if not queue and (complete or not claim(block=True)):
                return
            slot = queue.popleft()
            if not queue and not complete:
                claim(block=False)
            nextitem = queue[0].item if queue else None
            self._running = slot
            try:
                slot.item.config.hook.pytest_runtest_protocol(item=slot.item, nextitem=nextitem)
            finally:
                self._running = None
            self.ran_tests += 1
            key = (slot.lease, slot.path)
            left[key] -= 1
            if left[key] == 0:
                del left[key]
                self._report(slot.lease, slot.path)
            if session.shouldfail or session.shouldstop:
                # -x or --maxfail: stop this worker. Hand unstarted files back
                # so other workers can finish the build.
                reason = session.shouldfail or session.shouldstop
                if session.shouldfail:
                    raise session.Failed(reason)
                raise session.Interrupted(reason)

    def _accept(self, lease: dict[str, Any], queue: deque[_Slot], left: dict[tuple[str, str], int]) -> None:
        lease_id = lease["id"]
        with self._lock:
            self._held.add(lease_id)
        for f in lease["files"]:
            tests = sorted(f["tests"], key=lambda t: self._order.get(t, -1))
            unknown = [t for t in tests if t not in self._items]
            if unknown:
                raise HopperError(f"coordinator assigned tests this worker did not collect: {unknown[:3]}")
            self._lease_tests[(lease_id, f["path"])] = tests
            left[(lease_id, f["path"])] = len(tests)
            for t in tests:
                queue.append(_Slot(self._items[t], lease_id, f["path"]))

    def _report(self, lease: str, path: str) -> None:
        tests = self._lease_tests.pop((lease, path))
        results = []
        for t in tests:
            o = self._outcomes.pop((lease, t), None)
            # Every test that ran has an outcome; "error" is only a safe
            # default so a plugin bug fails the build instead of hiding a test.
            outcome = o.outcome if o and o.outcome else "error"
            results.append({"id": t, "outcome": outcome, "duration": round(o.duration if o else 0.0, 6)})
        start = time.monotonic()
        self.client.report(lease, path, results)
        self.blocked_s += time.monotonic() - start
        self.ran_files += 1
        if not any(k[0] == lease for k in self._lease_tests):
            with self._lock:
                self._held.discard(lease)

    def _finish(self) -> None:
        status = self.client.status()
        self.status = status
        totals = status.get("totals", {})
        if status.get("state") != "complete" or totals.get("missing", 1) != 0:
            raise HopperError(
                f"build is not complete after the queue drained ({totals.get('missing')} tests unaccounted for)"
            )

    # -- leases ------------------------------------------------------------

    def _beat(self) -> None:
        while not self._stop.wait(self._heartbeat_s):
            with self._lock:
                leases = sorted(self._held)
            if not leases:
                continue
            # A missed heartbeat only risks the lease expiring, after which
            # another worker may run the same file again. Never fatal.
            with contextlib.suppress(HopperError):
                self.client.heartbeat(leases)

    def _release_held(self) -> None:
        with self._lock:
            leases = sorted(self._held)
            self._held.clear()
        if leases:
            with contextlib.suppress(HopperError):  # They expire on their own.
                self.client.release(leases)


def summary_lines(runner: QueueRunner) -> list[str]:
    s = runner.status
    if not s:
        return []
    t = s.get("totals", {})
    lines = [
        f"hopper: build {s.get('build')} attempt {s.get('attempt')} complete: "
        f"{t.get('tests', 0)} tests accounted for across {s.get('workers', '?')} worker(s)",
        f"hopper: this worker ran {runner.ran_tests} tests in {runner.ran_files} file(s)",
        f"hopper: blocked {runner.blocked_s:.1f}s on the coordinator ({runner.waited_s:.1f}s of it waiting "
        f"for other workers' files), {runner.client.retries} request(s) retried",
    ]
    failed = t.get("failed", 0) + t.get("error", 0)
    if failed:
        lines.append(f"hopper: {failed} test(s) failed or errored across the build")
    return lines
