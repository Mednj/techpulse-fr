# TechPulse FR — Technical Design

> Project: **TechPulse FR** (repo `techpulse-fr`, public).
> Status: **Draft v0.2**, 2026-12-14. v0.2 changes: project named; scope set to tech **CDI** offers (no internships); Job Watcher removed as a v1 source (it stays the final consumer); smallest Ollama model by default; bilingual FR/EN dashboard; DNS on Cloudflare. This document is the source of truth for the architecture; update it when a decision changes and record the reason in [§16 Decision log](#16-decision-log-adrs).

---

## 1. Purpose

Build an open, reproducible data platform that measures the **French tech job market**: which skills are rising or falling, which companies are hiring, where the jobs are, and what they pay. v1 focuses on **permanent contracts (CDI)** in tech; internships are explicitly out of scope.

It is both:

1. **A product.** A public dashboard on the owner's domain, refreshed daily, with a weekly "state of the market" summary designed to be shared on LinkedIn.
2. **A portfolio piece.** A small but production-shaped data platform (ingestion → lakehouse → dbt → data quality → orchestration → CI/CD → serving) whose every design choice can be explained in an interview.

### 1.1 Long-term goal

TechPulse FR will later be **integrated into Job Watcher** as a dedicated "Market" section, where the user can explore trends, skills in demand and the underlying offers. Everything in this design treats the **gold layer as a stable, versioned data contract** so that Job Watcher (and later an MCP server) can consume it without knowing how it was produced. See [§14](#14-future-integrations-not-in-v1).

### 1.2 Hard constraints

| Constraint | Consequence |
|---|---|
| **€0 running cost** | Only free tiers and open-source software. No paid cloud services, no paid LLM APIs. |
| **Local LLM only** | Skill extraction fallback runs on **Ollama** on the owner's machine. Slow is acceptable. |
| **Owner already has a domain (DNS on Cloudflare)** | Dashboard served on a subdomain, e.g. `pulse.<domain>`, attached to Cloudflare Pages in a few clicks. |
| **Scope: tech jobs, CDI** | Only IT/tech offers with a permanent contract in v1. No internships, no apprenticeships. The contract filter is a config value so CDD can be added later without redesign. |
| **Bilingual dashboard (FR + EN)** | Every page and chart label exists in French and English (§11). |
| **No AWS/Terraform in v1** | Kept as a later phase. Design stays portable (Parquet + SQL) so moving to S3/Athena later is a swap, not a rewrite. |
| **Legal and ethical data use** | Official API as primary source. Publish **aggregates only** for third-party-board data. Scrub personal data. |

### 1.3 Non-goals for v1

- The MCP server (noted for later, §14).
- The Job Watcher integration (noted for later, §14). Job Watcher is a **consumer** of TechPulse FR, not a source: its data is internship offers, which are out of scope here.
- Internship, apprenticeship, interim and fixed-term (CDD) offers.
- The AWS / Terraform deployment.
- Real-time streaming. Daily batch is enough for market trends.
- Scraping any new sources. v1 uses the France Travail API only.

---

## 2. High-level architecture

```mermaid
flowchart LR
    subgraph Sources
        FT[France Travail<br/>Offres d'emploi API v2<br/>access requested]
        AZ[Adzuna API<br/>interim source]
        RE[Recherche d'entreprises API<br/>api.gouv.fr]
        ESCO[ESCO skills taxonomy<br/>+ curated tech list]
    end

    subgraph Host["Pipeline host (always-on machine)"]
        ING[Ingestion<br/>Python + dlt]
        BR[(Bronze<br/>raw JSON / Parquet)]
        DBT[dbt-duckdb<br/>staging → intermediate → marts]
        LLM[Skill extractor<br/>Ollama local model]
        DUCK[(DuckDB<br/>warehouse.duckdb)]
        DAG[Dagster<br/>schedules · sensors · asset checks]
    end

    subgraph Free cloud
        R2[(Cloudflare R2<br/>gold Parquet snapshots<br/>= open data)]
        GHA[GitHub Actions<br/>CI + dashboard CD]
        CFP[Cloudflare Pages<br/>Evidence dashboard<br/>pulse.&lt;domain&gt;]
        TG[Telegram bot<br/>alerts + weekly digest]
    end

    FT --> ING
    AZ --> ING
    ING --> BR --> DBT
    RE --> DBT
    ESCO --> DBT
    DBT <--> LLM
    DBT --> DUCK
    DAG -. orchestrates .-> ING & DBT & LLM
    DUCK -- export gold --> R2
    R2 --> GHA --> CFP
    DAG -- failures, anomalies, digest --> TG
```

**One-sentence summary:** a Dagster-orchestrated daily batch on the owner's always-on machine pulls tech CDI offers from the France Travail API, lands them raw, transforms them with dbt in DuckDB (with a local Ollama model as a skill-extraction fallback), publishes the gold tables as Parquet to Cloudflare R2, and a GitHub Actions workflow rebuilds the static Evidence dashboard on Cloudflare Pages.

### 2.1 Why this split (host vs. cloud)

- **The pipeline runs on the owner's machine** because the Ollama model needs local compute and persistent disk, and free CI runners are ephemeral. This is the same machine that already runs Job Watcher 24/7 (hardware specs to be confirmed in Phase 0; until then we assume a modest machine and use the smallest model).
- **Everything public is in the free cloud** (R2, Pages, Actions) so the dashboard stays up even when the host is off. The worst case of a host outage is stale data, never a dead site.
- **The host never holds Cloudflare Pages credentials.** It only writes to one R2 bucket. Deployment is GitHub's job. This keeps the blast radius small.

---

## 3. Technology choices

| Layer | Choice | Why | Free-tier notes |
|---|---|---|---|
| Language | Python 3.12, managed with **uv** | Fast, reproducible lockfile | — |
| Ingestion | **dlt** (data load tool) + `httpx` | Incremental loading, schema evolution, load metadata out of the box | OSS |
| Warehouse | **DuckDB** (single file) | Fast columnar engine, zero ops, reads/writes Parquet natively | OSS |
| Transformations | **dbt-core + dbt-duckdb** | Industry standard, tests, docs, lineage | OSS |
| dbt packages | `dbt_utils`, `dbt_expectations` (or equivalent) | Generic tests, surrogate keys | OSS |
| Orchestration | **Dagster** OSS + `dagster-dbt` | Asset-based lineage, schedules, sensors, asset checks, nice UI to screenshot | OSS, self-hosted |
| Local LLM | **Ollama** with a small instruct model (§7.4) | Free, private, structured JSON output | Needs ~4–8 GB RAM |
| Object storage | **Cloudflare R2** | S3-compatible, no egress fees | Free tier: 10 GB storage (verify current limits) |
| Dashboard | **Evidence.dev** | SQL + Markdown → static site, reads Parquet via DuckDB | OSS |
| Hosting | **Cloudflare Pages** on a subdomain of the owner's domain | Free static hosting, custom domain, HTTPS | Free tier build limits apply (verify) |
| CI/CD | **GitHub Actions** | Free for public repos on standard runners (verify) | — |
| Alerts | **Telegram Bot API** (reuse the Job Watcher bot or a new one) | Already in the owner's toolbox | Free |
| Code quality | ruff, mypy, pytest, sqlfluff, pre-commit | Standard | OSS |

> **"Verify" markers**: free-tier limits change. Phase 0 includes checking each one and recording the numbers in §16.

---

## 4. Data sources

> **Status (2026-12-14):** France Travail made *Offres d'emploi v2* **restricted** in 2026; it can no longer be added to an app in self-service, and access is granted on request through the francetravail.io contact form. An access request was sent on 2026-12-14 (ticket INC2813495). **Adzuna turned out to have no free tier** (25 test calls only), so until France Travail answers there is **no live source**: development continues on 1,000 recorded Adzuna offers (ADR 010). Both plug in at the ingestion layer and land in the same silver model, so switching or combining them needs no redesign (ADR 010).

### 4.1 France Travail — Offres d'emploi API v2 (target primary source, access pending)

- **Access:** create a free application at francetravail.io, subscribe it to the *Offres d'emploi v2* API, get a `client_id` / `client_secret`.
- **Auth:** OAuth2 client-credentials flow. Tokens are short-lived; the client caches the token and refreshes it before expiry.
- **Search endpoint:** `GET /partenaire/offresdemploi/v2/offres/search` with filters (dates, domain/ROME codes, location, contract type) and a `range=start-end` pagination header/param.
- **Known constraints to design for** (to be **verified in Phase 1** against the current docs):
  - Page size is capped (around 150 results), and one query can only page through a limited window of results (a few thousand). **Strategy:** partition queries so each partition stays under the cap, by **department × creation-date window**, and split a partition further if it hits the cap.
  - Rate limits apply. The client uses a token-bucket limiter plus exponential backoff with jitter on 429 and 5xx responses.
  - Partial-content responses during pagination are normal and must not be treated as errors.
- **Contract filter:** `typeContrat = CDI` (configurable list, `FT_CONTRACT_TYPES=CDI`). Apprenticeship offers flagged as such by the API are excluded even when the contract type is CDI.
- **Scope filter:** the IT/telecom professional domain (ROME domain `M18` and the relevant ROME codes, e.g. development, infrastructure, data, security). The exact code list lives in a dbt seed so it is reviewable.
- **Useful fields (expected):** offer id, title, full description, creation/update dates, location (commune, postcode, coordinates), ROME code and label, company name (often missing or anonymised), contract type and nature, experience required, **structured `competences` list**, salary text, working hours, sector/NAF, company size band, origin (France Travail or a partner board, with URL).
- **Why France Travail fits the CDI scope:** CDI is the largest contract type on France Travail, and offers come with full descriptions and a structured skills list. Coverage is still not the whole market (some companies only post on LinkedIn or their own career sites); the methodology page says so.

### 4.1b Adzuna API (sample data; live use needs a paid plan)

- **What:** a job-search aggregator with a public REST API that covers France (`/v1/api/jobs/fr/search/{page}`). It republishes offers from many boards and career sites.
- **Access:** free developer account at developer.adzuna.com → `app_id` + `app_key`, passed as query parameters. No payment details.
- **Limits:** no free tier for ongoing use: a new account gets 25 test calls; the paid "API Access" plan gives 5,000 calls/month. The test calls were used once to record 1,000 offers as sample data. If a paid plan is ever accepted, the loader uses a **hard daily call budget** (`ADZUNA_MAX_CALLS_PER_DAY`) and an incremental window (`max_days_old=1`); about 4 calls/day cover the ~170 new tech CDI offers/day.
- **Query:** France, `category=it-jobs`, `permanent=1` (confirmed: all recorded offers are `permanent`), 50 results per page, sorted by date.
- **Fields:** id, title, description (**cut at 500 characters**), company, location hierarchy, category, contract type/time, salary min/max (sometimes Adzuna's estimate, flagged `salary_is_predicted`), created date, redirect URL.
- **Consequences for the design:**
  - Skill extraction runs on shorter text, so recall is lower; the evaluation set (§7.5) reports metrics per source.
  - No structured skills list (unlike France Travail's `competences`).
  - Predicted salaries are excluded from pay statistics.
  - "Time online" is not measurable without full sweeps, so `agg_offer_lifetime` is France Travail-only.
- **Terms:** listings may be published with Adzuna attribution. The dashboard shows **"Jobs by Adzuna"** with a link wherever Adzuna data appears, and the methodology page names the source. Aggregates only, as for every source.

### 4.2 Job Watcher — not a v1 source

Job Watcher collects **internship** offers for the owner's own searches, which are out of scope for TechPulse FR. It is therefore not ingested. The relationship runs the other way: Job Watcher will later **read** TechPulse FR's gold layer to power its Market page (§14.2). Adding Job Watcher as a source again later would only need a new loader and staging model.

### 4.3 Recherche d'entreprises API (enrichment)

- Free public API from api.gouv.fr (no key required at the time of writing — verify) that searches the French company register (SIRENE) by name.
- Used to resolve company names to a **SIREN**, then pull **NAF sector**, **headcount band**, and **category** (PME / ETI / grande entreprise).
- Called only for **new, unresolved company names**; results are cached in bronze (public company data, so the 12-month offer retention does not apply). Low volume, polite rate.

### 4.4 Skills taxonomy

- **ESCO** (EU skills taxonomy, free download) as a base vocabulary for broad skills.
- A **curated tech dictionary** maintained in the repo as `dbt/seeds/skills.csv`, the real workhorse:

  | Column | Example |
  |---|---|
  | `skill_id` | `python` |
  | `canonical_name` | `Python` |
  | `category` | `language` / `framework` / `cloud` / `data` / `devops` / `database` / `soft` / ... |
  | `aliases` | `python3; py` |
  | `pattern` | a case-insensitive regex with word boundaries |
  | `esco_uri` | optional link to ESCO |
  | `notes` | disambiguation notes |

- Hard cases handled explicitly with hand-written patterns and tests: `C`, `R`, `Go`, `Java` vs `JavaScript`, `C++`, `C#`, `.NET`, `Spark` vs generic "spark", `SQL` vs `NoSQL`, French and English variants ("apprentissage automatique" = machine learning).

### 4.5 Geography

- INSEE reference files (free) for commune → department → region, loaded as a dbt seed.

---

## 5. Storage layout (medallion lakehouse)

Everything lives under `data/` on the host (gitignored) plus one DuckDB file.

```
data/
├── bronze/                       # append-only, exactly what the source returned; kept 12 months
│   ├── france_travail/offers/    # dlt-managed, partitioned by load date
│   ├── job_watcher/exports/      # copies of each nightly export file
│   └── companies/lookups/        # cached Recherche d'entreprises responses
├── llm/                          # cached LLM extractions (keyed by content hash)
└── warehouse.duckdb              # silver + gold, built by dbt
exports/
└── gold/v1/                      # Parquet snapshots of public marts → synced to R2
```

| Layer | Owner | Rules |
|---|---|---|
| **Bronze** | Ingestion (dlt) | Never modified. **Deleted after 12 months** (privacy policy commitment: raw offer text can contain personal data). Every row carries `_loaded_at` and `_load_id`. Allows full rebuilds of the last 12 months. |
| **Silver** (dbt `staging` + `intermediate`) | dbt | Typed, cleaned, PII-scrubbed, deduplicated, enriched. |
| **Gold** (dbt `marts`) | dbt | Business tables with documented grain. **The public contract.** Versioned (`v1`). |

**Backups:** bronze is the only irreplaceable layer. It is compressed and synced to a **private** R2 bucket weekly (fits comfortably in the free tier at this volume); backups follow the same 12-month retention.

**Retention (see [privacy policy](legal/politique-confidentialite.md)):** a scheduled `retention` job deletes bronze partitions and backups older than 12 months and silver rows for offers first seen more than 12 months ago. Gold aggregates contain no personal data and are kept indefinitely, so historical trends survive the deletion. A data-subject removal request is handled by deleting the matching raw rows and rebuilding.

**Expected volume:** on the order of a thousand new tech CDI offers per day (to be measured in Phase 1; Adzuna's daily call budget may cap what is collected). That is well under 1 GB per year in Parquet. DuckDB handles this trivially.

---

## 6. Ingestion design

### 6.1 France Travail loader

```
for each (department, date_window) partition:
    page through results with range=start-end
    if the partition hits the result cap → split the date window in two and retry
    yield raw offers → dlt resource (write disposition: append to bronze, merge on offer id to silver)
```

- **Two daily modes:**
  1. **Incremental:** offers created or updated since the last successful watermark (stored by dlt state).
  2. **Active-set sweep:** a full pass over currently active offers in scope, so the platform can detect when an offer **disappears**. That gives `first_seen_at`, `last_seen_at` and an estimated "time online", a proxy for how hard a role is to fill.
- **Resilience:** token caching, rate limiter, retries with exponential backoff and jitter, request timeouts, a circuit breaker that stops the run cleanly if the API is down (no partial "success").
- **Idempotency:** rerunning a day produces the same silver and gold. Bronze may contain duplicates by design; silver deduplicates on `(source, offer_id)` keeping the latest `date_actualisation`.
- **Testing:** the HTTP client is unit-tested against **recorded fixtures** (no network in CI). Fixtures are anonymised.

### 6.2 Company lookup loader

- Runs after silver companies are built. Takes **distinct unresolved normalised names**, queries Recherche d'entreprises, stores raw responses in bronze.
- Match acceptance: a name-similarity threshold plus location consistency. Ambiguous matches are left unresolved rather than guessed, and listed in a review table.

---

## 7. Transformation design (dbt)

### 7.1 Project layout

```
dbt/
├── dbt_project.yml
├── profiles.yml              # DuckDB path from an env var
├── packages.yml
├── seeds/
│   ├── skills.csv            # curated tech dictionary
│   ├── rome_scope.csv        # ROME codes in scope
│   ├── geo_communes.csv      # INSEE commune → dept → region
│   └── company_aliases.csv   # manual name fixes ("CAPGEMINI" → "Capgemini")
├── models/
│   ├── staging/              # 1:1 with sources, renamed and typed
│   │   ├── france_travail/
│   │   │   ├── stg_ft__offers.sql
│   │   │   └── stg_ft__offer_competences.sql
│   │   ├── companies/stg_companies__lookups.sql
│   │   └── llm/stg_llm__skill_extractions.sql
│   ├── intermediate/
│   │   ├── int_offers__unioned.sql
│   │   ├── int_offers__pii_scrubbed.sql
│   │   ├── int_offers__deduplicated.sql
│   │   ├── int_offers__parsed_attributes.sql   # pay, duration, remote, english, seniority
│   │   ├── int_offer_skills__dictionary.sql
│   │   ├── int_offer_skills__structured.sql    # from France Travail 'competences'
│   │   ├── int_offer_skills__combined.sql      # dictionary + structured + LLM
│   │   └── int_companies__resolved.sql
│   └── marts/
│       ├── core/
│       │   ├── fct_offers.sql
│       │   ├── fct_offer_skills.sql
│       │   ├── dim_skill.sql
│       │   ├── dim_company.sql
│       │   ├── dim_geo.sql
│       │   └── dim_date.sql
│       └── analytics/
│           ├── agg_skill_trends_weekly.sql
│           ├── agg_company_hiring_weekly.sql
│           ├── agg_geo_offers_weekly.sql
│           ├── agg_pay_by_role_region.sql
│           └── agg_offer_lifetime.sql
├── snapshots/                # optional: offer history if needed beyond first/last seen
├── tests/                    # singular tests (business invariants)
└── macros/                   # normalisation helpers
```

### 7.2 Key transformations

**Deduplication (`int_offers__deduplicated`).** The same job is often posted on several boards (France Travail itself republishes partner offers).

1. Exact: same `(source, offer_id)` → keep latest version.
2. Cross-source fuzzy: build a blocking key `(normalised_company, department, creation_week)`, then within each block compare normalised titles with DuckDB's `jaro_winkler_similarity`. Pairs above a threshold join the same **`offer_cluster_id`**.
3. A cluster's canonical record prefers France Travail (it has a description), then the earliest seen.

Every threshold is a dbt variable, and a singular test checks the duplicate rate stays within expected bounds.

**Normalisation macros.** Lower-casing, accent stripping, removal of legal suffixes (`SAS`, `SA`, `SARL`, `Groupe`), title cleaning (`(H/F)`, `F/H`, `CDI -`), mapping of seniority words (`junior`, `confirmé`, `senior`, `lead`).

**Parsed attributes (`int_offers__parsed_attributes`).** Regex and rule-based extraction, each with its own tests:
- Contract category: `permanent` in v1 (the column exists so other contract types can be added later without a schema change).
- Pay: yearly gross min/max in euros when parseable, normalised from monthly/hourly.
- Experience required (years) and seniority (`junior`, `confirmé`, `senior`, `lead`).
- Remote policy: `onsite`, `hybrid`, `full_remote`, `unknown`.
- English required: boolean, from the languages field plus keywords.

**PII scrubbing (`int_offers__pii_scrubbed`).** Emails, phone numbers and URLs with personal-looking paths are replaced with placeholders **before** anything reaches gold. A test asserts no email or phone pattern survives into marts.

### 7.3 Skill extraction (three signals, one table)

```mermaid
flowchart LR
    D[Offer description + title] --> A[1 · Structured<br/>France Travail 'competences']
    D --> B[2 · Dictionary<br/>regex patterns from skills.csv<br/>in SQL]
    D --> C{Few skills found<br/>or in daily sample?}
    C -- yes --> L[3 · LLM via Ollama<br/>JSON-schema output]
    L --> M[Map to canonical skill_id<br/>via aliases]
    M -- unknown term --> Q[skill_candidates<br/>review queue]
    A & B & M --> S[int_offer_skills__combined<br/>offer × skill × source × confidence]
```

1. **Structured:** France Travail's `competences` list, mapped to the dictionary where possible.
2. **Dictionary (main signal):** DuckDB regex matching of every pattern in `skills.csv` against title + description, inside dbt. Deterministic, fast, fully testable.
3. **LLM fallback (Ollama):** only for offers where steps 1–2 found fewer than *N* skills, plus a small random daily sample used for **evaluation and dictionary discovery**.

Output grain of `fct_offer_skills`: one row per **(offer_cluster_id, skill_id)** with `sources` (which methods found it), `confidence`, and `is_required` (when the text says "required" vs "nice to have", if detectable).

### 7.4 LLM component details

- **Runs as a Dagster asset outside dbt** (Python), between silver and gold. dbt reads its results through the `stg_llm__skill_extractions` source.
- **Model:** start with the **smallest usable instruct model** (a ~1–1.5B model, 4-bit quantised, a few GB of RAM), because the host's specs are not known yet. `OLLAMA_MODEL` is a config value: the evaluation set (§7.5) decides in Phase 3 whether a larger model is worth it if the host allows. Model name, version and prompt version are stored with every result.
- **Structured output:** the request uses Ollama's JSON-schema `format` option. The response is validated with Pydantic; invalid output is retried once, then recorded as a failure, never silently accepted.
- **Caching:** key = hash(description + model + prompt_version). An offer is never sent twice for the same model and prompt.
- **Budget:** a configurable maximum number of offers per run and a time budget, so a slow model can never block the daily pipeline. Unprocessed offers roll over to the next run. Gold builds regardless; LLM skills arrive late rather than block.
- **Prompt** lives in `src/techpulse/llm/prompts/skills_v1.txt`, versioned in git.

### 7.5 Extraction quality (evaluation)

- A **hand-labelled set** of ~200 offers (`evaluation/labels/skills_gold.jsonl`), stratified by role family.
- A script computes **precision, recall and F1 per method** (structured, dictionary, LLM, combined) and per skill category. Results go in `evaluation/REPORT.md` and are tracked over time.
- This gives concrete interview and LinkedIn material: *"The dictionary alone reaches X% recall; adding a local 7B model lifts it to Y% at Z seconds per offer."*

### 7.6 Gold layer — the public contract (`v1`)

| Model | Grain | Main columns |
|---|---|---|
| `fct_offers` | one row per deduplicated offer cluster | ids, title_normalised, role_family, contract_category, seniority, company_id, geo_id, created_date, first_seen_at, last_seen_at, is_active, remote_policy, english_required, pay_min/max, sources, is_public |
| `fct_offer_skills` | offer × skill | offer_cluster_id, skill_id, sources, confidence, is_required |
| `dim_skill` | skill | skill_id, canonical_name, category, esco_uri |
| `dim_company` | company | company_id, display_name, siren, naf_code, sector, size_band, category |
| `dim_geo` | commune | geo_id, commune, department, region, lat, lon |
| `dim_date` | day | calendar attributes, ISO week |
| `agg_skill_trends_weekly` | skill × ISO week × contract_category × role_family | offer_count, share_of_offers, wow_change, rolling_4w_share, rank, rank_change |
| `agg_company_hiring_weekly` | company × week × contract_category | offer_count, new_offers |
| `agg_geo_offers_weekly` | region/department × week × role_family | offer_count, share |
| `agg_pay_by_role_region` | role_family × region × contract_category | median, p25, p75, sample_size (suppressed below a minimum n) |
| `agg_offer_lifetime` | role_family × month | median days online |

**Contract rules:**
- Every gold column is documented in YAML with a description and tests.
- dbt **model contracts** (`contract: enforced`) on gold models, so a type or column change fails the build instead of silently breaking consumers.
- Breaking changes create `v2` alongside `v1` (dbt model versions), never an in-place change.
- **Small-sample suppression:** any aggregate with fewer than *k* offers (e.g. 5) is hidden or bucketed, both for statistical honesty and to avoid exposing individual employers' postings.
- `is_public` flags which offers may appear individually in public outputs. In v1 every offer comes from France Travail and is public; the flag exists for future sources.

---

## 8. Data quality

| Check | Where | On failure |
|---|---|---|
| `unique`, `not_null`, `relationships`, `accepted_values` on keys and enums | dbt generic tests | build fails |
| Model contracts on gold | dbt | build fails |
| Source freshness: France Travail loaded in the last 26 h | `dbt source freshness` | alert |
| Volume anomaly: today's new offers vs. 7-day median outside ±50% | Dagster asset check | alert (warn), publish continues |
| No PII patterns in gold | singular dbt test | build fails |
| Skill coverage: share of offers with ≥1 skill above threshold | Dagster asset check | alert |
| Duplicate rate within expected bounds | singular dbt test | warn |
| LLM output validates against schema | Pydantic | retry once, then recorded failure |

**Publishing gate:** gold Parquet is exported to R2 **only if** all blocking dbt tests pass. A bad day leaves yesterday's dashboard up instead of publishing wrong numbers.

---

## 9. Orchestration (Dagster)

### 9.1 Asset graph

```mermaid
flowchart LR
    ft_raw[ft_offers_raw] --> dbt_silver[dbt: staging + intermediate]
    dbt_silver --> co_lookup[company_lookups_raw] --> dbt_silver
    dbt_silver --> llm[llm_skill_extractions]
    llm --> dbt_gold[dbt: marts]
    dbt_silver --> dbt_gold
    dbt_gold --> export[gold_parquet_export] --> r2[r2_sync] --> deploy[trigger_dashboard_deploy]
    dbt_gold --> digest[weekly_digest]
```

### 9.2 Schedules and sensors

| Job | Trigger | What it does |
|---|---|---|
| `daily_refresh` | schedule, 06:00 Europe/Paris | France Travail incremental + active sweep → dbt build → LLM (time-boxed) → gold export → R2 → dashboard deploy |
| `llm_backlog` | schedule, nightly 01:00 | work through the LLM backlog within the time budget |
| `weekly_digest` | schedule, Monday 08:00 | compute week-over-week highlights, send to Telegram, write a Markdown + PNG chart pack for LinkedIn |
| `bronze_backup` | schedule, Sunday | compress and sync bronze to the private R2 bucket |

### 9.3 Running without Dagster

Every step is also a plain CLI command (`techpulse ingest ft`, `techpulse build`, `techpulse publish`, …) and a `make` target. Dagster is the scheduler and UI, not a hard dependency. This makes debugging easy and keeps a fallback (OS scheduler) if the host can't run the Dagster daemon.

### 9.4 Run metadata

Each run writes a row to `meta.pipeline_runs` (run id, start/end, rows per asset, test results, LLM processed/backlog, git SHA). The dashboard shows "last updated" and data freshness from this table.

---

## 10. Alerting

Telegram messages (bot token and chat id from environment variables):

- **Failure:** which asset failed, error summary, link to the Dagster run (local URL).
- **Data quality warning:** freshness breach, volume anomaly, low skill coverage.
- **Weekly digest:** top rising and falling skills, top hiring companies, total new offers, link to the dashboard.
- **Noise control:** one message per failing asset per run; repeated identical alerts are collapsed for 24 h.

---

## 11. Serving — the dashboard

- **Evidence.dev** project in `dashboard/`. Its DuckDB source reads the **gold Parquet files from the public R2 bucket**, so the dashboard build never touches the host.
- **Hosted on Cloudflare Pages**, custom domain `pulse.<domain>`. The domain's DNS is already on Cloudflare, so the subdomain is attached from the Pages dashboard.
- **Languages:** French and English. Evidence has no built-in translation system, so pages live in two trees (`pages/fr/…`, `pages/en/…`) that share the same SQL queries and components; only text and labels differ. Labels come from one `i18n` table per language so the two versions can't drift. French is the default at the root, with a language switch on every page.
- **Pages (v1):**
  1. **Overview:** new CDI offers this week, trend line, top 10 skills, top hiring companies, last update time.
  2. **Skills:** rising/falling skills, filter by role family and contract type, a skill detail page with its trend and co-occurring skills.
  3. **Companies:** who is hiring, by sector and size (startup / PME / ETI / large company).
  4. **Geography:** map by region/department, Paris vs. the rest of France.
  5. **Pay:** yearly salary ranges by role, seniority and region where sample size allows.
  6. **Methodology:** sources, coverage limits, dedup and skill extraction methods, evaluation scores, suppression rules, licence and attribution.
- **Open data:** the gold Parquet files are downloadable from R2, with a short data dictionary. Good for credibility and for LinkedIn ("the data is public, check my numbers").
- **Local view:** the same Evidence project can run locally against the full DuckDB file. This is the prototype of the future Job Watcher "Market" page.

---

## 12. CI/CD (GitHub Actions)

| Workflow | Trigger | Steps |
|---|---|---|
| `ci.yml` | pull request, push to `main` | `uv sync` → ruff + mypy → pytest (with recorded HTTP fixtures, no network) → sqlfluff lint on dbt → `dbt deps` + `dbt build` against a **fixture DuckDB** built from anonymised sample data → `dbt docs generate` → Evidence build (smoke test) |
| `dbt-slim-ci.yml` (phase 2) | pull request touching `dbt/` | `dbt build --select state:modified+ --defer` against the production manifest published as an artifact, so only changed models and their children are tested |
| `deploy-dashboard.yml` | `repository_dispatch` from the host after a successful publish, plus a daily schedule as a fallback, plus manual | download gold Parquet from R2 → `evidence build` → deploy to Cloudflare Pages |
| `docs.yml` | push to `main` | publish dbt docs (lineage graph) to GitHub Pages |
| `release.yml` | tag `v*` | changelog, GitHub release |

Plus: **pre-commit** hooks (ruff, sqlfluff, end-of-file, secret scanning), **Dependabot** for Python and Actions, branch protection on `main` requiring CI.

**Deploying code to the host:** the host pulls tagged releases (`git pull` + `uv sync` in a small update script, or Dagster reloads the code location). No inbound access to the host is needed, so no ports are opened.

---

## 13. Repository layout

```
techpulse-fr/
├── README.md                      # pitch, architecture diagram, screenshots, quickstart, results
├── docs/
│   ├── TECHNICAL_DESIGN.md        # this file
│   ├── adr/                       # one file per decision (§16)
│   ├── DATA_CONTRACT.md           # gold v1 schema, generated from dbt YAML
│   └── RUNBOOK.md                 # how to operate, recover, backfill
├── src/techpulse/
│   ├── cli.py                     # `techpulse ...` commands
│   ├── config.py                  # pydantic-settings, reads .env
│   ├── ingest/
│   │   ├── france_travail/        # auth, client, partitioning, dlt source
│   │   └── companies/             # Recherche d'entreprises client
│   ├── llm/                       # Ollama client, prompts, schema, cache, budget
│   ├── publish/                   # Parquet export, R2 sync, deploy trigger
│   ├── alerts/                    # Telegram notifier
│   └── orchestration/             # Dagster definitions (assets, jobs, schedules, sensors, checks)
├── dbt/                           # §7.1
├── dashboard/                     # Evidence project
├── evaluation/                    # labelled set, scripts, REPORT.md
├── tests/                         # pytest: unit + fixture-based integration
├── fixtures/                      # anonymised sample API responses and exports
├── scripts/                       # host setup, backup, update
├── .github/workflows/
├── .env.example                   # every variable, no secrets
├── pyproject.toml / uv.lock
├── Makefile
└── LICENSE                        # MIT for code; data under the sources' own terms
```

### 13.1 Configuration and secrets

| Variable | Used by |
|---|---|
| `FT_CLIENT_ID`, `FT_CLIENT_SECRET`, `FT_CONTRACT_TYPES` | France Travail ingestion |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `ADZUNA_MAX_CALLS_PER_DAY` | Adzuna ingestion |
| `OLLAMA_HOST`, `OLLAMA_MODEL`, `LLM_MAX_OFFERS_PER_RUN`, `LLM_TIME_BUDGET_MIN` | LLM asset |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_PUBLIC_BUCKET`, `R2_BACKUP_BUCKET` | publish, backup |
| `GITHUB_DISPATCH_TOKEN` (fine-grained, this repo only) | trigger dashboard deploy |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | alerts |
| `WAREHOUSE_PATH` | dbt profile, CLI |

Local: `.env` (gitignored). CI: GitHub encrypted secrets, scoped per workflow. The host's R2 key is limited to the two buckets.

---

## 14. Future integrations (not in v1)

> Kept here so v1 decisions don't block them.

### 14.1 MCP server (planned)

- A read-only **MCP server** exposing the gold layer as tools, for example: `skill_trends(skill, weeks)`, `top_skills(role_family, contract)`, `companies_hiring(region, contract)`, `search_offers(skill, region, contract)` (public offers only), `compare_skills(a, b)`.
- Reads the same gold Parquet / DuckDB, so no new pipeline work is needed. It would also let Job Watcher's existing MCP and this one work together ("which of my saved offers ask for the fastest-rising skills?").

### 14.2 Job Watcher "Market" page (final objective)

- Job Watcher gets a **Market** section that reads the gold `v1` contract (Parquet from R2, or the local DuckDB file if both run on the same host).
- It shows market trends next to the owner's own saved offers, e.g. "this offer asks for 3 of this month's top 10 rising skills". Job Watcher's internship offers can be matched against TechPulse FR's skill trends even though TechPulse FR itself tracks CDI offers.
- The two-way link: Job Watcher's applications (24 tracked so far) can later be compared with market demand.

### 14.3 AWS / Terraform version (later)

- Same code, different storage and compute: S3 + Iceberg, Athena or DuckDB on ECS Fargate scheduled tasks, all provisioned with Terraform. Avoid managed Airflow and NAT gateways (cost).

---

## 15. Delivery plan

| Phase | Scope | Definition of done |
|---|---|---|
| **0 · Setup** | Repo, uv, pre-commit, CI skeleton, `.env.example`, France Travail app registration, Ollama installed, free-tier limits verified | CI green on an empty project; API token obtained |
| **1 · Ingestion** | Adzuna client (call budget, retries) first; France Travail client (auth, partitioning) once access is granted; dlt to bronze, recorded fixtures, CLI command | A daily run loads in-scope offers from every available source into bronze; tests pass offline. **Status 2026-12-14:** Adzuna part done (`techpulse ingest adzuna`, 1,000 recorded offers in bronze); France Travail client waits for access |
| **2 · Silver** | dbt project, staging, normalisation macros, PII scrub, dedup, parsed attributes, seeds | `dbt build` green with tests; dedup and PII tests in place |
| **3 · Skills** | skills dictionary, structured + dictionary extraction in SQL, Ollama asset, labelled set, evaluation report | `fct_offer_skills` populated; evaluation report with P/R/F1 per method |
| **4 · Gold + enrichment** | marts, model contracts, company resolution, geo | Gold `v1` documented and contract-enforced |
| **5 · Orchestration + alerts** | Dagster assets/jobs/schedules/sensors/checks, Telegram alerts, run metadata, backups | Unattended daily runs for 7 days; one simulated failure produces one clean alert |
| **6 · Dashboard + CD** | Evidence pages, R2 publish, deploy workflow, custom domain | `pulse.<domain>` live and refreshed automatically |
| **7 · Polish + launch** | README with diagram and screenshots, methodology page, dbt docs site, demo GIF, first weekly digest | LinkedIn launch post published |
| Later | Slim CI, MCP server, Job Watcher Market page, AWS/Terraform | — |

---

## 16. Decision log (ADRs)

Each becomes a short file in `docs/adr/` (context → decision → consequences).

| # | Decision | Main reason |
|---|---|---|
| 001 | France Travail API as primary source, not scraping | Legal, stable, includes descriptions and structured skills |
| 010 | Adzuna as interim source while France Travail access is pending | Offres d'emploi v2 became restricted in 2026; keep building with an official API |
| 002 | DuckDB + Parquet instead of a server database | Zero ops, free, fast enough by orders of magnitude, portable to S3 later |
| 003 | dbt for all business logic, Python only for I/O and the LLM | Testable, documented, reviewable SQL; lineage |
| 004 | Dagster over Airflow / plain cron | Asset-centric model fits a lakehouse; asset checks; light enough for one machine |
| 005 | Dictionary first, local LLM as fallback | Deterministic and free for most cases; LLM only where it adds recall |
| 006 | Pipeline on the owner's host, serving on free cloud | Ollama + persistence need a real machine; site must survive host downtime |
| 007 | Gold layer as a versioned, enforced contract | Future consumers (Job Watcher, MCP) must not break |
| 008 | Aggregates only for third-party-board data in public outputs | Respect source terms and privacy |
| 009 | Free-tier limits (to fill in during Phase 0) | Record actual numbers checked |

---

## 17. Risks and open questions

### Risks

| Risk | Mitigation |
|---|---|
| France Travail API limits or field changes | Partitioned queries, fixtures, contract tests on staging, alerts on volume drops |
| France Travail access request refused or slow | Adzuna keeps the pipeline running; the methodology page states which sources each figure uses |
| Adzuna free quota too small or changed | Hard daily call budget, incremental window; record real quotas in ADR 009 |
| France Travail doesn't cover every CDI offer (some companies post only on LinkedIn or their own sites) | Methodology page is explicit; trends are measured on a consistent source, so week-over-week changes stay meaningful |
| Host offline (power, reboot, travel) | Dashboard stays up with stale data and a visible "last updated"; catch-up run is idempotent |
| Local LLM too slow on the host's hardware | Time budget + backlog; dictionary carries the core signal; smaller model |
| Free-tier limits change | Limits recorded in ADR 009; storage needs are tiny, so moving providers is easy |
| Company resolution errors | Conservative threshold, manual alias seed, review table |
| Misleading statistics from small samples | Minimum-n suppression, confidence notes, methodology page |

### Decisions taken (2026-12-14)

| Question | Answer |
|---|---|
| Project name | **TechPulse FR** |
| Scope | Tech jobs only, **CDI** offers; no internships |
| Pipeline host | Same always-on machine as Job Watcher |
| Ollama model | Smallest usable model by default (specs unknown) |
| Dashboard language | French + English |
| DNS | Cloudflare |
| Repo visibility | Public from day one |
| Commit attribution | No AI co-author lines in commits |

### Still open

1. **Host specs** (OS, RAM, GPU): check them in Phase 0. They decide whether Dagster runs as a Windows service or a Linux systemd unit, and whether a larger model is possible.
2. **Subdomain name:** `pulse.<domain>` is a placeholder.
3. **Job Watcher's stack and storage:** not needed for v1 (Job Watcher is no longer a source); needed only for the Market page integration later.
