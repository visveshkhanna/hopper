import io
import urllib.request

import pytest

from pytest_hopper.client import Client, Unavailable


@pytest.fixture
def client():
    return Client(url="http://x", build="b", worker="w", attempt=1, sleep=lambda s: None)


def test_a_hung_request_is_sent_again_soon_then_given_longer(client, monkeypatch):
    waited = []

    def urlopen(req, timeout):
        waited.append(timeout)
        if len(waited) < 5:
            raise TimeoutError("timed out")
        return io.BytesIO(b'{"kind": "complete"}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    assert client.claim() == {"kind": "complete"}
    assert waited == [5, 10, 20, 20, 20]
    assert client.retries == 4
    assert len(client.latencies) == 5


def test_joining_gets_the_longest_wait_at_once(client, monkeypatch):
    waited = []

    def urlopen(req, timeout):
        waited.append(timeout)
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    client.deadline_s = 0
    with pytest.raises(Unavailable, match="timed out"):
        client.join({}, {})
    assert waited == [20]
