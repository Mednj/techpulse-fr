# TechPulse FR

**An open data platform that measures the French tech job market:** which skills are rising, which companies are hiring, where the jobs are and what they pay, based on permanent (CDI) tech job offers.

> 🚧 **Status: Phase 0 — project setup.** Nothing is published yet. Follow the build in the [delivery plan](docs/TECHNICAL_DESIGN.md#15-delivery-plan).

## How it works

```mermaid
flowchart LR
    FT[France Travail API] --> ING[Ingestion<br/>Python + dlt]
    ING --> BR[(Bronze<br/>raw)]
    BR --> DBT[dbt + DuckDB<br/>silver → gold]
    DBT <--> LLM[Skill extraction<br/>dictionary + local Ollama model]
    DBT --> R2[(Cloudflare R2<br/>open data Parquet)]
    R2 --> DASH[Evidence dashboard<br/>Cloudflare Pages, FR + EN]
    DAG[Dagster] -. orchestrates .-> ING & DBT & LLM
    DAG -. alerts .-> TG[Telegram]
```

- **Free to run:** open-source tools and free tiers only, including a local LLM.
- **Lakehouse:** raw data is never modified, kept 12 months, and every number can be rebuilt from it.
- **Tested data:** dbt tests and contracts block publishing when something looks wrong.
- **Open data:** the final tables are published as Parquet files anyone can download.

Full architecture: [docs/TECHNICAL_DESIGN.md](docs/TECHNICAL_DESIGN.md).

## Quickstart

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env    # add your France Travail API credentials
uv run techpulse doctor
uv run techpulse ingest adzuna --recording tests/fixtures/adzuna/recording   # loads 3 synthetic offers into data/bronze
```

Setup details, including how to get France Travail credentials: [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Development

```bash
uv run pre-commit install
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

## Data sources and licence

- Job offers: [Adzuna](https://www.adzuna.fr) API (*Jobs by Adzuna*), and France Travail's *Offres d'emploi* API once access is granted, each used under its terms of use.
- Code: [MIT](LICENSE).

Legal (French): [mentions légales](docs/legal/mentions-legales.md) · [conditions d'utilisation](docs/legal/conditions-utilisation.md) · [politique de confidentialité](docs/legal/politique-confidentialite.md)
