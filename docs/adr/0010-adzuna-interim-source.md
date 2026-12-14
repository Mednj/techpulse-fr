# ADR 010 — Adzuna as an interim source while France Travail access is pending

- **Status:** accepted
- **Date:** 2026-12-14

## Context

The design (ADR 001) uses France Travail's *Offres d'emploi v2* API as the primary source. When we registered the TechPulse FR application on francetravail.io, that API was no longer available in self-service. According to its data.gouv.fr listing, France Travail restricted it in 2026 after large-scale automated reuse by AI tools, and access is now granted on request through the francetravail.io contact form. Approval is not guaranteed and no turnaround time is published.

Without a source, Phase 1 (ingestion) cannot start on real data.

## Decision

1. **Request access** to *Offres d'emploi v2* through the francetravail.io contact form, describing TechPulse FR's use: daily incremental collection of tech CDI offers, aggregate statistics only, source attribution, no AI training, rate limits respected.
2. **Use the Adzuna API as the interim live source**, on its free developer tier.
3. Treat sources as **plug-ins at the ingestion layer**: each has its own loader and staging model, and they meet in `int_offers__unioned`. Adding France Travail later, or running both, changes no downstream model.

## Consequences

- Phase 1 can start now.
- Adzuna descriptions are truncated snippets, so skill extraction recall will be lower than with France Travail's full descriptions and structured skills. The evaluation report breaks metrics down by source.
- Adzuna's free tier is meant for evaluation and has call quotas. The loader enforces a hard daily call budget and only fetches the last day's offers.
- Figures from Adzuna carry "Jobs by Adzuna" attribution on the dashboard.
- If France Travail grants access, it becomes the primary source again; whether to keep Adzuna as a second source is decided then, based on overlap measured by the dedup step.
- If France Travail refuses, the methodology page says so, and ADR 001 is marked superseded by this one.

## Sources

- [data.gouv.fr — API Offres d'emploi](https://www.data.gouv.fr/dataservices/api-offres-demploi)
- [Adzuna API terms of service](https://developer.adzuna.com/docs/terms_of_service)
