"""Summarize a benchmark run: wall time, balance, runner minutes and correctness.

    python bench/summarize.py <artifacts-dir> --out result.json [--jobs jobs.json] [--status status.json]

<artifacts-dir> holds the files bench/run_shard.py wrote for every shard and
attempt. --jobs is the GitHub API job list (for job start and end, which include
setup); --status is the coordinator's final status for the queue build. Prints
Markdown for the job summary and writes a merged durations file for later runs.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def load_shards(root: Path) -> list[dict]:
    return sorted(
        (json.loads(p.read_text()) for p in root.rglob("*-a*.json")),
        key=lambda s: (s["attempt"], s["mode"], s["shard"]),
    )


def same_name(test: str) -> str:
    """One name for a test whose computed floats differ in their last digits between runners."""
    return re.sub(r"\d+\.\d{10,}", lambda m: f"{float(m[0]):.10g}", test)


def load_records(root: Path) -> dict[str, list[dict]]:
    """Per mode, every test record across all shards and attempts, in file order."""
    by_mode: dict[str, list[dict]] = defaultdict(list)
    for p in sorted(root.rglob("*-a*.jsonl")):
        mode = p.name.split("-", 1)[0]
        by_mode[mode] += [json.loads(line) for line in p.read_text().splitlines() if line]
    for r in (r for records in by_mode.values() for r in records):
        r["id"] = same_name(r["id"])
    return by_mode


def final_outcomes(records: list[dict]) -> dict[str, str]:
    """Last recorded outcome per test: a later attempt reruns a test to replace its result."""
    return {r["id"]: r["outcome"] for r in records}


def parse_time(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def job_times(jobs: list[dict]) -> dict[tuple[str, int], tuple[float, float, int]]:
    """(mode, attempt) -> (first job start, last job end, billed minutes), from the GitHub API."""
    spans: dict[tuple[str, int], list[float]] = {}
    seen: set[tuple[str, str]] = set()
    for j in sorted(jobs, key=lambda j: j["run_attempt"]):
        name = j["name"]  # "run (queue, 3)"
        # A rerun lists the jobs it did not rerun again, under the new attempt
        # with their old times. Count each execution once, where it happened.
        if (name, j["started_at"]) in seen:
            continue
        seen.add((name, j["started_at"]))
        if not name.startswith("run (") or not j.get("completed_at"):
            continue
        mode = name[5:].split(",", 1)[0]
        key = (mode, j["run_attempt"])
        start, end = parse_time(j["started_at"]), parse_time(j["completed_at"])
        span = spans.setdefault(key, [start, end, 0])
        span[0], span[1] = min(span[0], start), max(span[1], end)
        span[2] += math.ceil((end - start) / 60)
    return {k: (v[0], v[1], v[2]) for k, v in spans.items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("artifacts", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--durations-out", type=Path)
    ap.add_argument("--jobs", type=Path)
    ap.add_argument("--status", type=Path)
    args = ap.parse_args()

    shards = load_shards(args.artifacts)
    records = load_records(args.artifacts)
    jobs = job_times(json.loads(args.jobs.read_text())["jobs"]) if args.jobs and args.jobs.exists() else {}
    status = json.loads(args.status.read_text()) if args.status and args.status.exists() else None

    lines = ["## Hopper benchmark", ""]
    lines += ["| attempt | mode | pytest wall (s) | job wall (s) | slowest / fastest shard (s) | billed min | exits |"]
    lines += ["|---|---|---|---|---|---|---|"]
    result: dict = {"attempts": []}
    for attempt in sorted({s["attempt"] for s in shards}):
        for mode in ("static", "queue"):
            mine = [s for s in shards if s["attempt"] == attempt and s["mode"] == mode]
            if not mine:
                continue
            wall = max(s["end"] for s in mine) - min(s["start"] for s in mine)
            lengths = [s["end"] - s["start"] for s in mine]
            job = jobs.get((mode, attempt))
            exits = " ".join(f"{s['exit']}{'k' if s['killed'] else ''}" for s in mine)
            lines.append(
                f"| {attempt} | {mode} | {wall:.0f} | {f'{job[1] - job[0]:.0f}' if job else '?'} "
                f"| {max(lengths):.0f} / {min(lengths):.0f} | {job[2] if job else '?'} | {exits} |"
            )
            result["attempts"].append(
                {
                    "attempt": attempt,
                    "mode": mode,
                    "pytest_wall_s": wall,
                    "job_wall_s": job[1] - job[0] if job else None,
                    "billed_min": job[2] if job else None,
                    "shard_s": lengths,
                    "exits": [s["exit"] for s in mine],
                    "killed": [s["killed"] for s in mine],
                }
            )

    static, queue = final_outcomes(records.get("static", [])), final_outcomes(records.get("queue", []))
    only_static, only_queue = sorted(static.keys() - queue.keys()), sorted(queue.keys() - static.keys())
    changed = sorted(t for t in static.keys() & queue.keys() if static[t] != queue[t])
    runs = defaultdict(int)
    for r in records.get("queue", []):
        runs[r["id"]] += 1
    reruns = sum(1 for n in runs.values() if n > 1)
    lines += ["", "### Correctness", ""]
    lines.append(f"- tests recorded: static {len(static)}, queue {len(queue)}")
    lines.append(
        f"- only in static: {len(only_static)}; only in queue: {len(only_queue)}; outcome differs: {len(changed)}"
    )
    lines.append(f"- queue tests run more than once (crash recovery or reruns): {reruns}")
    if status:
        lines.append(
            f"- coordinator: state {status['state']}, attempt {status['attempt']}, "
            f"tests {status['totals']['tests']}, missing {status['totals']['missing']}, workers {status['workers']}"
        )
    for title, ids in (("only in static", only_static), ("only in queue", only_queue), ("outcome differs", changed)):
        if ids:
            lines += ["", f"<details><summary>{title} ({len(ids)})</summary>", ""]
            lines += [f"- `{t}` static={static.get(t)} queue={queue.get(t)}" for t in ids[:50]]
            lines += ["", "</details>"]
    result["correctness"] = {
        "static_tests": len(static),
        "queue_tests": len(queue),
        "only_static": only_static,
        "only_queue": only_queue,
        "changed": changed,
        "queue_reruns": reruns,
        "status": status,
    }

    if args.durations_out:
        # Static shards run each test once, so their timings are the clean source.
        durations: dict[str, float] = {}
        for r in records.get("queue", []) + records.get("static", []):
            durations[r["id"]] = r["duration"]
        args.durations_out.write_text(json.dumps(dict(sorted(durations.items())), indent=0) + "\n")

    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
