# Runbook

How to set up and operate TechPulse FR. This grows phase by phase.

## 1. Set up a machine (Phase 0)

### 1.1 Install the tools

| Tool | Why | Install |
|---|---|---|
| Python 3.12+ | runtime | python.org or your package manager |
| uv | dependencies and virtualenv | `pip install uv` or the official installer |
| Git | version control | git-scm.com |
| Ollama | local LLM (needed from Phase 3) | ollama.com, or `winget install Ollama.Ollama` on Windows |

### 1.2 Get the code running

```bash
git clone <repo-url> techpulse-fr
cd techpulse-fr
uv sync
cp .env.example .env        # then fill in the values
uv run pre-commit install   # run lint/format/secret checks before each commit
uv run techpulse doctor
```

`techpulse doctor` checks Python, the contract scope, the warehouse folder, France Travail credentials (by requesting a real token), Ollama and Telegram. `WARN` lines are fine until the phase that needs them; any `FAIL` exits with code 1.

### 1.3 Get France Travail API credentials

1. Create an account on **francetravail.io** (the developer portal) and sign in.
2. Create a new application (any name, e.g. "TechPulse FR").
3. Add the **Offres d'emploi v2** API to the application.
4. Copy the application's **client ID** and **client secret** into `.env` as `FT_CLIENT_ID` and `FT_CLIENT_SECRET`.
5. Run `uv run techpulse doctor`. The France Travail line should say `access token obtained`.
   - If it fails with an `invalid_scope` error, copy the scope shown for your app on francetravail.io into `FT_SCOPE` in `.env`.

Never commit `.env`, and never paste the secret into an issue or a chat.

### 1.3b France Travail access status (2026-12-14)

The *Offres d'emploi v2* API is **restricted**: it can't be added to an app in self-service anymore, and access is requested through the francetravail.io contact form (see [ADR 010](adr/0010-adzuna-interim-source.md)). Until it's granted, `techpulse doctor` reports the France Travail token as refused (`invalid_client`). That's expected, and it's only a warning once Adzuna works.

### 1.3c Adzuna API keys (paid; used once for sample data)

Adzuna has no free tier for ongoing use (25 test calls per account, see [ADR 010](adr/0010-adzuna-interim-source.md)). Keep `ADZUNA_MAX_CALLS_PER_DAY=0` unless a paid plan is in place; with 0, nothing calls Adzuna. The steps below are kept for reference.

1. Create a free developer account at **developer.adzuna.com** (no payment details needed).
2. Copy the **Application ID** and **Application Key** from the dashboard into `.env` as `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
3. Note the call quotas shown in the dashboard and record them in [ADR 009](adr/0009-free-tier-limits.md); lower `ADZUNA_MAX_CALLS_PER_DAY` if needed.
4. With a call budget above 0, `uv run techpulse doctor` checks the keys with one real API call.
5. To record sample data: `uv run python scripts/record_adzuna_fixtures.py --pages 20` (one call per page; files go to the gitignored `data/fixtures/adzuna/`).

### 1.4 Prepare Ollama (can wait until Phase 3)

```bash
ollama pull qwen2.5:1.5b
uv run techpulse doctor     # the Ollama line should now be OK
```

The default is the smallest model that handles French and English text and JSON output. If the host has more RAM or a GPU, a larger model can be tried in Phase 3; the evaluation set decides whether it's worth it. Change it with `OLLAMA_MODEL` in `.env`.

### 1.5 Record the host's specs

Two machines are involved:

| Machine | Role | OS | RAM | GPU |
|---|---|---|---|---|
| Development laptop | testing only | Windows 11 | 16 GB | RTX 3060 Laptop, 6 GB |
| Job Watcher server | **production** (always on) | _to fill_ | _limited_ | _none assumed_ |

The production server has limited resources, so **the pipeline is sized for it, not for the laptop**: the default `OLLAMA_MODEL` stays the small `qwen2.5:1.5b`, and the LLM step keeps its per-run time budget. Don't tune anything to the laptop's GPU. Fill in the server's specs when it's set up; they also decide how Dagster runs as a service (Windows service vs. systemd).

On Windows (PowerShell): `Get-CimInstance Win32_ComputerSystem | Select TotalPhysicalMemory` and `Get-CimInstance Win32_VideoController | Select Name`.
On Linux: `free -h` and `nvidia-smi` (if there's an NVIDIA GPU).

## 2. Day-to-day commands

| Command | What it does |
|---|---|
| `uv run techpulse doctor` | environment check |
| `uv run ruff check . && uv run ruff format --check .` | lint and format check |
| `uv run mypy` | type check |
| `uv run pytest` | tests (offline, no real API calls) |
| `uv run techpulse ingest adzuna --recording data/fixtures/adzuna/<stamp>` | load a recording into bronze (no API calls) |
| `uv run techpulse ingest adzuna` | live Adzuna load of the last day's offers; does nothing while `ADZUNA_MAX_CALLS_PER_DAY=0` |

Later phases add: `techpulse build`, `techpulse publish`, and the Dagster UI.

## 3. Ingestion (Phase 1)

### 3.1 Where raw offers go

Each load appends one JSON-lines file under `data/bronze/<source>/offers/<YYYY-MM-DD>/`, one row per offer, nested fields kept as the source returned them, plus `_source`, `_fetched_at`, `_loaded_at`, `_page` and dlt's `_dlt_load_id`. The `_dlt_*` folders next to `offers/` are dlt's own bookkeeping.

Read bronze directly with DuckDB:

```sql
select count(*), min(created), max(created)
from read_json_auto('data/bronze/adzuna/offers/*/*.jsonl');
```

Bronze is append-only: loading the same recording twice stores it twice. Silver (Phase 2) deduplicates on `(source, offer_id)`.

### 3.2 Adzuna call budget

Every live call, failed ones included, is counted in `data/state/adzuna_calls.json` **before** it is sent, per UTC day. When `ADZUNA_MAX_CALLS_PER_DAY` is reached the run stops cleanly and keeps what it fetched. Throttling (429) and server errors (5xx) are retried up to 3 times with exponential backoff, honouring `Retry-After`. Errors never print the app key.

### 3.3 Privacy notes

- dlt's anonymous usage telemetry is switched off in code (`RUNTIME__DLTHUB_TELEMETRY=false`).
- Recordings of real offers stay in `data/` (gitignored). The test fixtures in `tests/fixtures/` are synthetic.
- Bronze folders older than 12 months must be deleted (privacy policy); the retention job comes with orchestration (Phase 5).
