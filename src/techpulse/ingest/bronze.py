"""Load raw offers into the bronze layer with dlt.

Bronze is append-only files, one folder per source, table and load day:
`data/bronze/<source>/<table>/<YYYY-MM-DD>/<load_id>.<file_id>.jsonl`.
The day folders make the 12-month retention a matter of deleting old folders.
Offers keep their nested shape (no child tables): bronze is what the source returned.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# dlt sends anonymous usage telemetry by default; this project sends nothing anywhere.
os.environ.setdefault("RUNTIME__DLTHUB_TELEMETRY", "false")
# Plain JSON lines, readable by DuckDB and by eye; volumes are small.
os.environ.setdefault("NORMALIZE__DATA_WRITER__DISABLE_COMPRESSION", "true")

# The imports below must stay after the settings above.
import dlt
from dlt.pipeline.exceptions import PipelineStepFailed

from techpulse.ingest.adzuna import AdzunaError, Page

LAYOUT = "{table_name}/{YYYY}-{MM}-{DD}/{load_id}.{file_id}.{ext}"


@dataclass(frozen=True)
class LoadSummary:
    source: str
    table: str
    rows: int
    load_id: str
    folder: Path


def adzuna_offers(pages: Iterable[Page]) -> Any:
    """dlt resource: one row per offer, with when it was fetched and from which page."""

    @dlt.resource(name="offers", write_disposition="append", max_table_nesting=0)
    def offers() -> Iterator[dict[str, Any]]:
        for page in pages:
            for offer in page.offers:
                yield {
                    **offer,
                    "_source": "adzuna",
                    "_fetched_at": page.fetched_at,
                    "_page": page.number,
                    "_loaded_at": datetime.now(UTC),
                }

    return offers


def load_to_bronze(
    resource: Any,
    *,
    source: str,
    bronze_path: Path,
    pipelines_dir: Path | None = None,
) -> LoadSummary:
    """Run one dlt load of `resource` into `bronze_path/<source>/`."""
    bronze_path.mkdir(parents=True, exist_ok=True)
    options: dict[str, Any] = {}
    if pipelines_dir is not None:
        options["pipelines_dir"] = str(pipelines_dir)
    pipeline = dlt.pipeline(
        pipeline_name=f"techpulse_bronze_{source}",
        destination=dlt.destinations.filesystem(
            bucket_url=bronze_path.resolve().as_uri(), layout=LAYOUT
        ),
        dataset_name=source,
        **options,
    )
    try:
        info = pipeline.run(resource, loader_file_format="jsonl")
    except PipelineStepFailed as exc:
        # dlt wraps errors raised while extracting; surface our own (they're safe to print).
        source_error = _find_cause(exc, AdzunaError)
        if source_error is not None:
            raise source_error from None
        raise
    table = resource.name
    trace = pipeline.last_trace
    normalize = trace.last_normalize_info if trace else None
    rows = normalize.row_counts.get(table, 0) if normalize else 0
    load_id = info.loads_ids[0] if info.loads_ids else ""
    return LoadSummary(
        source=source,
        table=table,
        rows=rows,
        load_id=load_id,
        folder=bronze_path / source / table,
    )


def _find_cause(exc: BaseException, kind: type[AdzunaError]) -> AdzunaError | None:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, kind):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None
