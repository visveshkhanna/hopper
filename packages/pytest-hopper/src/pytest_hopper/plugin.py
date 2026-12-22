"""pytest entry point: options, static splitting, durations and queue mode."""

from __future__ import annotations

import importlib.util
import os
import socket
import sys
import uuid
from pathlib import Path

import pytest

from . import durations as durations_mod
from . import identity
from .client import Client
from .queue import QueueRunner, summary_lines
from .split import Algorithm, split

_RUNNER = pytest.StashKey[QueueRunner]()


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("hopper", "Hopper: split and queue tests across CI runners")

    # pytest-split's options, so a migration needs no workflow change. If
    # pytest-split is installed too it owns them and Hopper reads its values.
    if importlib.util.find_spec("pytest_split") is None:
        group.addoption("--splits", dest="splits", type=int, default=None, help="Number of groups to split into.")
        group.addoption("--group", dest="group", type=int, default=None, help="Group to run, from 1 to --splits.")
        group.addoption(
            "--splitting-algorithm",
            dest="splitting_algorithm",
            choices=[a.value for a in Algorithm],
            default=Algorithm.DURATION_BASED_CHUNKS.value,
            help="How to split: contiguous chunks (default) or least total duration.",
        )
        group.addoption(
            "--store-durations",
            dest="store_durations",
            action="store_true",
            help="Record test durations to --durations-path.",
        )
        group.addoption(
            "--durations-path",
            dest="durations_path",
            default=os.path.join(os.getcwd(), ".test_durations"),
            help="Durations file (default: .test_durations).",
        )

    group.addoption(
        "--hopper-queue",
        action="store_true",
        default=_env_flag("HOPPER_QUEUE"),
        help="Share the suite with other runners through a Hopper coordinator. Env: HOPPER_QUEUE=1.",
    )
    group.addoption("--hopper-url", default=os.environ.get("HOPPER_URL"), help="Coordinator URL. Env: HOPPER_URL.")
    group.addoption(
        "--hopper-build",
        default=os.environ.get("HOPPER_BUILD_ID"),
        help="Build ID shared by every runner of one test configuration. Env: HOPPER_BUILD_ID.",
    )
    group.addoption(
        "--hopper-worker",
        default=os.environ.get("HOPPER_WORKER_ID"),
        help="This pytest process's ID, unique within the build (default: host name and a random suffix). "
        "Env: HOPPER_WORKER_ID.",
    )
    group.addoption(
        "--hopper-shard",
        default=os.environ.get("HOPPER_SHARD"),
        help="Which CI shard this is, such as its matrix number. The coordinator refuses a second pytest run on "
        "the same shard, which would otherwise pass without running anything. Env: HOPPER_SHARD.",
    )
    group.addoption(
        "--hopper-shards",
        default=os.environ.get("HOPPER_SHARDS") or None,
        help="Number of runners. With --hopper-shard, accept a fixed split over the queue limit. Env: HOPPER_SHARDS.",
    )
    group.addoption(
        "--hopper-attempt",
        type=int,
        default=int(os.environ.get("HOPPER_ATTEMPT") or os.environ.get("GITHUB_RUN_ATTEMPT") or 1),
        help="A higher attempt retries failures and unfinished tests in a queue, or the whole fixed share. "
        "Env: HOPPER_ATTEMPT.",
    )
    group.addoption(
        "--hopper-timeout",
        type=float,
        default=float(os.environ.get("HOPPER_TIMEOUT") or 60),
        help="Seconds to keep retrying an unreachable coordinator before failing the run (default 60).",
    )
    group.addoption(
        "--hopper-match-by-position",
        action="store_true",
        default=_env_flag("HOPPER_MATCH_BY_POSITION"),
        help="Accept test names whose parameters differ between runners, such as a computed float, by matching "
        "them by position. Only safe if every runner collects them in the same order. "
        "Env: HOPPER_MATCH_BY_POSITION=1.",
    )


@pytest.hookimpl(trylast=True)
def pytest_configure(config: pytest.Config) -> None:
    opt = config.option
    if getattr(opt, "store_durations", False) and not config.pluginmanager.has_plugin("pytest_split"):
        config.pluginmanager.register(_DurationRecorder(Path(opt.durations_path)), "hopper-durations")
    # The GitHub Action checks this file, to catch a command whose pytest never saw Hopper's options.
    if (opt.hopper_queue or getattr(opt, "splits", None)) and (loaded := os.environ.get("HOPPER_LOADED_FILE")):
        Path(loaded).touch()
    shards = None
    if opt.hopper_shards is not None:
        raw = opt.hopper_shards
        if not raw.isascii() or not raw.isdecimal() or int(raw) < 1:
            raise pytest.UsageError("--hopper-shards (HOPPER_SHARDS) must be a positive whole number")
        shards = int(raw)
        shard = opt.hopper_shard
        if shard is not None and not (shard.isascii() and shard.isdecimal() and 1 <= int(shard) <= shards):
            raise pytest.UsageError(f"--hopper-shard must be a whole number between 1 and --hopper-shards ({shards})")
    if not opt.hopper_queue:
        return
    if getattr(opt, "splits", None):
        raise pytest.UsageError("--hopper-queue replaces --splits/--group; pass one or the other")
    if getattr(opt, "numprocesses", None) or getattr(opt, "tx", None) or getattr(opt, "dist", "no") != "no":
        raise pytest.UsageError("--hopper-queue does not work with pytest-xdist yet; remove -n/--dist or pass -n0")
    if not opt.hopper_url:
        raise pytest.UsageError("--hopper-queue needs a coordinator: pass --hopper-url or set HOPPER_URL")
    build = opt.hopper_build or _github_build()
    if not build:
        raise pytest.UsageError("--hopper-queue needs a build ID: pass --hopper-build or set HOPPER_BUILD_ID")
    # Two Python versions of a matrix can collect identical suites. Keep their
    # queues apart so each one runs every test, not half of them.
    build = f"{build}@py{sys.version_info.major}.{sys.version_info.minor}-{sys.platform}"
    # Random, since CI machines started from one image can share a host name and process IDs.
    worker = opt.hopper_worker or f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
    client = Client(
        url=opt.hopper_url,
        build=build,
        worker=worker,
        attempt=opt.hopper_attempt,
        token=os.environ.get("HOPPER_TOKEN") or identity.from_environment(opt.hopper_url),
        deadline_s=opt.hopper_timeout,
    )
    runner = QueueRunner(
        client=client,
        durations=_load_durations(config),
        match_by_position=opt.hopper_match_by_position,
        shard=opt.hopper_shard or None,
        shards=shards if opt.hopper_shard else None,
    )
    config.stash[_RUNNER] = runner
    config.pluginmanager.register(runner, "hopper-queue")


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.pluginmanager.has_plugin("pytest_split") or config.option.hopper_queue:
        return
    splits, group = config.option.splits, config.option.group
    if splits is None and group is None:
        return
    if splits is None or group is None:
        raise pytest.UsageError("--splits and --group must be passed together")
    if not 1 <= group <= splits:
        raise pytest.UsageError(f"--group must be between 1 and --splits ({splits}), got {group}")
    groups = split(
        [item.nodeid for item in items],
        _load_durations(config),
        splits,
        Algorithm(config.option.splitting_algorithm),
    )
    keep = set(groups[group - 1])
    selected = [item for item in items if item.nodeid in keep]
    deselected = [item for item in items if item.nodeid not in keep]
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)


class _DurationRecorder:
    """Adds up setup, call and teardown time per test and merges it into the file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.measured: dict[str, float] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self.measured[report.nodeid] = self.measured.get(report.nodeid, 0.0) + report.duration

    def pytest_sessionfinish(self) -> None:
        if self.measured:
            merged = durations_mod.load(self.path)
            merged.update(self.measured)
            durations_mod.store(self.path, merged)


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter, config: pytest.Config) -> None:
    runner = config.stash.get(_RUNNER, None)
    if runner is None:
        return
    lines = summary_lines(runner)
    if lines:
        terminalreporter.section("hopper", sep="-")
        for line in lines:
            terminalreporter.write_line(line)


def _load_durations(config: pytest.Config) -> dict[str, float]:
    path = getattr(config.option, "durations_path", None)
    if not path:
        return {}
    try:
        return durations_mod.load(Path(path))
    except ValueError as exc:
        raise pytest.UsageError(str(exc)) from exc


def _github_build() -> str | None:
    run = os.environ.get("GITHUB_RUN_ID")
    if not run:
        return None
    return f"{os.environ.get('GITHUB_REPOSITORY', 'repo')}/{run}/{os.environ.get('GITHUB_JOB', 'job')}"


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}
