import pytest

from pytest_hopper.split import Algorithm, estimate, split

IDS = [f"t{i}" for i in range(10)]


@pytest.mark.parametrize("algorithm", list(Algorithm))
@pytest.mark.parametrize("splits", [1, 2, 3, 7, 10, 13])
def test_groups_partition_the_suite(algorithm, splits):
    durations = {n: float(i % 4 + 1) for i, n in enumerate(IDS)}
    groups = split(IDS, durations, splits, algorithm)
    assert len(groups) == splits
    flat = [n for g in groups for n in g]
    assert sorted(flat) == sorted(IDS)
    for g in groups:
        assert g == sorted(g, key=IDS.index), "each group keeps collection order"


def test_least_duration_balances_and_ignores_collection_order():
    durations = {"a": 10.0, "b": 6.0, "c": 4.0, "d": 1.0}
    groups = split(["a", "b", "c", "d"], durations, 2, Algorithm.LEAST_DURATION)
    assert groups == [["a", "d"], ["b", "c"]]  # 11 vs 10
    shuffled = split(["d", "c", "b", "a"], durations, 2, Algorithm.LEAST_DURATION)
    assert [set(g) for g in shuffled] == [set(g) for g in groups]


def test_duration_based_chunks_are_contiguous():
    groups = split(["a", "b", "c", "d"], {"a": 1, "b": 1, "c": 1, "d": 1}, 2)
    assert groups == [["a", "b"], ["c", "d"]]


def test_duration_based_chunks_never_overflow_the_last_group():
    # Float error made pytest-split index past the last group on inputs like this.
    ids = [f"t{i}" for i in range(30)]
    groups = split(ids, dict.fromkeys(ids, 0.1), 7)
    assert len(groups) == 7
    assert sum(map(len, groups)) == 30


def test_unknown_tests_get_the_mean_of_known_ones():
    assert estimate(["a", "b", "new"], {"a": 1.0, "b": 3.0, "gone": 100.0}) == [1.0, 3.0, 2.0]
    assert estimate(["x"], {}) == [1.0]


def test_rejects_zero_splits():
    with pytest.raises(ValueError, match="at least 1"):
        split(IDS, {}, 0)
