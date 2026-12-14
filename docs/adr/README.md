# Architecture Decision Records

One short file per decision: context → decision → consequences. The full list of planned decisions is in [TECHNICAL_DESIGN.md §16](../TECHNICAL_DESIGN.md#16-decision-log-adrs).

| # | Title | Status |
|---|---|---|
| 001 | France Travail API as primary source | to write (Phase 1); access pending, see 010 |
| 002 | DuckDB + Parquet instead of a database server | to write (Phase 2) |
| 003 | dbt for business logic, Python for I/O and the LLM | to write (Phase 2) |
| 004 | Dagster for orchestration | to write (Phase 5) |
| 005 | Dictionary first, local LLM as fallback | to write (Phase 3) |
| 006 | Pipeline on the owner's host, serving on free cloud | to write (Phase 6) |
| 007 | Gold layer as a versioned, enforced contract | to write (Phase 4) |
| 008 | Aggregates only for third-party data in public outputs | to write (Phase 4) |
| [009](0009-free-tier-limits.md) | Free-tier limits we rely on | accepted |
| [010](0010-adzuna-interim-source.md) | Sources while France Travail access is pending (Adzuna sample data, Jooble rejected) | accepted, revised |
