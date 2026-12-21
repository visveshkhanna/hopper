import pytest

from pytest_hopper.manifest import build, digest, file_of


def test_groups_tests_by_file():
    m = build(["b.py::t", "a.py::C::t[x::y]", "a.py::u"], {"a.py::u": 0.5})
    assert [(f.path, f.tests) for f in m.files] == [("a.py", ("a.py::C::t[x::y]", "a.py::u")), ("b.py", ("b.py::t",))]
    assert m.to_json()["files"][0]["tests"] == [{"id": "a.py::C::t[x::y]"}, {"id": "a.py::u", "duration": 0.5}]
    assert m.test_count == 3


def test_digest_ignores_order_but_not_content():
    assert digest(["a", "b"]) == digest(["b", "a"])
    assert digest(["a", "b"]) != digest(["a", "c"])


def test_refuses_duplicate_tests():
    with pytest.raises(ValueError, match="more than once"):
        build(["a.py::t", "a.py::t"], {})


def test_file_of():
    assert file_of("pkg/test_x.py::TestA::test_b[1]") == "pkg/test_x.py"
