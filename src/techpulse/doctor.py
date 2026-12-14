"""Environment checks behind `techpulse doctor`.

Each check returns a `CheckResult`. A `FAIL` means the pipeline cannot run;
a `WARN` means something is not set up yet but nothing is broken.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from enum import StrEnum

import httpx

from techpulse.config import Settings
from techpulse.ingest.france_travail import FranceTravailAuthError, TokenProvider


class Status(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: Status
    detail: str


def check_python() -> CheckResult:
    # The package itself requires 3.12+ (pyproject), so reaching this code means it's fine.
    return CheckResult("Python", Status.OK, ".".join(map(str, sys.version_info[:3])))


def check_contract_scope(settings: Settings) -> CheckResult:
    types = settings.contract_types
    if not types:
        return CheckResult("Contract scope", Status.FAIL, "FT_CONTRACT_TYPES is empty")
    return CheckResult("Contract scope", Status.OK, ", ".join(types))


def check_france_travail(settings: Settings, http: httpx.Client) -> CheckResult:
    name = "France Travail API"
    client_id, client_secret = settings.ft_client_id, settings.ft_client_secret
    if not client_id or client_secret is None or not client_secret.get_secret_value():
        return CheckResult(
            name, Status.WARN, "FT_CLIENT_ID / FT_CLIENT_SECRET not set (see docs/RUNBOOK.md)"
        )
    provider = TokenProvider(
        client_id=client_id,
        client_secret=client_secret.get_secret_value(),
        token_url=settings.ft_auth_url,
        scope=settings.ft_scope,
        http=http,
    )
    try:
        provider.get_token()
    except FranceTravailAuthError as exc:
        return CheckResult(name, Status.FAIL, str(exc))
    return CheckResult(name, Status.OK, "access token obtained")


def check_ollama(settings: Settings, http: httpx.Client) -> CheckResult:
    name = "Ollama"
    try:
        response = http.get(f"{settings.ollama_host.rstrip('/')}/api/tags")
        response.raise_for_status()
        models = {m.get("name", "") for m in response.json().get("models", [])}
    except (httpx.HTTPError, ValueError):
        return CheckResult(
            name, Status.WARN, f"not reachable at {settings.ollama_host} (needed from Phase 3)"
        )
    wanted = settings.ollama_model
    # Ollama names models "name:tag"; a bare name means ":latest".
    if wanted in models or f"{wanted}:latest" in models:
        return CheckResult(name, Status.OK, f"model {wanted} available")
    return CheckResult(name, Status.WARN, f"running, but model missing: ollama pull {wanted}")


def check_warehouse_dir(settings: Settings) -> CheckResult:
    directory = settings.warehouse_path.parent
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return CheckResult("Warehouse folder", Status.FAIL, f"{directory}: {exc}")
    if not os.access(directory, os.W_OK):
        return CheckResult("Warehouse folder", Status.FAIL, f"{directory} is not writable")
    return CheckResult("Warehouse folder", Status.OK, str(directory))


def check_telegram(settings: Settings) -> CheckResult:
    if settings.telegram_bot_token and settings.telegram_chat_id:
        return CheckResult("Telegram alerts", Status.OK, "configured")
    return CheckResult("Telegram alerts", Status.WARN, "not configured (needed from Phase 5)")


def check_adzuna(settings: Settings, http: httpx.Client) -> CheckResult:
    """One real search call (counts against the daily quota) to prove the keys work."""
    name = "Adzuna API"
    if not settings.has_adzuna_credentials or settings.adzuna_app_key is None:
        return CheckResult(
            name, Status.WARN, "ADZUNA_APP_ID / ADZUNA_APP_KEY not set (see docs/RUNBOOK.md)"
        )
    if settings.adzuna_max_calls_per_day <= 0:
        return CheckResult(
            name, Status.WARN, "switched off (ADZUNA_MAX_CALLS_PER_DAY=0; no free tier, ADR 010)"
        )
    try:
        response = http.get(
            f"{settings.adzuna_base_url.rstrip('/')}/search/1",
            params={
                "app_id": settings.adzuna_app_id,
                "app_key": settings.adzuna_app_key.get_secret_value(),
                "results_per_page": 1,
                "category": "it-jobs",
            },
        )
    except httpx.HTTPError as exc:
        # The exception text may contain the request URL, which holds the key: don't echo it.
        return CheckResult(name, Status.FAIL, f"request failed ({type(exc).__name__})")
    if response.status_code != httpx.codes.OK:
        return CheckResult(name, Status.FAIL, f"HTTP {response.status_code}")
    try:
        count = int(response.json().get("count", 0))
    except (ValueError, TypeError, AttributeError):
        return CheckResult(name, Status.FAIL, "unexpected response body")
    return CheckResult(name, Status.OK, f"keys work ({count:,} IT offers listed in France)")


_SOURCE_CHECKS = ("France Travail API", "Adzuna API")


def run_all(settings: Settings, http: httpx.Client) -> list[CheckResult]:
    results = [
        check_python(),
        check_contract_scope(settings),
        check_warehouse_dir(settings),
        check_france_travail(settings, http),
        check_adzuna(settings, http),
        check_ollama(settings, http),
        check_telegram(settings),
    ]
    # The pipeline needs at least one working job source, not all of them (ADR 010):
    # while another source works, a failing one is a warning, not a blocker.
    if any(r.name in _SOURCE_CHECKS and r.status is Status.OK for r in results):
        results = [
            CheckResult(r.name, Status.WARN, f"{r.detail} (another source works)")
            if r.name in _SOURCE_CHECKS and r.status is Status.FAIL
            else r
            for r in results
        ]
    return results
