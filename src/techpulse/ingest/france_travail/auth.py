"""OAuth2 client-credentials token handling for the France Travail partner APIs.

Tokens are short-lived. `TokenProvider` caches the current token and fetches a new
one shortly before it expires, so callers can simply ask for a token on every request.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

# Refresh this many seconds before the announced expiry, to absorb clock skew
# and the time a request spends in flight.
EXPIRY_MARGIN_S = 60


class FranceTravailAuthError(RuntimeError):
    """The token endpoint refused the credentials or returned an unusable answer."""


@dataclass(frozen=True)
class AccessToken:
    value: str
    expires_at: float  # monotonic clock, seconds


class TokenProvider:
    """Fetches and caches France Travail access tokens."""

    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        token_url: str,
        scope: str,
        http: httpx.Client,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_url = token_url
        self._scope = scope
        self._http = http
        self._clock = clock
        self._token: AccessToken | None = None

    def get_token(self) -> str:
        """Return a valid access token, fetching a new one if needed."""
        if self._token is None or self._clock() >= self._token.expires_at - EXPIRY_MARGIN_S:
            self._token = self._fetch()
        return self._token.value

    def auth_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.get_token()}"}

    def _fetch(self) -> AccessToken:
        try:
            response = self._http.post(
                self._token_url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "scope": self._scope,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        except httpx.HTTPError as exc:
            raise FranceTravailAuthError(f"Token request failed: {exc}") from exc

        if response.status_code != httpx.codes.OK:
            # Never echo the request (it contains the secret); the body is safe to show.
            raise FranceTravailAuthError(
                f"Token endpoint returned HTTP {response.status_code}: {response.text[:300]}"
            )

        try:
            payload = response.json()
            value = str(payload["access_token"])
            expires_in = float(payload.get("expires_in", 0))
        except (ValueError, KeyError, TypeError) as exc:
            raise FranceTravailAuthError("Token endpoint returned an unexpected body") from exc

        if not value or expires_in <= 0:
            raise FranceTravailAuthError("Token endpoint returned an empty or expired token")

        return AccessToken(value=value, expires_at=self._clock() + expires_in)
