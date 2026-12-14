"""Command-line entry point: `techpulse ...`."""

from __future__ import annotations

import httpx
import typer

from techpulse import __version__
from techpulse.config import get_settings
from techpulse.doctor import Status, run_all

app = typer.Typer(
    help="TechPulse FR — French tech job market data platform.",
    no_args_is_help=True,
)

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


if __name__ == "__main__":
    app()
