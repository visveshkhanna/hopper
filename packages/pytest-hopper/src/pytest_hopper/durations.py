"""The ``.test_durations`` file: a JSON object of node ID to seconds.

The format is pytest-split's, so an existing durations file keeps working.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path


def load(path: Path) -> dict[str, float]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise ValueError(f"cannot read durations file {path}: {exc}") from exc
    # pytest-split before 0.3 wrote a list of [nodeid, seconds] pairs.
    if isinstance(raw, list):
        raw = dict(raw)
    if not isinstance(raw, dict):
        raise ValueError(f"durations file {path} must contain a JSON object of node ID to seconds")
    return {str(k): float(v) for k, v in raw.items() if isinstance(v, (int, float))}


def store(path: Path, durations: Mapping[str, float]) -> None:
    # Write to a temporary file and rename, so an interrupted run never leaves
    # half a file that the next run would refuse to parse.
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(dict(sorted(durations.items())), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
