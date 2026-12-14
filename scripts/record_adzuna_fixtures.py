"""Record raw Adzuna search pages to disk, to build and test the pipeline offline.

Every page costs one API call. Files go to `data/fixtures/adzuna/<date>/` (gitignored:
raw listings are never committed or published).

    uv run python scripts/record_adzuna_fixtures.py --pages 20
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from techpulse.config import get_settings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, default=20, help="pages to fetch (1 call each)")
    parser.add_argument("--per-page", type=int, default=50)
    args = parser.parse_args()

    settings = get_settings()
    if not settings.has_adzuna_credentials or settings.adzuna_app_key is None:
        print("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set in .env", file=sys.stderr)
        return 1

    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    out_dir = Path("data/fixtures/adzuna") / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    query = {
        "category": "it-jobs",
        "permanent": 1,
        "results_per_page": args.per_page,
        "sort_by": "date",
    }
    total_offers = 0
    with httpx.Client(timeout=30.0) as http:
        for page in range(1, args.pages + 1):
            response = http.get(
                f"{settings.adzuna_base_url.rstrip('/')}/search/{page}",
                params={
                    "app_id": settings.adzuna_app_id,
                    "app_key": settings.adzuna_app_key.get_secret_value(),
                    **query,
                },
            )
            if response.status_code != httpx.codes.OK:
                # Don't print the URL: it contains the key.
                print(f"page {page}: HTTP {response.status_code}, stopping", file=sys.stderr)
                break
            payload = response.json()
            results = payload.get("results", [])
            (out_dir / f"page_{page:03d}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            total_offers += len(results)
            print(f"page {page}: {len(results)} offers (total listed: {payload.get('count')})")
            if not results:
                break

    manifest = {
        "recorded_at": stamp,
        "source": "adzuna",
        "query": query,
        "pages": page,
        "offers": total_offers,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"saved {total_offers} offers to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
