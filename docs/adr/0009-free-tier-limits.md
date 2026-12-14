# ADR 009 — Free-tier limits we rely on

- **Status:** accepted
- **Date:** 2026-12-14
- **Review:** whenever a provider announces a pricing change, and at least once a year.

## Context

TechPulse FR must run at €0. Every external service is used on its free tier, so the project depends on those limits staying where they are. This ADR records the numbers checked on the date above and how much headroom the design leaves.

## Limits checked (2026-12-14)

| Service | Free allowance | Our expected use | Headroom |
|---|---|---|---|
| **Cloudflare R2** (Standard storage) | 10 GB-month storage, 1M Class A ops (writes/lists), 10M Class B ops (reads) per month, no egress fees | < 1 GB/year of Parquet; a few hundred writes/day; reads from dashboard builds | Very large |
| **Cloudflare Pages** | 500 builds per month, 1 concurrent build, 20-minute build timeout | 1 automatic deploy/day + manual ones ≈ 40/month | ~12× |
| **GitHub Actions** | Standard GitHub-hosted runners are free for public repositories (confirmed in GitHub's January 2026 pricing update) | CI on every PR + daily deploy workflow | Unlimited while the repo is public |
| **France Travail API** | Free with a registered app; rate limits and pagination caps apply | ~1 daily run | **To verify in Phase 1** (see below) |
| **Adzuna API** (ADR 010) | **No free tier for ongoing use** (checked 2026-12-14): a new account gets **25 test calls** in total ("Pending Activation"). Paid "API Access" plan: 5,000 calls/month, 500/day | ~4 calls/day would be enough (≈170 new tech CDI offers/day) | **None at €0**: test calls used once to record sample data |
| **Recherche d'entreprises API** | Free public API | Only new company names | To verify in Phase 4 |
| **Telegram Bot API** | Free | A few messages/day | Very large |

Sources: [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/), [Cloudflare Pages limits](https://developers.cloudflare.com/pages/platform/limits/), [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions), [GitHub changelog 2026-01-01](https://github.blog/changelog/2026-01-01-reduced-pricing-for-github-hosted-runners-usage/).

### Not yet verified

- **France Travail pagination cap and rate limits.** Community sources disagree on the maximum result window per query. Phase 1 measures it against the live API and records the real numbers here; the ingestion partitions queries (department × date window) so it works whatever the exact cap is.
- **France Travail token endpoint and scope.** Confirmed from France Travail's Client Credentials docs on 2026-12-14: `POST https://authentification-partenaire.francetravail.io/connexion/oauth2/access_token?realm=/partenaire` (the old `entreprise.francetravail.fr` endpoint had an incident and is being replaced), scope `api_offresdemploiv2 o2dsoffre`. The token is only granted once the app is authorised for the API (ADR 010).

## Decision

- Use only **Standard** R2 storage (the free tier doesn't cover Infrequent Access).
- Keep the repository **public** so Actions minutes stay free.
- Deploy the dashboard at most a few times per day; never on every commit to `main`.
- Avoid GitHub "larger runners", which are always billed.

## Consequences

- If a free tier disappears, storage is plain Parquet and the dashboard is a static site, so moving to another provider is a configuration change.
- Making the repo private would put CI on a minutes budget.
