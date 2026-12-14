"""Adzuna ingestion (ADR 010): client, call budget, and recorded-page replay."""

from techpulse.ingest.adzuna.client import (
    AdzunaClient,
    AdzunaError,
    CallBudgetExhausted,
    DailyCallBudget,
    Page,
    iter_live_pages,
    iter_recorded_pages,
)

__all__ = [
    "AdzunaClient",
    "AdzunaError",
    "CallBudgetExhausted",
    "DailyCallBudget",
    "Page",
    "iter_live_pages",
    "iter_recorded_pages",
]
