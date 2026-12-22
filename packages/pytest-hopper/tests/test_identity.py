"""Signing in with GitHub's OIDC token, against a real local HTTP server."""

import base64
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from pytest_hopper import identity
from pytest_hopper.client import Client, HopperError, Unavailable


def jwt(n, lifetime):
    body = base64.urlsafe_b64encode(json.dumps({"iat": 1000, "exp": 1000 + lifetime}).encode()).decode()
    return f"h.{body.rstrip('=')}.{n}"


class Server(HTTPServer):
    """GitHub's token endpoint at /token and a coordinator everywhere else."""

    def __init__(self):
        self.asked: list[tuple[str, dict[str, list[str]]]] = []
        self.seen: list[str] = []
        self.lifetime = 300
        self.token_status = 200
        self.refuse: Callable[[str], bool] = lambda auth: False
        s = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                auth = self.headers["Authorization"]
                if url.path == "/token":
                    s.asked.append((auth, parse_qs(url.query)))
                    code, body = s.token_status, {"value": jwt(len(s.asked), s.lifetime)}
                else:
                    s.seen.append(auth.removeprefix("Bearer "))
                    code = 401 if s.refuse(auth) else 200
                    body = {"error": "unauthorized", "message": "bad token"} if code == 401 else {}
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):
                pass

        super().__init__(("127.0.0.1", 0), Handler)


@pytest.fixture
def server():
    s = Server()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def client(server):
    url = f"http://127.0.0.1:{server.server_port}"
    env = {"ACTIONS_ID_TOKEN_REQUEST_URL": f"{url}/token?v=2", "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "job-secret"}
    token = identity.from_environment(f"{url}/some/path", env)
    return Client(url=url, build="b", worker="w", attempt=1, token=token, deadline_s=0.5, sleep=lambda s: None)


def test_asks_github_for_a_token_made_out_to_this_coordinator_and_reuses_it(server):
    c = client(server)
    c.status()
    c.status()
    [(auth, query)] = server.asked
    assert auth == "Bearer job-secret"
    assert query == {"v": ["2"], "audience": [f"http://127.0.0.1:{server.server_port}"]}
    assert server.seen == [jwt(1, 300)] * 2


def test_replaces_a_token_that_is_about_to_expire(server):
    server.lifetime = 30
    c = client(server)
    c.status()
    c.status()
    assert server.seen == [jwt(1, 30), jwt(2, 30)]


def test_a_refused_token_is_replaced_once(server):
    server.refuse = lambda auth: auth.endswith(".1")
    c = client(server)
    c.status()
    assert server.seen == [jwt(1, 300), jwt(2, 300)]

    server.refuse = lambda auth: True
    with pytest.raises(HopperError, match="bad token"):
        c.status()
    assert len(server.seen) == 4


def test_github_not_answering_fails_the_run_and_says_so(server):
    server.token_status = 500
    with pytest.raises(Unavailable, match="could not get an identity token from GitHub"):
        client(server).status()
    assert server.seen == []


def test_no_identity_without_the_permission():
    assert identity.from_environment("https://h", {"GITHUB_ACTIONS": "true"}) is None


def test_secrets_stay_out_of_reprs(server):
    c = client(server)
    c.status()
    assert "job-secret" not in repr(c) + repr(c.token)
    assert jwt(1, 300) not in repr(c) + repr(c.token)
