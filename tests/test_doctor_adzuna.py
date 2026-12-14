from __future__ import annotations

import httpx
import pytest
import respx

from techpulse.config import Settings
from techpulse.doctor import Status, check_adzuna, run_all

SEARCH_URL = "https://api.adzuna.com/v1/api/jobs/fr/search/1"
TOKEN_URL = Settings().ft_auth_url
OLLAMA_TAGS = "http://localhost:11434/api/tags"


@pytest.fixture
def adzuna_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADZUNA_APP_ID", "app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "super-secret-key")
    monkeypatch.setenv("ADZUNA_MAX_CALLS_PER_DAY", "5")


@respx.mock
def test_adzuna_switched_off_makes_no_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADZUNA_APP_ID", "app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "super-secret-key")
    route = respx.get(SEARCH_URL)
    with httpx.Client() as http:
        result = check_adzuna(Settings(), http)
    assert result.status is Status.WARN
    assert "switched off" in result.detail
    assert not route.called


def test_adzuna_without_keys_is_a_warning() -> None:
    with httpx.Client() as http:
        assert check_adzuna(Settings(), http).status is Status.WARN


@respx.mock
@pytest.mark.usefixtures("adzuna_keys")
def test_adzuna_keys_work() -> None:
    route = respx.get(SEARCH_URL).mock(
        return_value=httpx.Response(200, json={"count": 12345, "results": []})
    )
    with httpx.Client() as http:
        result = check_adzuna(Settings(), http)
    assert result.status is Status.OK
    assert "12,345" in result.detail
    assert route.calls.last.request.url.params["category"] == "it-jobs"


@respx.mock
@pytest.mark.usefixtures("adzuna_keys")
@pytest.mark.parametrize(
    "response",
    [httpx.Response(401, text="bad key"), httpx.Response(200, text="not json")],
)
def test_adzuna_errors_never_leak_the_key(response: httpx.Response) -> None:
    respx.get(SEARCH_URL).mock(return_value=response)
    with httpx.Client() as http:
        result = check_adzuna(Settings(), http)
    assert result.status is Status.FAIL
    assert "super-secret-key" not in result.detail


@respx.mock
@pytest.mark.usefixtures("adzuna_keys")
def test_network_error_never_leaks_the_key() -> None:
    respx.get(SEARCH_URL).mock(side_effect=httpx.ConnectError("boom"))
    with httpx.Client() as http:
        result = check_adzuna(Settings(), http)
    assert result.status is Status.FAIL
    assert "super-secret-key" not in result.detail


@respx.mock
@pytest.mark.usefixtures("adzuna_keys")
def test_france_travail_failure_is_downgraded_when_adzuna_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FT_CLIENT_ID", "id")
    monkeypatch.setenv("FT_CLIENT_SECRET", "secret")
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_client"}))
    respx.get(SEARCH_URL).mock(return_value=httpx.Response(200, json={"count": 1}))
    respx.get(OLLAMA_TAGS).mock(side_effect=httpx.ConnectError("refused"))

    with httpx.Client() as http:
        results = {r.name: r for r in run_all(Settings(), http)}

    assert results["Adzuna API"].status is Status.OK
    assert results["France Travail API"].status is Status.WARN
    assert "another source works" in results["France Travail API"].detail


@respx.mock
def test_france_travail_failure_stays_a_failure_without_another_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FT_CLIENT_ID", "id")
    monkeypatch.setenv("FT_CLIENT_SECRET", "secret")
    respx.post(TOKEN_URL).mock(return_value=httpx.Response(400, json={"error": "invalid_client"}))
    respx.get(OLLAMA_TAGS).mock(side_effect=httpx.ConnectError("refused"))

    with httpx.Client() as http:
        results = {r.name: r for r in run_all(Settings(), http)}

    assert results["France Travail API"].status is Status.FAIL
