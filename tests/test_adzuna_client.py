from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
import respx

from techpulse.config import Settings
from techpulse.ingest.adzuna import (
    AdzunaClient,
    AdzunaError,
    CallBudgetExhausted,
    DailyCallBudget,
    iter_live_pages,
    iter_recorded_pages,
)

FIXTURES = Path(__file__).parent / "fixtures" / "adzuna" / "recording"
SEARCH = "https://api.adzuna.com/v1/api/jobs/fr/search"
KEY = "super-secret-key"


def _page(n: int) -> dict[str, object]:
    return json.loads((FIXTURES / f"page_{n:03d}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("ADZUNA_APP_ID", "app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", KEY)
    monkeypatch.setenv("ADZUNA_RESULTS_PER_PAGE", "2")
    return Settings()


def _client(
    settings: Settings, http: httpx.Client, tmp_path: Path, limit: int = 10
) -> AdzunaClient:
    budget = DailyCallBudget(tmp_path / "calls.json", limit)
    return AdzunaClient(settings, http, budget, sleep=lambda _: None)


# --- call budget ---


def test_budget_counts_calls_across_instances(tmp_path: Path) -> None:
    path = tmp_path / "state" / "calls.json"
    DailyCallBudget(path, 2).consume()
    again = DailyCallBudget(path, 2)
    assert again.used() == 1
    again.consume()
    with pytest.raises(CallBudgetExhausted):
        DailyCallBudget(path, 2).consume()


def test_budget_resets_on_a_new_day(tmp_path: Path) -> None:
    path = tmp_path / "calls.json"
    DailyCallBudget(path, 1, today=lambda: date(2026, 12, 14)).consume()
    tomorrow = DailyCallBudget(path, 1, today=lambda: date(2026, 12, 15))
    assert tomorrow.used() == 0
    tomorrow.consume()


def test_zero_budget_sends_nothing(settings: Settings, tmp_path: Path) -> None:
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(f"{SEARCH}/1")
        with httpx.Client() as http:
            client = _client(settings, http, tmp_path, limit=0)
            with pytest.raises(CallBudgetExhausted):
                client.search(1)
    assert not route.called


# --- client ---


def test_client_needs_keys(tmp_path: Path) -> None:
    with httpx.Client() as http, pytest.raises(AdzunaError):
        _client(Settings(), http, tmp_path)


@respx.mock
def test_search_sends_the_cdi_tech_query(settings: Settings, tmp_path: Path) -> None:
    route = respx.get(f"{SEARCH}/1").mock(return_value=httpx.Response(200, json=_page(1)))
    with httpx.Client() as http:
        page = _client(settings, http, tmp_path).search(1, max_days_old=1)
    params = route.calls.last.request.url.params
    assert params["category"] == "it-jobs"
    assert params["permanent"] == "1"
    assert params["max_days_old"] == "1"
    assert params["results_per_page"] == "2"
    assert len(page.offers) == 2


@respx.mock
def test_retries_server_errors_and_counts_every_call(settings: Settings, tmp_path: Path) -> None:
    respx.get(f"{SEARCH}/1").mock(
        side_effect=[httpx.Response(503), httpx.Response(200, json=_page(1))]
    )
    with httpx.Client() as http:
        client = _client(settings, http, tmp_path)
        page = client.search(1)
    assert len(page.offers) == 2
    assert client.budget.used() == 2


@respx.mock
def test_retry_after_header_is_respected(settings: Settings, tmp_path: Path) -> None:
    respx.get(f"{SEARCH}/1").mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "7"}),
            httpx.Response(200, json=_page(1)),
        ]
    )
    waits: list[float] = []
    with httpx.Client() as http:
        client = AdzunaClient(
            settings, http, DailyCallBudget(tmp_path / "c.json", 5), sleep=waits.append
        )
        client.search(1)
    assert waits == [7.0]


@respx.mock
def test_client_errors_are_not_retried_and_hide_the_key(settings: Settings, tmp_path: Path) -> None:
    route = respx.get(f"{SEARCH}/1").mock(return_value=httpx.Response(401, text=f"bad key {KEY}"))
    with httpx.Client() as http, pytest.raises(AdzunaError) as excinfo:
        _client(settings, http, tmp_path).search(1)
    assert route.call_count == 1
    assert KEY not in str(excinfo.value)


@respx.mock
def test_network_errors_hide_the_key(settings: Settings, tmp_path: Path) -> None:
    respx.get(f"{SEARCH}/1").mock(side_effect=httpx.ConnectError(f"failed for app_key={KEY}"))
    with httpx.Client() as http, pytest.raises(AdzunaError) as excinfo:
        _client(settings, http, tmp_path).search(1)
    assert KEY not in str(excinfo.value)


# --- paging ---


@respx.mock
def test_live_paging_stops_when_all_offers_are_seen(settings: Settings, tmp_path: Path) -> None:
    respx.get(f"{SEARCH}/1").mock(return_value=httpx.Response(200, json=_page(1)))
    respx.get(f"{SEARCH}/2").mock(return_value=httpx.Response(200, json=_page(2)))
    page_3 = respx.get(f"{SEARCH}/3")
    with httpx.Client() as http:
        pages = list(iter_live_pages(_client(settings, http, tmp_path)))
    assert [p.number for p in pages] == [1, 2]
    assert sum(len(p.offers) for p in pages) == 3
    assert not page_3.called


@respx.mock
def test_live_paging_stops_cleanly_when_budget_runs_out(settings: Settings, tmp_path: Path) -> None:
    respx.get(f"{SEARCH}/1").mock(return_value=httpx.Response(200, json=_page(1)))
    with httpx.Client() as http:
        pages = list(iter_live_pages(_client(settings, http, tmp_path, limit=1)))
    assert [p.number for p in pages] == [1]


def test_recorded_pages_replay_in_order_with_recording_time() -> None:
    pages = list(iter_recorded_pages(FIXTURES))
    assert [p.number for p in pages] == [1, 2]
    assert pages[0].fetched_at == datetime(2026, 12, 14, 20, 48, 27, tzinfo=UTC)


def test_recorded_pages_need_a_manifest(tmp_path: Path) -> None:
    with pytest.raises(AdzunaError):
        list(iter_recorded_pages(tmp_path))
