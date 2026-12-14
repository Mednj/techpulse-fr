from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx
from typer.testing import CliRunner

from techpulse.cli import app
from techpulse.ingest.adzuna import AdzunaError, Page, iter_recorded_pages
from techpulse.ingest.bronze import adzuna_offers, load_to_bronze

FIXTURES = Path(__file__).parent / "fixtures" / "adzuna" / "recording"
runner = CliRunner()


def _bronze_rows(bronze: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for path in sorted(bronze.glob("adzuna/offers/*/*.jsonl")):
        rows += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return rows


def test_recorded_offers_land_in_a_dated_bronze_folder(tmp_path: Path) -> None:
    bronze = tmp_path / "bronze"
    summary = load_to_bronze(
        adzuna_offers(iter_recorded_pages(FIXTURES)),
        source="adzuna",
        bronze_path=bronze,
        pipelines_dir=tmp_path / "dlt",
    )
    assert summary.rows == 3
    day_folders = [p.name for p in (bronze / "adzuna" / "offers").iterdir()]
    assert len(day_folders) == 1
    assert len(day_folders[0]) == len("2026-12-14")

    rows = _bronze_rows(bronze)
    assert {r["id"] for r in rows} == {"5000000001", "5000000002", "5000000003"}
    first = rows[0]
    # Nested fields stay nested: bronze keeps what the source returned.
    assert isinstance(first["company"], dict)
    assert isinstance(first["location"], dict)
    assert first["_source"] == "adzuna"
    assert str(first["_fetched_at"]).startswith("2026-12-14T20:48:27")
    assert {"_loaded_at", "_dlt_load_id", "_page"} <= first.keys()


def test_loads_append(tmp_path: Path) -> None:
    for _ in range(2):
        load_to_bronze(
            adzuna_offers(iter_recorded_pages(FIXTURES)),
            source="adzuna",
            bronze_path=tmp_path / "bronze",
            pipelines_dir=tmp_path / "dlt",
        )
    assert len(_bronze_rows(tmp_path / "bronze")) == 6


def test_source_errors_surface_through_dlt(tmp_path: Path) -> None:
    def failing() -> Iterator[Page]:
        raise AdzunaError("page 1: HTTP 401")
        yield  # pragma: no cover

    with pytest.raises(AdzunaError, match="HTTP 401"):
        load_to_bronze(
            adzuna_offers(failing()),
            source="adzuna",
            bronze_path=tmp_path / "bronze",
            pipelines_dir=tmp_path / "dlt",
        )


# --- CLI ---


def test_cli_loads_a_recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DLT_PIPELINES_DIR", str(tmp_path / "dlt"))
    result = runner.invoke(app, ["ingest", "adzuna", "--recording", str(FIXTURES)])
    assert result.exit_code == 0, result.output
    assert "Loaded 3 offers" in result.output
    assert len(_bronze_rows(tmp_path / "data" / "bronze")) == 3


def test_cli_live_mode_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADZUNA_APP_ID", "app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "super-secret-key")
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get(url__startswith="https://api.adzuna.com/")
        result = runner.invoke(app, ["ingest", "adzuna"])
    assert result.exit_code == 0
    assert "switched off" in result.output
    assert not route.called


def test_cli_live_mode_respects_the_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADZUNA_APP_ID", "app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "super-secret-key")
    monkeypatch.setenv("ADZUNA_MAX_CALLS_PER_DAY", "1")
    monkeypatch.setenv("DLT_PIPELINES_DIR", str(tmp_path / "dlt"))
    page_1 = json.loads((FIXTURES / "page_001.json").read_text(encoding="utf-8"))
    with respx.mock() as mock:
        mock.get("https://api.adzuna.com/v1/api/jobs/fr/search/1").mock(
            return_value=httpx.Response(200, json=page_1)
        )
        result = runner.invoke(app, ["ingest", "adzuna"])
    assert result.exit_code == 0, result.output
    assert "Loaded 2 offers" in result.output
    assert "calls used today: 1/1" in result.output


def test_cli_reports_a_bad_recording_folder(tmp_path: Path) -> None:
    result = runner.invoke(app, ["ingest", "adzuna", "--recording", str(tmp_path)])
    assert result.exit_code == 1
    assert "manifest.json" in result.output
