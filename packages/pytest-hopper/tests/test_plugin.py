"""The plugin inside real pytest sessions, via pytester."""

import json

import pytest

pytest_plugins = ["pytester"]


@pytest.fixture
def suite(pytester):
    for i in range(6):
        pytester.makepyfile(**{f"test_m{i}": "def test_a(): pass\ndef test_b(): pass\n"})
    return pytester


def selected(result):
    return sorted(line.split(" ")[0] for line in result.outlines if "::" in line and "PASSED" in line)


def test_groups_cover_the_suite_exactly_once(suite):
    seen = []
    for group in (1, 2, 3):
        result = suite.runpytest("-v", "--splits", "3", "--group", str(group))
        result.assert_outcomes(passed=4)
        seen += selected(result)
    assert len(seen) == 12
    assert len(set(seen)) == 12


def test_store_durations_then_split_by_them(suite):
    suite.makepyfile(test_slow="import time\ndef test_slow(): time.sleep(0.3)\n")
    suite.runpytest("--store-durations").assert_outcomes(passed=13)
    stored = json.loads((suite.path / ".test_durations").read_text())
    assert len(stored) == 13
    assert stored["test_slow.py::test_slow"] >= 0.3

    result = suite.runpytest("-v", "--splits", "2", "--group", "1", "--splitting-algorithm", "least_duration")
    assert selected(result) == ["test_slow.py::test_slow"]


def test_group_out_of_range_is_a_usage_error(suite):
    result = suite.runpytest("--splits", "2", "--group", "3")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*--group must be between 1 and --splits*"])


def test_splits_without_group_is_a_usage_error(suite):
    assert suite.runpytest("--splits", "2").ret == pytest.ExitCode.USAGE_ERROR


def test_queue_mode_needs_a_url(suite, monkeypatch):
    monkeypatch.delenv("HOPPER_URL", raising=False)
    result = suite.runpytest("--hopper-queue", "--hopper-build", "b")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*needs a coordinator*"])


def test_queue_mode_refuses_static_split_options(suite):
    result = suite.runpytest("--hopper-queue", "--hopper-url", "http://x", "--hopper-build", "b", "--splits", "2")
    assert result.ret == pytest.ExitCode.USAGE_ERROR


def test_unreachable_coordinator_fails_instead_of_passing(suite):
    result = suite.runpytest_subprocess(
        "--hopper-queue", "--hopper-url", "http://127.0.0.1:9", "--hopper-build", "b", "--hopper-timeout", "1"
    )
    assert result.ret == 3
    result.stdout.fnmatch_lines(["*cannot reach the Hopper coordinator*cannot be confirmed*"])
    result.assert_outcomes()


def test_collect_only_does_not_contact_the_coordinator(suite):
    result = suite.runpytest(
        "--collect-only", "-q", "--hopper-queue", "--hopper-url", "http://127.0.0.1:9", "--hopper-build", "b"
    )
    assert result.ret == pytest.ExitCode.OK
