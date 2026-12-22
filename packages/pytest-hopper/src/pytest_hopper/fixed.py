"""Validate the entire fixed assignment before pytest runs its first test."""

from __future__ import annotations

from collections.abc import Container
from typing import Any

from .client import Client, HopperError
from .manifest import file_of


def fixed_share(answer: dict[str, Any], client: Client, collected: Container[str]) -> tuple[set[str], str]:
    files = answer.get("files")
    renames = answer.get("renames")
    message = answer.get("message")
    invalid = HopperError("invalid fixed split from the coordinator; check the runner versions and retry")
    if (
        answer.get("build") != client.build
        or type(answer.get("attempt")) is not int
        or answer["attempt"] != client.attempt
        or answer.get("reason") != "over_limit"
        or not isinstance(message, str)
        or not message.strip()
        or not isinstance(files, list)
        or not isinstance(renames, dict)
    ):
        raise invalid

    targets: set[str] = set()
    for name, local in renames.items():
        if (
            not isinstance(name, str)
            or not name
            or not isinstance(local, str)
            or local not in collected
            or local in targets
            or file_of(name) != file_of(local)
        ):
            raise invalid
        targets.add(local)

    paths: set[str] = set()
    selected: set[str] = set()
    for entry in files:
        if not isinstance(entry, dict):
            raise invalid
        path, tests = entry.get("path"), entry.get("tests")
        if not isinstance(path, str) or path in paths or not isinstance(tests, list) or not tests:
            raise invalid
        paths.add(path)
        for test in tests:
            if not isinstance(test, str) or file_of(test) != path:
                raise invalid
            local = renames.get(test, test)
            if local not in collected or local in selected or (test in targets and test not in renames):
                raise invalid
            selected.add(local)
    return selected, message
