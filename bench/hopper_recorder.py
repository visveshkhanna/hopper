"""pytest plugin: append each test's final outcome to $RECORD_PATH as JSON lines.

Loaded with `-p hopper_recorder` in both the baseline and the Hopper runs, so
both sides classify outcomes the same way.
"""

import json
import os

_outcomes: dict[str, str] = {}
_durations: dict[str, float] = {}


def pytest_runtest_logreport(report):
    _durations[report.nodeid] = _durations.get(report.nodeid, 0.0) + report.duration
    xfail = hasattr(report, "wasxfail")
    if report.when == "setup":
        if report.failed:
            _outcomes[report.nodeid] = "error"
        elif report.skipped:
            _outcomes[report.nodeid] = "xfailed" if xfail else "skipped"
    elif report.when == "call":
        if report.failed:
            _outcomes[report.nodeid] = "failed"
        elif report.skipped:
            _outcomes[report.nodeid] = "xfailed" if xfail else "skipped"
        else:
            _outcomes[report.nodeid] = "xpassed" if xfail else "passed"
    elif report.failed:
        _outcomes[report.nodeid] = "error"
    if report.when == "teardown":
        with open(os.environ["RECORD_PATH"], "a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    {
                        "id": report.nodeid,
                        "outcome": _outcomes.pop(report.nodeid, "error"),
                        "worker": os.environ.get("HOPPER_WORKER_ID", "baseline"),
                        "duration": round(_durations.pop(report.nodeid, 0.0), 6),
                    }
                )
                + "\n"
            )
