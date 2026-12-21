"""Static splitting: assign each test to exactly one of ``splits`` groups.

The algorithms work on plain node IDs so they can be tested without pytest
items. Both match pytest-split's semantics, so a team can migrate shard by
shard without changing which durations file they keep.

Every worker must collect the same tests in the same order for the groups to
partition the suite. ``least_duration`` sorts by node ID first, so it only
needs the same *set* of tests on every worker.
"""

from __future__ import annotations

import heapq
from collections.abc import Mapping, Sequence
from enum import Enum


class Algorithm(str, Enum):
    DURATION_BASED_CHUNKS = "duration_based_chunks"
    LEAST_DURATION = "least_duration"


def estimate(nodeids: Sequence[str], durations: Mapping[str, float]) -> list[float]:
    """Duration for each test; unknown tests get the mean of the known ones.

    Only durations of collected tests count towards the mean, so a stale
    durations file full of deleted tests cannot skew it.
    """
    known = [durations[n] for n in nodeids if n in durations]
    mean = sum(known) / len(known) if known else 1.0
    return [durations.get(n, mean) for n in nodeids]


def split(
    nodeids: Sequence[str],
    durations: Mapping[str, float],
    splits: int,
    algorithm: Algorithm = Algorithm.DURATION_BASED_CHUNKS,
) -> list[list[str]]:
    """Partition ``nodeids`` into ``splits`` groups, each in collection order."""
    if splits < 1:
        raise ValueError("splits must be at least 1")
    weights = estimate(nodeids, durations)
    if algorithm is Algorithm.LEAST_DURATION:
        return _least_duration(nodeids, weights, splits)
    return _duration_based_chunks(nodeids, weights, splits)


def _least_duration(nodeids: Sequence[str], weights: Sequence[float], splits: int) -> list[list[str]]:
    # Longest first onto the lightest group. Ties break on node ID, not on
    # collection order, so workers that collect in different orders agree.
    order = sorted(range(len(nodeids)), key=lambda i: nodeids[i])
    order.sort(key=lambda i: weights[i], reverse=True)
    heap = [(0.0, g) for g in range(splits)]
    assigned: list[list[int]] = [[] for _ in range(splits)]
    for i in order:
        total, g = heapq.heappop(heap)
        assigned[g].append(i)
        heapq.heappush(heap, (total + weights[i], g))
    return [[nodeids[i] for i in sorted(group)] for group in assigned]


def _duration_based_chunks(nodeids: Sequence[str], weights: Sequence[float], splits: int) -> list[list[str]]:
    # Contiguous chunks of roughly equal time. Keeps neighbouring tests (and
    # their module fixtures) together at the cost of balance.
    target = sum(weights) / splits
    groups: list[list[str]] = [[] for _ in range(splits)]
    filled = [0.0] * splits
    g = 0
    for nodeid, weight in zip(nodeids, weights, strict=True):
        # pytest-split can index past the last group through float error; clamp.
        if filled[g] >= target and g < splits - 1:
            g += 1
        groups[g].append(nodeid)
        filled[g] += weight
    return groups
