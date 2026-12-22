"""HTTP client for the coordination protocol (see docs/protocol.md).

Standard library only: the plugin must install into any test environment
without pulling in a dependency that could clash with the project's own.

Every request is safe to retry. Claims carry a client-generated request ID,
so a claim whose response was lost returns the same lease on retry instead of
orphaning one.
"""

from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import __version__
from .identity import GitHubIdentity

PROTOCOL = "v0"


class HopperError(Exception):
    """The coordinator refused a request, or the plugin cannot continue."""


class Unavailable(HopperError):
    """The coordinator could not be reached before the retry deadline."""


class Conflict(HopperError):
    def __init__(self, code: str, message: str, body: dict[str, Any]) -> None:
        super().__init__(message)
        self.code = code
        self.body = body


@dataclass
class Client:
    url: str
    build: str
    worker: str
    attempt: int
    # A fixed token, or an identity that keeps a short-lived one fresh.
    token: str | GitHubIdentity | None = field(default=None, repr=False)
    deadline_s: float = 60.0
    # How long to wait for the first try of a request. Later tries wait longer,
    # up to the maximum: most hung requests are a lost connection, and asking
    # again at once is safe, but a slow coordinator needs time to answer.
    first_timeout_s: float = 5.0
    max_timeout_s: float = 20.0
    sleep: Callable[[float], None] = time.sleep
    # Requests that had to be sent again after a network error, 5xx or 429.
    retries: int = field(default=0, init=False)
    # Seconds each try took, answered or not. Appended from several threads.
    latencies: list[float] = field(default_factory=list, init=False)

    def join(
        self,
        manifest: dict[str, Any],
        environment: dict[str, str],
        *,
        match_by_position: bool = False,
        shard: str | None = None,
        shards: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"manifest": manifest, "environment": environment}
        if match_by_position:
            body["match_by_position"] = True
        if shard:
            body["shard"] = shard
            if type(shards) is int and shard.isascii() and shard.isdecimal() and 1 <= int(shard) <= shards:
                body["shards"] = shards
        # The manifest can be several MB, so give it time to upload.
        return self._post("join", body, first_timeout_s=self.max_timeout_s)

    def claim(self, want_ms: int = 0) -> dict[str, Any]:
        """Claim work. ``want_ms`` asks for at least that much estimated work, as several files if need be."""
        body: dict[str, Any] = {"request": uuid.uuid4().hex}
        if want_ms > 0:
            body["want_ms"] = want_ms
        return self._post("claim", body)

    def heartbeat(self, leases: list[str]) -> dict[str, Any]:
        return self._post("heartbeat", {"leases": leases}, deadline_s=min(self.deadline_s, 10.0))

    def report(self, files: list[dict[str, Any]]) -> dict[str, Any]:
        """Report finished files, each ``{"lease", "file", "results"}``."""
        return self._post("report", {"files": files})

    def release(self, leases: list[str]) -> dict[str, Any]:
        return self._post("release", {"leases": leases}, deadline_s=min(self.deadline_s, 5.0))

    def status(self) -> dict[str, Any]:
        return self._request("GET", "status", None, self.deadline_s)

    def _post(
        self,
        op: str,
        body: dict[str, Any],
        deadline_s: float | None = None,
        first_timeout_s: float | None = None,
    ) -> dict[str, Any]:
        payload = {"worker": self.worker, "attempt": self.attempt, **body}
        return self._request(
            "POST", op, payload, self.deadline_s if deadline_s is None else deadline_s, first_timeout_s
        )

    def _request(
        self,
        method: str,
        op: str,
        body: dict[str, Any] | None,
        deadline_s: float,
        first_timeout_s: float | None = None,
    ) -> dict[str, Any]:
        build = urllib.parse.quote(self.build, safe="")
        url = f"{self.url.rstrip('/')}/{PROTOCOL}/builds/{build}/{op}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": f"pytest-hopper/{__version__}"}

        give_up = time.monotonic() + deadline_s
        delay = 0.2
        timeout = self.first_timeout_s if first_timeout_s is None else first_timeout_s
        last_error = "no attempt made"
        refused_before = False
        while True:
            started = time.monotonic()
            token = None
            try:
                token = self.token.token() if isinstance(self.token, GitHubIdentity) else self.token
                if token:
                    headers["Authorization"] = f"Bearer {token}"
                req = urllib.request.Request(url, data=data, method=method, headers=headers)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read() or b"{}")
            except urllib.error.HTTPError as exc:
                parsed = _error_body(exc)
                if exc.code == 409:
                    raise Conflict(parsed.get("error", "conflict"), parsed.get("message", str(exc)), parsed) from exc
                if exc.code == 401 and token and isinstance(self.token, GitHubIdentity) and not refused_before:
                    # It may have expired on the way. Try once more with a new one.
                    refused_before = True
                    self.token.reject(token)
                    continue
                if exc.code < 500 and exc.code != 429:
                    raise HopperError(f"coordinator rejected {op}: {parsed.get('message', exc)}") from exc
                last_error = f"HTTP {exc.code}"
            except (urllib.error.URLError, OSError, ValueError) as exc:
                # ValueError covers a truncated JSON body from a dropped connection.
                last_error = str(getattr(exc, "reason", exc))
            finally:
                self.latencies.append(time.monotonic() - started)
            if time.monotonic() + delay > give_up:
                raise Unavailable(
                    f"cannot reach the Hopper coordinator at {self.url} ({op}: {last_error}) after {deadline_s:.0f}s"
                )
            self.retries += 1
            self.sleep(delay * (0.5 + random.random()))
            delay = min(delay * 2, 5.0)
            timeout = min(timeout * 2, self.max_timeout_s)


def _error_body(exc: urllib.error.HTTPError) -> dict[str, Any]:
    try:
        parsed = json.loads(exc.read() or b"{}")
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}
