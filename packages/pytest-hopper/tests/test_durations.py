import json

import pytest

from pytest_hopper import durations


def test_round_trip(tmp_path):
    path = tmp_path / "d.json"
    durations.store(path, {"b": 2.0, "a": 1.0})
    assert durations.load(path) == {"a": 1.0, "b": 2.0}
    assert list(json.loads(path.read_text())) == ["a", "b"]


def test_missing_file_is_empty(tmp_path):
    assert durations.load(tmp_path / "nope") == {}


def test_reads_the_old_list_format(tmp_path):
    path = tmp_path / "d.json"
    path.write_text('[["a", 1.5]]')
    assert durations.load(path) == {"a": 1.5}


def test_corrupt_file_is_an_error(tmp_path):
    path = tmp_path / "d.json"
    path.write_text("{not json")
    with pytest.raises(ValueError, match="cannot read"):
        durations.load(path)
