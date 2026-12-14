"""Adzuna search API client: a hard daily call budget, retries, and paging.

Adzuna has no free tier for ongoing use (ADR 010), so every call is counted
against `ADZUNA_MAX_CALLS_PER_DAY`, saved on disk, before it is sent. Failed
calls count too: Adzuna bills them the same way.
"""

from __future__ import annotations

import json
import logging
import random
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx

from techpulse.config import Settings

log = logging.getLogger(__name__)

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})

# Tech CDI offers in France: the IT category, permanent contracts only.
SEARCH_QUERY: dict[str, str | int] = {
    "category": "it-jobs",
    "permanent": 1,
    "sort_by": "date",
}


class AdzunaError(RuntimeError):
    """The Adzuna API could not be used. Messages never contain the app key."""


class CallBudgetExhausted(AdzunaError):  # noqa: N818 - reads better than ...Error here
    """Today's call budget is used up; no request was sent."""


def _utc_today() -> date:
    return datetime.now(UTC).date()


@dataclass
class DailyCallBudget:
    """Counts API calls per UTC day in a small JSON file, so the cap holds across runs."""

    path: Path
    limit: int
    today: Callable[[], date] = _utc_today

    def used(self) -> int:
        if not self.path.exists():
            return 0
        state = json.loads(self.path.read_text(encoding="utf-8"))
        if state.get("date") != self.today().isoformat():
            return 0
        return int(state.get("calls", 0))

    def remaining(self) -> int:
        return max(self.limit - self.used(), 0)

    def consume(self) -> None:
        """Record one call, or raise if the budget is already used up."""
        used = self.used()
        if used >= self.limit:
            raise CallBudgetExhausted(f"Adzuna call budget used up ({used}/{self.limit} today)")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        state = {"date": self.today().isoformat(), "calls": used + 1}
        self.path.write_text(json.dumps(state), encoding="utf-8")


@dataclass(frozen=True)
class Page:
    """One search results page, exactly as Adzuna returned it."""

    number: int
    payload: dict[str, Any]
    fetched_at: datetime

    @property
    def offers(self) -> list[dict[str, Any]]:
        results = self.payload.get("results", [])
        return list(results) if isinstance(results, list) else []


@dataclass
class AdzunaClient:
    settings: Settings
    http: httpx.Client
    budget: DailyCallBudget
    max_attempts: int = 3
    backoff_seconds: float = 2.0
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    _app_key: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        if not self.settings.has_adzuna_credentials or self.settings.adzuna_app_key is None:
            raise AdzunaError("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set")
        self._app_key = self.settings.adzuna_app_key.get_secret_value()

    def search(self, page: int, *, max_days_old: int | None = None) -> Page:
        """Fetch one results page. Retries throttling, server errors and network errors."""
        params: dict[str, str | int] = {
            "app_id": self.settings.adzuna_app_id or "",
            "app_key": self._app_key,
            "results_per_page": self.settings.adzuna_results_per_page,
            **SEARCH_QUERY,
        }
        if max_days_old is not None:
            params["max_days_old"] = max_days_old
        url = f"{self.settings.adzuna_base_url.rstrip('/')}/search/{page}"

        for attempt in range(1, self.max_attempts + 1):
            self.budget.consume()
            last = attempt == self.max_attempts
            try:
                response = self.http.get(url, params=params)
            except httpx.TransportError as exc:
                # Don't include the exception text: it can contain the URL, and so the key.
                if last:
                    raise AdzunaError(
                        f"page {page}: network error ({type(exc).__name__})"
                    ) from None
                self._wait(attempt, None)
                continue
            if response.status_code == httpx.codes.OK:
                return Page(number=page, payload=response.json(), fetched_at=self.clock())
            if response.status_code in RETRY_STATUSES and not last:
                self._wait(attempt, response.headers.get("Retry-After"))
                continue
            raise AdzunaError(f"page {page}: HTTP {response.status_code}")
        raise AssertionError("unreachable")  # pragma: no cover

    def _wait(self, attempt: int, retry_after: str | None) -> None:
        if retry_after is not None and retry_after.isdigit():
            delay = float(retry_after)
        else:
            delay = self.backoff_seconds * 2 ** (attempt - 1) + random.uniform(0, 1)  # noqa: S311
        log.warning("Adzuna call failed, retrying in %.1f s (attempt %d)", delay, attempt)
        self.sleep(delay)


def iter_live_pages(
    client: AdzunaClient, *, max_days_old: int | None = 1, max_pages: int | None = None
) -> Iterator[Page]:
    """Page through today's search until the results run out, or the budget does.

    Running out of budget ends the run cleanly with what was fetched so far.
    """
    page_number = 1
    seen = 0
    while max_pages is None or page_number <= max_pages:
        try:
            page = client.search(page_number, max_days_old=max_days_old)
        except CallBudgetExhausted as exc:
            log.warning("%s; stopping after %d pages", exc, page_number - 1)
            return
        yield page
        seen += len(page.offers)
        total = int(page.payload.get("count") or 0)
        if not page.offers or seen >= total:
            return
        page_number += 1


def iter_recorded_pages(directory: Path) -> Iterator[Page]:
    """Replay pages saved by `scripts/record_adzuna_fixtures.py`, with their recording time."""
    manifest_file = directory / "manifest.json"
    if not manifest_file.exists():
        raise AdzunaError(f"no manifest.json in {directory}")
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    fetched_at = datetime.strptime(manifest["recorded_at"], "%Y-%m-%dT%H%M%SZ").replace(tzinfo=UTC)
    for path in sorted(directory.glob("page_*.json")):
        number = int(path.stem.removeprefix("page_"))
        payload = json.loads(path.read_text(encoding="utf-8"))
        yield Page(number=number, payload=payload, fetched_at=fetched_at)
