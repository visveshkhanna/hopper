"""Queue mode: workers share one suite by claiming whole files from a coordinator.

Each worker collects the full suite once and stays in one pytest session. It
replaces pytest's run loop with one that claims a file, runs it, reports every
test's outcome and claims the next, until the coordinator says every file in
the build is accounted for.

Fixture lifetimes follow from ``nextitem``: pytest tears down every fixture the
next item does not share. The runner claims the next file *before* running the
last test it holds, so session fixtures survive from one file to the next. It
only passes ``nextitem=None`` when no work is left to claim.

The coordinator may be a few hundred milliseconds away, and a suite can have
thousands of files, so the test thread never waits on a round trip it can avoid.
Background threads send reports, each taking every file finished since the last,
since a run of short files finishes faster than a round trip each. Another makes the next claim while
the last few tests held run, starting early enough to cover the measured claim
latency, and asks for enough work to cover the claim after it: files shorter
than a round trip come several to a lease.
"""

from __future__ import annotations

import contextlib
import os
import platform
import statistics
import sys
import threading
import time
from collections import deque
from collections.abc import Mapping
from concurrent import futures
from dataclasses import dataclass, field
from typing import Any

import pytest

from . import manifest as manifest_mod
from .client import Client, Conflict, HopperError, Unavailable
from .fixed import fixed_share

RETRYABLE = frozenset({"failed", "error"})
# How long, at most, an interrupted worker spends sending reports for files it
# already finished before handing the rest back.
_DRAIN_ON_STOP_S = 10.0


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
    match_by_position: bool = False
    # The CI shard this process runs on. Lets the coordinator refuse a second one.
    shard: str | None = None
    shards: int | None = None
    fixed_message: str | None = None
    # The build's name for a test to this worker's, where they differ. The
    # protocol uses the build's names; everything in here uses this worker's.
    renames: dict[str, str] = field(default_factory=dict)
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
    # Files of each lease whose results the coordinator does not have yet.
    _unreported: dict[str, int] = field(default_factory=dict)
    _lease_tests: dict[tuple[str, str], list[str]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _stop: threading.Event = field(default_factory=threading.Event)
    _heartbeat_s: float = 5.0
    # Separate threads, so a claim never queues behind a report. Reports are
    # independent and idempotent, so they need no order among themselves.
    _reporter: futures.ThreadPoolExecutor = field(
        default_factory=lambda: futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="hopper-report")
    )
    _claimer: futures.ThreadPoolExecutor = field(
        default_factory=lambda: futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="hopper-claim")
    )
    _reports: list[futures.Future[None]] = field(default_factory=list)
    # Finished files no request has taken yet.
    _unsent: list[dict[str, Any]] = field(default_factory=list)
    _claim: futures.Future[tuple[dict[str, Any], float]] | None = None
    # Seconds a claim takes, smoothed; starts from the join round trip.
    _claim_s: float = 0.5
    _ran_s: float = 0.0

    # -- pytest hooks ------------------------------------------------------

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> bool | None:
        if session.testsfailed and not session.config.option.continue_on_collection_errors:
            raise session.Interrupted(f"{session.testsfailed} error(s) during collection")
        if session.config.option.collectonly:
            return True
        try:
            self._join(session.items)
            if self.fixed_message is not None:
                if os.environ.get("HOPPER_LOADED_FILE"):
                    message = self.fixed_message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
                    print(f"::notice title=Hopper is splitting this run without its queue::{message}", flush=True)
                # Let pytest handle nextitem, fixture teardown and --maxfail.
                return None
            heartbeat = threading.Thread(target=self._beat, name="hopper-heartbeat", daemon=True)
            heartbeat.start()
            try:
                self._run(session)
                self._drain()
            finally:
                self._stop.set()
                self._shutdown_io()
                self._release_held()
            self._finish()
        except Unavailable as exc:
            pytest.exit(f"hopper: {exc}. Test coverage for this build cannot be confirmed.", returncode=3)
        except Conflict as exc:
            pytest.exit(f"hopper: {exc}", returncode=4)
        except HopperError as exc:
            pytest.exit(f"hopper: {exc}", returncode=3)
        return True

    def pytest_sessionfinish(self, session: pytest.Session) -> None:
        if self.fixed_message is not None and session.exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
            session.exitstatus = pytest.ExitCode.OK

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
        manifest = manifest_mod.build((item.nodeid for item in items), self.durations)
        environment = {
            "python": platform.python_version(),
            "implementation": sys.implementation.name,
            "platform": sys.platform,
            "pytest": pytest.__version__,
        }
        start = time.monotonic()
        joined = self.client.join(
            manifest.to_json(),
            environment,
            match_by_position=self.match_by_position,
            shard=self.shard,
            shards=self.shards,
        )
        if not isinstance(joined, dict) or joined.get("mode", "queue") not in ("queue", "static"):
            raise HopperError("unexpected join mode; check the coordinator version")
        if joined.get("mode") == "static":
            if self.shards is None:
                raise HopperError("unexpected fixed split; supply --hopper-shard and --hopper-shards")
            selected, self.fixed_message = fixed_share(joined, self.client, self._items)
            items[:] = [item for item in items if item.nodeid in selected]
            return
        if "files" in joined:
            raise HopperError("unexpected files in queue answer; check the coordinator version")
        self._claim_s = time.monotonic() - start
        self.renames = joined.get("renames") or {}
        self._build_names = {ours: theirs for theirs, ours in self.renames.items()}
        self._heartbeat_s = max(0.2, joined.get("heartbeat_ms", 5000) / 1000)

    def _run(self, session: pytest.Session) -> None:
        queue: deque[_Slot] = deque()
        left: dict[tuple[str, str], int] = {}
        complete = False

        def start_claim() -> None:
            if self._claim is None and not complete:
                self._claim = self._claimer.submit(self._timed_claim)

        def settle(block: bool) -> None:
            """Take the answer to the claim in flight (making one if none is), into the queue."""
            nonlocal complete
            while True:
                start_claim()
                assert self._claim is not None
                started = time.monotonic()
                answer, took = self._claim.result()
                self.blocked_s += time.monotonic() - started
                self._claim = None
                self._claim_s = 0.7 * self._claim_s + 0.3 * took
                kind = answer.get("kind")
                if kind == "lease":
                    self._accept(answer["lease"], queue, left)
                    return
                if kind == "complete":
                    complete = True
                    return
                if kind != "wait":
                    raise HopperError(f"unexpected claim answer {kind!r}")
                if not block:
                    return
                if self._reports:
                    # Files are still leased because our own reports have not
                    # landed: let them all land, then ask again, rather than
                    # spend a claim per report.
                    self._drain()
                    continue
                # Other workers still hold files. Wait: if one of them dies its
                # lease expires and the file comes back to us.
                pause = answer.get("retry_ms", 500) / 1000
                time.sleep(pause)
                self.blocked_s += pause
                self.waited_s += pause

        while True:
            self._check_reports()
            if not queue:
                if complete:
                    return
                settle(block=True)
                if not queue:
                    return
            slot = queue.popleft()
            if not complete and self._time_left(queue) <= 2 * self._claim_s:
                start_claim()
            if not queue and self._claim is not None:
                # The last test held: learn what comes next before it runs, so
                # nextitem keeps shared fixtures alive.
                settle(block=False)
            nextitem = queue[0].item if queue else None
            self._running = slot
            started = time.monotonic()
            try:
                slot.item.config.hook.pytest_runtest_protocol(item=slot.item, nextitem=nextitem)
            finally:
                self._running = None
            self._ran_s += time.monotonic() - started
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

    def _time_left(self, queue: deque[_Slot]) -> float:
        """Estimated seconds until the queue runs dry: recorded durations, else this run's mean."""
        mean = self._ran_s / self.ran_tests if self.ran_tests else 0.0
        total = 0.0
        for slot in queue:
            total += self.durations.get(slot.item.nodeid, mean)
            if total > 2 * self._claim_s:
                break
        return total

    def _timed_claim(self) -> tuple[dict[str, Any], float]:
        start = time.monotonic()
        # Enough work that the claim after this one can start, and finish, before it runs out.
        answer = self.client.claim(want_ms=round(2000 * self._claim_s))
        if answer.get("kind") == "lease":
            # Heartbeat it from the moment it is granted: the test thread may
            # take it only after a long test, and an unheartbeated lease
            # expires and goes to another worker, which runs the file again.
            with self._lock:
                self._held.add(answer["lease"]["id"])
        return answer, time.monotonic() - start

    def _accept(self, lease: dict[str, Any], queue: deque[_Slot], left: dict[tuple[str, str], int]) -> None:
        lease_id = lease["id"]
        with self._lock:
            self._held.add(lease_id)
            self._unreported[lease_id] = len(lease["files"])
        for f in lease["files"]:
            tests = sorted((self.renames.get(t, t) for t in f["tests"]), key=lambda t: self._order.get(t, -1))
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
            results.append(
                {"id": self._build_names.get(t, t), "outcome": outcome, "duration": round(o.duration if o else 0.0, 6)}
            )
        self.ran_files += 1
        with self._lock:
            self._unsent.append({"lease": lease, "file": path, "results": results})
        self._reports.append(self._reporter.submit(self._send_reports))

    def _send_reports(self) -> None:
        with self._lock:
            files, self._unsent = self._unsent, []
        if not files:
            return  # An earlier request took this file along.
        self.client.report(files)
        # Keep heartbeating a lease until the coordinator has all its results.
        with self._lock:
            for f in files:
                self._unreported[f["lease"]] -= 1
                if self._unreported[f["lease"]] == 0:
                    del self._unreported[f["lease"]]
                    self._held.discard(f["lease"])

    def _check_reports(self) -> None:
        """Raise the error of any report that failed; forget the ones that landed."""
        still = []
        for f in self._reports:
            if f.done():
                f.result()
            else:
                still.append(f)
        self._reports = still

    def _drain(self) -> None:
        started = time.monotonic()
        for f in self._reports:
            f.result()
        self._reports = []
        self.blocked_s += time.monotonic() - started

    def _shutdown_io(self) -> None:
        # On the success path everything is already sent. On an interrupt,
        # give finished files a moment to be reported, then hand the rest back.
        # A claim still in flight may yet be granted: wait for it, so its lease
        # (held from the moment it is granted) is released with the others
        # instead of idling until it expires.
        inflight = [*self._reports, *([self._claim] if self._claim else [])]
        futures.wait(inflight, timeout=_DRAIN_ON_STOP_S)
        self._reporter.shutdown(wait=False, cancel_futures=True)
        self._claimer.shutdown(wait=False, cancel_futures=True)
        self._claim = None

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
    if runner.fixed_message is not None:
        message = " ".join(runner.fixed_message.splitlines())
        return [f"hopper: this shard ran a fixed share without the queue. {message}"]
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
    if latencies := runner.client.latencies:
        lines.append(
            f"hopper: {len(latencies)} requests to the coordinator, median {statistics.median(latencies):.2f}s, "
            f"slowest {max(latencies):.2f}s"
        )
    if runner.renames:
        theirs, ours = next(iter(runner.renames.items()))
        lines.append(
            f"hopper: {len(runner.renames)} test(s) have other names here than in the build, "
            f"matched by position (such as {ours} for {theirs})"
        )
    failed = t.get("failed", 0) + t.get("error", 0)
    if failed:
        lines.append(f"hopper: {failed} test(s) failed or errored across the build")
    return lines
