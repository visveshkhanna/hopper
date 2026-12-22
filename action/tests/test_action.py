"""The GitHub Action, run as GitHub runs it: a Node process given inputs and an event through its environment."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

MAIN = Path(__file__).parents[1] / "main.mjs"
PYTEST = f'"{Path(sys.executable).as_posix()}" -m pytest -v -p no:cacheprovider'
FORK = {"head": {"repo": {"id": 2}}, "base": {"repo": {"id": 1}}, "user": {"login": "someone"}}
DELETED_FORK = {**FORK, "head": {"repo": None}}
SAME_REPOSITORY = {**FORK, "head": {"repo": {"id": 1}}}
DEPENDABOT = {**SAME_REPOSITORY, "user": {"login": "dependabot[bot]"}}

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node, as GitHub's runners have")


class Action:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.suite = tmp / "suite"
        self.suite.mkdir()
        (self.suite / "pytest.ini").write_text("[pytest]\n")
        for i in range(4):
            (self.suite / f"test_m{i}.py").write_text("def test_a(): pass\ndef test_b(): pass\n")

    def environment(
        self, *, pull_request: dict[str, Any] | None = None, env: dict[str, str] | None = None, **inputs: object
    ) -> dict[str, str]:
        given = {
            "run": PYTEST,
            "shard": 1,
            "shards": 2,
            "matrix": json.dumps({"shard": inputs.get("shard", 1)}),
            "job-total": 2,
            "working-directory": self.suite,
            **{k.replace("_", "-"): v for k, v in inputs.items()},
        }
        event = self.tmp / "event.json"
        event.write_text(json.dumps({"pull_request": pull_request} if pull_request else {}))
        # Nothing of the machine running these tests, which may itself be a GitHub runner.
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "ACTIONS_", "HOPPER_", "PYTEST_"))}
        return {
            **clean,
            "RUNNER_TEMP": str(self.tmp),
            "GITHUB_EVENT_PATH": str(event),
            "GITHUB_OUTPUT": str(self.tmp / "output"),
            "GITHUB_REPOSITORY": "octo/repo",
            "GITHUB_RUN_ID": "77",
            "GITHUB_JOB": "test",
            **{f"INPUT_{k.upper()}": str(v) for k, v in given.items()},
            **(env or {}),
        }

    def run(self, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["node", str(MAIN)], env=self.environment(**kwargs), capture_output=True, text=True, timeout=60
        )


@pytest.fixture
def action(tmp_path: Path) -> Action:
    return Action(tmp_path)


class Coordinator(HTTPServer):
    """Gives every file to the first worker that asks. Records what workers sent."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.fixed = False
        self.joins: list[tuple[str, dict[str, Any]]] = []
        self.files: list[dict[str, Any]] = []
        self.released: list[str] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"

    def answer(self, build: str, op: str, body: dict[str, Any]) -> dict[str, Any]:
        if op == "join":
            self.joins.append((build, body))
            self.files = [
                {"path": f["path"], "tests": [t["id"] for t in f["tests"]]} for f in body["manifest"]["files"]
            ]
            if self.fixed:
                return {
                    "build": build,
                    "attempt": body["attempt"],
                    "mode": "static",
                    "reason": "over_limit",
                    "message": "100% used.\r\n::warning::Check plans.",
                    "files": self.files[:1],
                    "renames": {},
                }
            return {}
        if op == "claim":
            files, self.files = self.files, []
            return {"kind": "lease", "lease": {"id": "1.1", "files": files}} if files else {"kind": "complete"}
        if op == "release":
            self.released += body["leases"]
        return {"state": "complete", "totals": {"tests": 8, "missing": 0}}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self._reply(body)

    def do_GET(self) -> None:
        self._reply({})

    def _reply(self, body: dict[str, Any]) -> None:
        *_, build, op = self.path.split("/")
        assert isinstance(self.server, Coordinator)
        data = json.dumps(self.server.answer(unquote(build), op, body)).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def coordinator() -> Iterator[Coordinator]:
    server = Coordinator()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def passed(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [line.split(" ")[0] for line in result.stdout.splitlines() if "::" in line and "PASSED" in line]


SIGNED_IN = {"HOPPER_TOKEN": "t"}


def build_id(action: Action, coordinator: Coordinator, **inputs: object) -> str:
    result = action.run(url=coordinator.url, env=SIGNED_IN, **inputs)
    assert result.returncode == 0, result.stdout + result.stderr
    return coordinator.joins[-1][0].split("@")[0]


def test_queue_mode_runs_the_suite_through_the_coordinator(action, coordinator):
    result = action.run(url=coordinator.url, env=SIGNED_IN, shard=2)
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(passed(result)) == 8
    build, joined = coordinator.joins[0]
    assert build.startswith("octo/repo/77/test@py")
    assert joined["shard"] == "2"
    assert joined["shards"] == 2
    assert (action.tmp / "output").read_text() == "mode=queue\n"


def test_each_configuration_of_a_matrix_gets_its_own_build(action, coordinator):
    def of(**matrix: object) -> str:
        return build_id(action, coordinator, matrix=json.dumps(matrix), job_total=8, shard=matrix["shard"])

    old = {of(django="4.2", os="linux", shard=n) for n in (1, 2)}
    new = {of(django="5.2", os="linux", shard=n) for n in (1, 2)}
    assert len(old) == len(new) == 1, "runners that differ only in their shard share a build"
    assert old != new


def test_a_shard_dimension_can_have_any_name(action, coordinator):
    matrix = json.dumps({"part": 2, "db": "pg"})
    assert build_id(action, coordinator, matrix=matrix, shard=2) == "octo/repo/77/test/db=pg"


def test_name_replaces_the_job_and_matrix(action, coordinator):
    assert build_id(action, coordinator, name="unit", matrix="null") == "octo/repo/77/unit"


@pytest.mark.parametrize("pull_request", [FORK, DELETED_FORK, DEPENDABOT], ids=["fork", "deleted-fork", "dependabot"])
def test_a_pull_request_that_cannot_sign_in_is_split_without_the_queue(action, pull_request):
    runs = [action.run(shard=n, pull_request=pull_request) for n in (1, 2)]
    assert [r.returncode for r in runs] == [0, 0], runs
    ran = [t for r in runs for t in passed(r)]
    assert len(ran) == 8
    assert len(set(ran)) == 8
    assert all("::notice title=Hopper is splitting this run without its queue::" in r.stdout for r in runs)
    assert (action.tmp / "output").read_text() == "mode=static\n" * 2


def test_a_fork_that_can_sign_in_uses_the_queue(action, coordinator):
    # Private repositories can choose to give forks tokens and secrets.
    result = action.run(url=coordinator.url, env=SIGNED_IN, pull_request=FORK)
    assert result.returncode == 0
    assert len(coordinator.joins) == 1


@pytest.mark.parametrize("pull_request", [None, SAME_REPOSITORY], ids=["push", "own-pull-request"])
@pytest.mark.parametrize(
    ("inputs", "says"), [({}, "set `url`"), ({"url": "http://127.0.0.1:9"}, "id-token: write")], ids=["url", "token"]
)
def test_missing_setup_fails_instead_of_falling_back(action, pull_request, inputs, says):
    result = action.run(pull_request=pull_request, **inputs)
    assert result.returncode == 1
    assert "::error title=Hopper::" in result.stdout
    assert says in result.stdout
    assert not passed(result)


@pytest.mark.parametrize(
    ("inputs", "says"),
    [
        ({"shard": 0}, "whole number from 1"),
        ({"shard": 3}, "`shards` is 2"),
        ({"shards": 4}, "tests would be left out"),
        ({"matrix": "null"}, "Set `name`"),
        ({"matrix": '{"a": 1, "b": 1}'}, "Call it `shard`"),
        ({"matrix": '{"python": "3.12"}'}, "Call it `shard`"),
        ({"run": ""}, "Set `run`"),
    ],
)
def test_mistakes_are_caught_on_forks_and_elsewhere(action, inputs, says):
    # The fork is the mode where a wrong number of shards would leave tests out.
    for pull_request in (None, FORK):
        result = action.run(url="http://127.0.0.1:9", env=SIGNED_IN, pull_request=pull_request, **inputs)
        assert result.returncode == 1
        assert says in result.stdout


def test_failing_tests_fail_the_step(action):
    (action.suite / "test_m0.py").write_text("def test_a(): assert False\n")
    assert action.run(pull_request=FORK, shards=1).returncode == 1


def test_an_earlier_command_failing_fails_the_step(action):
    assert action.run(pull_request=FORK, run=f"false\n{PYTEST}").returncode == 1


def test_a_command_that_hides_hopper_from_pytest_is_an_error(action):
    result = action.run(pull_request=FORK, run=f"env -u PYTHONPATH -u PYTEST_ADDOPTS {PYTEST}")
    assert len(passed(result)) == 8
    assert result.returncode == 1
    assert "pass_env" in result.stdout


def test_keeps_the_options_and_path_already_set(action):
    (action.tmp / "lib").mkdir()
    (action.tmp / "lib" / "helper.py").write_text("")
    (action.suite / "test_m0.py").write_text("import helper\ndef test_a(): pass\n")
    env = {"PYTEST_ADDOPTS": "-k test_a", "PYTHONPATH": str(action.tmp / "lib")}
    result = action.run(pull_request=FORK, shard=1, shards=1, env=env)
    assert result.returncode == 0, result.stdout
    assert len(passed(result)) == 4


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
def test_cancelling_hands_unfinished_files_back(action, coordinator):
    (action.suite / "test_m0.py").write_text(
        "import pathlib, time\ndef test_a():\n    pathlib.Path('started').touch()\n    time.sleep(30)\n"
    )
    # Two commands, so that bash stays between the Action and pytest.
    env = action.environment(url=coordinator.url, env=SIGNED_IN, run=f"{PYTEST}\ntrue")
    process = subprocess.Popen(["node", str(MAIN)], env=env, stdout=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 20
    while not (action.suite / "started").exists():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    process.send_signal(signal.SIGINT)
    process.communicate(timeout=15)
    assert process.returncode != 0
    assert coordinator.released == ["1.1"]


def test_fixed_notice(action: Action, coordinator: Coordinator) -> None:
    coordinator.fixed = True
    result = action.run(url=coordinator.url, env=SIGNED_IN)
    assert result.returncode == 0, result.stdout + result.stderr
    assert passed(result) == ["test_m0.py::test_a", "test_m0.py::test_b"]
    assert result.stdout.count("::notice") == 1
    assert "::100%25 used.%0D%0A::warning::Check plans." in result.stdout
    assert "\n::warning" not in result.stdout
    assert (action.tmp / "output").read_text() == "mode=queue\n"
