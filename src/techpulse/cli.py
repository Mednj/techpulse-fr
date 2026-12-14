"""Command-line entry point: `techpulse ...`."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import httpx
import typer

from techpulse import __version__
from techpulse.config import get_settings
from techpulse.doctor import Status, run_all

if TYPE_CHECKING:
    from techpulse.ingest.adzuna import Page

app = typer.Typer(
    help="TechPulse FR — French tech job market data platform.",
    no_args_is_help=True,
)

ingest_app = typer.Typer(help="Load raw offers into the bronze layer.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")

_SYMBOLS = {Status.OK: "[ OK ]", Status.WARN: "[WARN]", Status.FAIL: "[FAIL]"}


@app.command()
def version() -> None:
    """Print the TechPulse FR version."""
    typer.echo(__version__)


@app.command()
def doctor() -> None:
    """Check that this machine is ready to run the pipeline."""
    settings = get_settings()
    with httpx.Client(timeout=10.0) as http:
        results = run_all(settings, http)

    width = max(len(r.name) for r in results)
    for r in results:
        typer.echo(f"{_SYMBOLS[r.status]} {r.name.ljust(width)}  {r.detail}")

    if any(r.status is Status.FAIL for r in results):
        raise typer.Exit(code=1)


@ingest_app.command("adzuna")
def ingest_adzuna(
    recording: Annotated[
        Path | None,
        typer.Option(
            help="Replay pages saved by scripts/record_adzuna_fixtures.py (no API calls)."
        ),
    ] = None,
    max_days_old: Annotated[int, typer.Option(help="Live mode: only offers this recent.")] = 1,
    max_pages: Annotated[
        int | None, typer.Option(help="Live mode: stop after this many pages.")
    ] = None,
) -> None:
    """Load Adzuna tech CDI offers into bronze, live or from a recording."""
    # Imported here so `doctor` and `version` stay fast and don't load dlt.
    from techpulse.ingest.adzuna import (
        AdzunaClient,
        AdzunaError,
        DailyCallBudget,
        iter_live_pages,
        iter_recorded_pages,
    )
    from techpulse.ingest.bronze import adzuna_offers, load_to_bronze

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    settings = get_settings()

    def load(pages: Iterable[Page]) -> None:
        summary = load_to_bronze(
            adzuna_offers(pages),
            source="adzuna",
            bronze_path=settings.bronze_path,
            pipelines_dir=settings.dlt_pipelines_dir,
        )
        typer.echo(f"Loaded {summary.rows} offers into {summary.folder} (load {summary.load_id})")

    if recording is not None:
        try:
            load(iter_recorded_pages(recording))
        except AdzunaError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(code=1) from None
        return

    if settings.adzuna_max_calls_per_day <= 0:
        typer.echo("Adzuna is switched off (ADZUNA_MAX_CALLS_PER_DAY=0; no free tier, ADR 010).")
        return
    budget = DailyCallBudget(
        settings.state_path / "adzuna_calls.json", settings.adzuna_max_calls_per_day
    )
    with httpx.Client(timeout=30.0) as http:
        try:
            client = AdzunaClient(settings, http, budget)
            load(iter_live_pages(client, max_days_old=max_days_old, max_pages=max_pages))
        except AdzunaError as exc:
            typer.echo(f"Error: {exc}", err=True)
            raise typer.Exit(code=1) from None
    typer.echo(f"Adzuna calls used today: {budget.used()}/{budget.limit}")


if __name__ == "__main__":
    app()
