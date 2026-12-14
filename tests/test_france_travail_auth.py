from __future__ import annotations

import httpx
import pytest
import respx

from techpulse.ingest.france_travail import FranceTravailAuthError, TokenProvider

TOKEN_URL = "https://auth.example.test/token"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_provider(http: httpx.Client, clock: FakeClock) -> TokenProvider:
    return TokenProvider(
        client_id="id",
        client_secret="secret",
        token_url=TOKEN_URL,
        scope="api_offresdemploiv2 o2dsoffre",
        http=http,
        clock=clock,
    )


@respx.mock
def test_token_is_cached_until_close_to_expiry() -> None:
    route = respx.post(TOKEN_URL).mock(
        side_effect=[
            httpx.Response(200, json={"access_token": "first", "expires_in": 1499}),
            httpx.Response(200, json={"access_token": "second", "expires_in": 1499}),
        ]
    )
    clock = FakeClock()
    with httpx.Client() as http:
        provider = make_provider(http, clock)

        assert provider.get_token() == "first"
        clock.now += 1000  # still well before expiry
        assert provider.get_token() == "first"
        assert route.call_count == 1

        clock.now += 450  # inside the refresh margin
        assert provider.get_token() == "second"
        assert route.call_count == 2


@respx.mock
def test_request_uses_client_credentials_form() -> None:
    route = respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(200, json={"access_token": "t", "expires_in": 60 * 25})
    )
    with httpx.Client() as http:
        header = make_provider(http, FakeClock()).auth_header()

    assert header == {"Authorization": "Bearer t"}
    body = route.calls.last.request.content.decode()
    assert "grant_type=client_credentials" in body
    assert "scope=api_offresdemploiv2+o2dsoffre" in body


@respx.mock
def test_refused_credentials_raise_without_leaking_secret() -> None:
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(401, json={"error": "invalid_client"}))
    with httpx.Client() as http, pytest.raises(FranceTravailAuthError) as exc_info:
        make_provider(http, FakeClock()).get_token()

    message = str(exc_info.value)
    assert "401" in message
    assert "secret" not in message


@respx.mock
@pytest.mark.parametrize(
    "body",
    [{}, {"access_token": "", "expires_in": 100}, {"access_token": "t", "expires_in": 0}],
)
def test_unusable_token_bodies_are_rejected(body: dict[str, object]) -> None:
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(200, json=body))
    with httpx.Client() as http, pytest.raises(FranceTravailAuthError):
        make_provider(http, FakeClock()).get_token()


@respx.mock
def test_network_errors_are_wrapped() -> None:
    respx.post(TOKEN_URL).mock(side_effect=httpx.ConnectError("boom"))
    with httpx.Client() as http, pytest.raises(FranceTravailAuthError):
        make_provider(http, FakeClock()).get_token()
