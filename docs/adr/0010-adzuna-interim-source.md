# ADR 010 — Sources while France Travail access is pending

- **Status:** accepted, revised the same day (see *Update*)
- **Date:** 2026-12-14

## Context

The design (ADR 001) uses France Travail's *Offres d'emploi v2* API as the primary source. When we registered the TechPulse FR application on francetravail.io, that API was no longer available in self-service. According to its data.gouv.fr listing, France Travail restricted it in 2026 after large-scale automated reuse by AI tools, and access is now granted on request through the francetravail.io contact form. Approval is not guaranteed and no turnaround time is published.

Without a source, Phase 1 (ingestion) cannot start on real data.

## Decision

1. **Request access** to *Offres d'emploi v2* through the francetravail.io contact form, describing TechPulse FR's use: daily incremental collection of tech CDI offers, aggregate statistics only, source attribution, no AI training, rate limits respected.
2. **Use the Adzuna API as the interim live source**, on its free developer tier. *(Superseded — see Update: no free tier.)*
3. Treat sources as **plug-ins at the ingestion layer**: each has its own loader and staging model, and they meet in `int_offers__unioned`. Adding France Travail later, or running both, changes no downstream model.

## Consequences

- Phase 1 can start now.
- Adzuna descriptions are truncated snippets, so skill extraction recall will be lower than with France Travail's full descriptions and structured skills. The evaluation report breaks metrics down by source.
- Adzuna's free tier is meant for evaluation and has call quotas. The loader enforces a hard daily call budget and only fetches the last day's offers.
- Figures from Adzuna carry "Jobs by Adzuna" attribution on the dashboard.
- If France Travail grants access, it becomes the primary source again; whether to keep Adzuna as a second source is decided then, based on overlap measured by the dedup step.
- If France Travail refuses, the methodology page says so, and ADR 001 is marked superseded by this one.

## Update (2026-12-14, same day)

Signing up showed that **Adzuna has no free tier for ongoing use anymore**: a new account gets 25 test calls in total, and real access needs a paid plan (5,000 calls/month). That breaks the €0 constraint, so Adzuna is **not** a live source.

What we did instead:

- **France Travail access request sent** through the francetravail.io contact form, with all the items the portal asks for (legal status, purpose, display rules, business model, volumes, retention and AI use, links to legal pages). Ticket **INC2813495**.
- **Adzuna test calls used once to record sample data**: 20 pages, 1,000 recent tech CDI offers (`category=it-jobs`, `permanent=1`), stored locally under `data/fixtures/adzuna/` and never committed or published. Findings: the CDI filter works; descriptions are cut at 500 characters; 54% of offers carry a salary, none predicted; every offer has a company; about 170 new tech CDI offers per day on Adzuna.
- **Jooble considered and rejected**: its API is an affiliate tool for websites that display Jooble results to their visitors, and a key requires a request form including a phone number. Statistics are not its intended use.
- **Careerjet not pursued** for the same reason (publisher API).

Consequences:

- Phases 1–3 are built and tested on the recorded sample (ingestion code with recorded HTTP fixtures, dbt models, skill extraction and its evaluation).
- No daily live ingestion until France Travail grants access. The Adzuna loader stays in the code (it costs nothing to keep) and can be switched on if a paid plan is ever accepted.
- If France Travail refuses, the fallback options are revisited then (other official open data, or a paid plan), and recorded in a new ADR.

## Sources

- [data.gouv.fr — API Offres d'emploi](https://www.data.gouv.fr/dataservices/api-offres-demploi)
- [Adzuna API terms of service](https://developer.adzuna.com/docs/terms_of_service)
