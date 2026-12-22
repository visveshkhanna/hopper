import os


def test_fails_on_the_first_attempt_when_asked():
    assert not (os.environ.get("FAIL_FIRST") == "true" and os.environ.get("GITHUB_RUN_ATTEMPT") == "1")
