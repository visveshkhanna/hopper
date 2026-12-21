"""The manifest: every selected test, grouped by the file that defines it.

The queue hands out whole files, so module- and class-scoped fixtures are set
up once per worker per file, exactly as in a plain pytest run. The digest lets
the coordinator refuse a worker whose collection differs from the others',
instead of silently running a different suite.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


def file_of(nodeid: str) -> str:
    return nodeid.split("::", 1)[0]


@dataclass(frozen=True)
class ManifestFile:
    path: str
    tests: tuple[str, ...]
    durations: tuple[float | None, ...]


@dataclass(frozen=True)
class Manifest:
    files: tuple[ManifestFile, ...]
    digest: str

    @property
    def test_count(self) -> int:
        return sum(len(f.tests) for f in self.files)

    def to_json(self) -> dict[str, Any]:
        return {
            "digest": self.digest,
            "files": [
                {
                    "path": f.path,
                    "tests": [
                        {"id": t} if d is None else {"id": t, "duration": round(d, 6)}
                        for t, d in zip(f.tests, f.durations, strict=True)
                    ],
                }
                for f in self.files
            ],
        }


def digest(nodeids: Iterable[str]) -> str:
    # Sorted, so plugins that shuffle the run order (pytest-randomly) still agree.
    h = hashlib.sha256()
    for nodeid in sorted(nodeids):
        h.update(nodeid.encode("utf-8"))
        h.update(b"\n")
    return "sha256:" + h.hexdigest()


def build(nodeids: Iterable[str], durations: Mapping[str, float]) -> Manifest:
    by_file: dict[str, list[str]] = {}
    seen: set[str] = set()
    for nodeid in nodeids:
        if nodeid in seen:
            # pytest collects a test twice when a path is given twice on the
            # command line. The ledger keys results by node ID, so refuse.
            raise ValueError(f"test {nodeid!r} was collected more than once; pass each path only once")
        seen.add(nodeid)
        by_file.setdefault(file_of(nodeid), []).append(nodeid)
    files = tuple(
        ManifestFile(path, tuple(tests), tuple(durations.get(t) for t in tests))
        for path, tests in sorted(by_file.items())
    )
    return Manifest(files, digest(seen))
