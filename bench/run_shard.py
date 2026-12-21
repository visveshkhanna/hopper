"""Run one benchmark shard and write its timing and per-test records.

    python bench/run_shard.py --suite sympy --mode queue --shard 1 --shards 4 \\
        --suite-dir $RUNNER_TEMP/suite --out $RUNNER_TEMP/out [--durations F] [--kill-after S]

Writes <out>/<mode>-<shard>-a<attempt>.json (start, end, exit code) and a .jsonl beside it
(one line per test, from hopper_recorder.py). Exits with pytest's
exit code, so a killed or failing shard turns its job red as it would in real CI.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# What to pass pytest for each suite that suite.sh can prepare.
# test_lml_gradient's names contain np.logspace values whose last digit depends
# on the runner's CPU, so two runners can collect different tests, which the
# queue refuses. Left out of both modes.
_GP = ".venv/lib/python3.12/site-packages/sklearn/gaussian_process/tests"
SUITES = {
    "sympy": ["sympy"],
    "sklearn": [
        "--pyargs",
        "sklearn",
        f"--deselect={_GP}/test_gpc.py::test_lml_gradient",
        f"--deselect={_GP}/test_gpr.py::test_lml_gradient",
    ],
}


def command(args: argparse.Namespace) -> list[str]:
    cmd = [str(args.suite_dir / ".venv/bin/python"), "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    cmd += ["-p", "hopper_recorder", *SUITES[args.suite]]
    if args.durations:
        cmd.append(f"--durations-path={args.durations}")
    if args.mode == "static":
        cmd += [f"--splits={args.shards}", f"--group={args.shard}"]
    else:
        cmd.append("--hopper-queue")
    return cmd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=sorted(SUITES), required=True)
    ap.add_argument("--mode", choices=["static", "queue"], required=True)
    ap.add_argument("--shard", type=int, required=True)
    ap.add_argument("--shards", type=int, required=True)
    ap.add_argument("--suite-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--durations", type=Path)
    ap.add_argument("--kill-after", type=float, default=0, help="SIGKILL pytest after this many seconds")
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    attempt = int(os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    name = f"{args.mode}-{args.shard}-a{attempt}"
    record = args.out / f"{name}.jsonl"
    env = {
        **os.environ,
        "PYTHONPATH": str(HERE),
        "RECORD_PATH": str(record),
        "HOPPER_WORKER_ID": f"{args.mode}-{args.shard}",
    }
    cmd = command(args)
    print("+", " ".join(cmd), flush=True)
    start = time.time()
    # A new session so the kill takes pytest's children too, like a lost runner.
    proc = subprocess.Popen(cmd, cwd=args.suite_dir, env=env, start_new_session=True)
    killed = False
    try:
        code = proc.wait(timeout=args.kill_after or None)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        code = proc.wait()
        killed = True
    end = time.time()
    summary = {
        "mode": args.mode,
        "shard": args.shard,
        "attempt": attempt,
        "start": start,
        "end": end,
        "exit": code,
        "killed": killed,
    }
    (args.out / f"{name}.json").write_text(json.dumps(summary))
    print(json.dumps(summary), flush=True)
    return 137 if killed else code


if __name__ == "__main__":
    sys.exit(main())
