"""Check the JUnit files of the example runs: each configuration ran every test, and passed each one once."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

TESTS = 9 * 3 + 1


def main(folder: Path) -> int:
    passes: dict[str, Counter[str]] = {}
    for file in sorted(folder.glob("*/junit.xml")):
        # Artifact names are example-<configuration>-<shard>-a<attempt>.
        configuration = file.parent.name.split("-")[1]
        ran = passes.setdefault(configuration, Counter())
        cases = list(ET.parse(file).iter("testcase"))
        print(f"{file.parent.name}: {len(cases)} tests")
        ran.update(f"{c.get('classname')}::{c.get('name')}" for c in cases if c.find("failure") is None)
    ok = set(passes) == {"pip", "uv"}
    for configuration, ran in passes.items():
        right = len(ran) == TESTS and set(ran.values()) == {1}
        print(f"{configuration}: {len(ran)} of {TESTS} tests passed, each once: {right}")
        ok = ok and right
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
