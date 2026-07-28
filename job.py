"""ACME Team Analytics — batch ETL entrypoint.

Runs the medallion pipeline end to end: Bronze -> Silver -> Gold, then persists
a lineage manifest. Designed to run unchanged locally and in the cloud (storage
and DB targets are selected from environment variables via ``config.py``).

Usage:
    python job.py                # full pipeline (bronze -> silver -> gold)
    python job.py --stage bronze # run a single stage
    python job.py --seed         # seed the source DB first, then run full pipeline

The workshop's local convention (`python ../data/<job>/job.py`) works as-is.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from common import io
from common.lineage import RunLineage
from common.logging_utils import get_logger
from jobs import bronze_ingest, gold_aggregate, silver_transform

log = get_logger("job")

STAGES = {
    "bronze": bronze_ingest.run,
    "silver": silver_transform.run,
    "gold": gold_aggregate.run,
}


def _make_run_id() -> str:
    now = datetime.now(timezone.utc)
    return f"run_{now.strftime('%Y%m%dT%H%M%SZ')}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ACME team-analytics ETL")
    parser.add_argument("--stage", choices=list(STAGES), help="Run only one stage")
    parser.add_argument("--seed", action="store_true", help="Seed source DB before running")
    args = parser.parse_args(argv)

    if args.seed:
        from seed.seed_postgres import seed
        log.info("Seeding source database from canonical dataset ...")
        seed()

    run_id = _make_run_id()
    lineage = RunLineage(run_id)
    log.info("=== Pipeline start (run_id=%s, is_local=%s, ingest_date=%s) ===",
             run_id, io.CONFIG.is_local, io.CONFIG.ingest_date)

    stages = [args.stage] if args.stage else list(STAGES)
    exit_code = 0
    try:
        for name in stages:
            log.info("--- Stage: %s ---", name)
            STAGES[name](lineage)
    except Exception as exc:  # noqa: BLE001 - top-level guard: record + fail loudly
        log.error("Pipeline FAILED: %s", exc, exc_info=True)
        exit_code = 1
    finally:
        manifest = lineage.to_dict()
        io.write_json(manifest, io.lineage_path(run_id))
        log.info("=== Pipeline end: status=%s duration=%.3fs ===",
                 manifest["status"], manifest["duration_seconds"])
        log.info("Lineage summary:\n%s", lineage.summary_table())

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
