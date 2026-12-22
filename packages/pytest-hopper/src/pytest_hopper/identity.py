"""Proves to the coordinator which repository a run belongs to, using GitHub's OIDC tokens.

A job with ``permissions: id-token: write`` can ask GitHub for a short-lived
signed token naming its repository. The token is made out to one coordinator
(its audience), so a coordinator cannot use it at another. It expires within
minutes, far sooner than a long suite, so it is replaced as it runs out.
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field

# Replace a token this long before it expires, so it is still valid on arrival
# even if this machine's clock is a little off.
_MARGIN_S = 60.0


@dataclass
class GitHubIdentity:
    request_url: str
    request_token: str = field(repr=False)
    audience: str
    _token: str = field(default="", repr=False)
    _good_until: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def token(self) -> str:
        """The current token, fetched if there is none or it is about to expire."""
        # Several threads ask at once; one fetches and the others wait for it.
        with self._lock:
            if not self._token or time.monotonic() >= self._good_until:
                self._token = self._fetch()
                self._good_until = time.monotonic() + max(_lifetime(self._token) - _MARGIN_S, 0)
            return self._token

    def reject(self, token: str) -> None:
        """The coordinator refused this token: fetch another next time."""
        with self._lock:
            if self._token == token:
                self._token = ""

    def _fetch(self) -> str:
        separator = "&" if "?" in self.request_url else "?"
        url = f"{self.request_url}{separator}audience={urllib.parse.quote(self.audience, safe='')}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.request_token}"})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read())["value"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            # OSError, so the client retries it like any other network failure.
            raise OSError(f"could not get an identity token from GitHub: {exc}") from exc


def from_environment(coordinator_url: str, env: Mapping[str, str] = os.environ) -> GitHubIdentity | None:
    """This job's identity, or None outside GitHub Actions or without ``id-token: write``."""
    url, token = env.get("ACTIONS_ID_TOKEN_REQUEST_URL"), env.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not url or not token:
        return None
    parts = urllib.parse.urlsplit(coordinator_url)
    return GitHubIdentity(url, token, audience=f"{parts.scheme}://{parts.netloc}".lower())


def _lifetime(token: str) -> float:
    """Seconds between a token's issue and expiry. Not verified: that is the coordinator's job."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(claims["exp"]) - float(claims["iat"])
    except (IndexError, ValueError, KeyError, TypeError):
        return 0.0
