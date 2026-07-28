"""Bronze layer — raw ingestion (PostgreSQL -> Bronze).

Reads each source table as-is and lands it in the Bronze/Raw zone, partitioned
by ingestion date (year=YYYY/month=MM/day=DD). Bronze is immutable per
ingest date: re-running the same date overwrites that partition only, so the
job is idempotent (no duplicates on rerun).
"""
from __future__ import annotations

from common import io
from common.lineage import RunLineage
from common.logging_utils import get_logger

log = get_logger("bronze")

SOURCE_TABLES = ["employees", "teams", "team_members", "achievements"]


def run(lineage: RunLineage) -> dict[str, int]:
    ingest_dt = io.CONFIG.ingest_date
    written: dict[str, int] = {}
    for table in SOURCE_TABLES:
        target = io.bronze_path(table, ingest_dt)
        with lineage.step(
            step=f"bronze_ingest:{table}",
            source=f"postgres.{table}",
            target=target,
            column_mappings=["raw passthrough (no transformation)"],
        ) as step:
            df = io.read_table(table)
            step.records_read = len(df)
            step.records_processed = len(df)
            step.records_written = io.write_parquet(df, target)
            written[table] = step.records_written
    log.info("Bronze ingestion complete for %s: %s", ingest_dt, written)
    return written
