from __future__ import annotations

from typing import Any

import pytest

from pytest_hopper.client import Client

pytest_plugins = ["pytester"]
ARGS = ("--hopper-queue", "--hopper-url", "http://x", "--hopper-build", "b")
FIXED = (*ARGS, "--hopper-shard", "2", "--hopper-shards", "4")
A = {"path": "test_a.py", "tests": ["test_a.py::test_first"]}
B = {"path": "test_b.py", "tests": ["test_b.py::test_last"]}


@pytest.fixture
def answer(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    pytester.makeconftest("""
        import pytest
        @pytest.fixture(scope="session", autouse=True)
        def shared():
            print("starting")
            yield
            print("ending")
    """)
    pytester.makepyfile(
        test_a="""
        def test_first():
            import threading
            assert not any(t.name == 'hopper-heartbeat' for t in threading.enumerate())
            print("first")
        def test_other(): assert False
    """,
        test_b='def test_last(): print("last")',
    )
    reply = {
        "mode": "static",
        "reason": "over_limit",
        "message": "Limit reached. Check plans.",
        "files": [B, A],
        "renames": {},
    }
    calls = []

    def request(self: Client, method: str, op: str, body: dict[str, Any], *args: object) -> dict[str, Any]:
        calls.append(op)
        assert calls == ["join"]
        assert body["shards"] == 4
        assert body["shard"] == "2"
        return {"build": self.build, "attempt": self.attempt, **reply}

    monkeypatch.setattr(Client, "_request", request)
    return reply


def test_fixed(pytester: pytest.Pytester, answer: dict[str, Any]) -> None:
    answer["files"] = [B, {**A, "tests": ["test_a.py::other"]}]
    answer["renames"] = {"test_a.py::other": "test_a.py::test_first"}
    result = pytester.runpytest(*FIXED, "-s", "--hopper-match-by-position")
    result.assert_outcomes(passed=2)
    result.stdout.fnmatch_lines(
        ["*starting*", "*first*", "*last*", "*ending*", "*fixed share without the queue*Limit reached*"]
    )
    assert result.stdout.str().count("starting") == 1
    assert "accounted for" not in result.stdout.str()


def test_empty(pytester: pytest.Pytester, answer: dict[str, Any]) -> None:
    answer["files"] = []
    result = pytester.runpytest(*FIXED)
    assert result.ret == 0
    result.assert_outcomes()
    result.stdout.fnmatch_lines(["*fixed share*"])


def test_nothing_collected_is_not_an_empty_share(pytester: pytest.Pytester, answer: dict[str, Any]) -> None:
    answer["files"] = []
    pytester.path.joinpath("test_a.py").unlink()
    pytester.path.joinpath("test_b.py").unlink()
    assert pytester.runpytest(*FIXED).ret == pytest.ExitCode.NO_TESTS_COLLECTED


def test_a_test_collected_twice_is_refused(pytester: pytest.Pytester, answer: dict[str, Any]) -> None:
    result = pytester.runpytest(*FIXED, "--keep-duplicates", "test_a.py", "test_a.py")
    assert result.ret == 3
    result.assert_outcomes()
    result.stdout.fnmatch_lines(["*collected more than once*"])


def test_stop(pytester: pytest.Pytester, answer: dict[str, Any]) -> None:
    answer["files"] = [B, {**A, "tests": ["test_a.py::test_other"]}]
    result = pytester.runpytest(*FIXED, "-x")
    assert result.ret == 1
    result.assert_outcomes(failed=1)


@pytest.mark.parametrize(
    "bad",
    [
        {"mode": "other"},
        {"files": None},
        {"files": [A, A]},
        {"files": [A, None]},
        {"files": [A, {**B, "tests": B["tests"] * 2}]},
        {"files": [A, {**B, "tests": ["test_b.py::missing"]}]},
        {"files": [{**A, "path": "missing"}]},
        {"files": [{"path": "missing", "tests": []}]},
        {"renames": None},
        {"renames": {"test_a.py::test_first": "test_b.py::test_last"}},
        {"attempt": True},
        {"build": "wrong"},
        {"message": ""},
        {"reason": "other"},
    ],
)
def test_invalid(pytester: pytest.Pytester, answer: dict[str, Any], bad: dict[str, Any]) -> None:
    answer.update(bad)
    result = pytester.runpytest(*FIXED)
    assert result.ret == 3
    result.assert_outcomes()
    assert "hopper:" in result.stdout.str()


@pytest.mark.parametrize(("shard", "total"), [("1", "0"), ("1", "2.5"), ("three", "4"), ("0", "2"), ("5", "4")])
def test_usage(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, shard: str, total: str) -> None:
    monkeypatch.setenv("HOPPER_SHARDS", total)
    result = pytester.runpytest(*ARGS, "--hopper-shard", shard)
    assert result.ret == 4
    result.stderr.fnmatch_lines(["*--hopper-shard*"])


@pytest.mark.parametrize("options", [("--hopper-shard", "linux"), ("--hopper-shards", "4"), ()])
def test_queue_without_both_numbers(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, options: tuple[str, ...]
) -> None:
    def request(self: Client, method: str, op: str, body: dict[str, Any], *args: object) -> dict[str, Any]:
        if op == "join":
            assert "shards" not in body
            return {}
        if op == "claim":
            return {"kind": "complete"}
        return {"state": "complete", "totals": {"missing": 0}}

    monkeypatch.setattr(Client, "_request", request)
    pytester.makepyfile("def test_a(): pass")
    result = pytester.runpytest(*ARGS, *options)
    assert result.ret == 0
    result.stdout.fnmatch_lines(["*accounted for*"])
