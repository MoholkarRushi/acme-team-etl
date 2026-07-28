"""Silver layer — cleaning, conforming & validation (Bronze -> Silver).

For each dataset:
  1. Read the Bronze partition for the ingest date.
  2. Clean & cast (trim strings, lowercase enums, parse month to a date).
  3. Deduplicate on the natural key.
  4. Validate every row against its Pydantic contract.
  5. Write valid rows to Silver (overwrite = idempotent) and route invalid rows
     to the quarantine / dead-letter zone with the failure reason attached.
"""
from __future__ import annotations

import pandas as pd

from common import io
from common.lineage import RunLineage
from common.logging_utils import get_logger
from common.schemas import MODELS, validate_records

log = get_logger("silver")

# Natural keys used for deduplication.
DEDUP_KEYS = {
    "employees": ["employee_id"],
    "teams": ["team_id"],
    "team_members": ["team_id", "employee_id"],
    "achievements": ["achievement_id"],
}


def _clean(dataset: str, df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    # Trim all string-valued columns (object/str dtypes).
    string_cols = [c for c in df.columns if df[c].map(lambda v: isinstance(v, str)).any()]
    for col in string_cols:
        df[col] = df[col].map(lambda v: v.strip() if isinstance(v, str) else v)
    if dataset == "employees" and "employment_type" in df:
        df["employment_type"] = df["employment_type"].str.lower()
    if dataset == "achievements" and "month" in df:
        df["month"] = pd.to_datetime(df["month"]).dt.date
    return df


def _dedupe(dataset: str, df: pd.DataFrame) -> pd.DataFrame:
    keys = DEDUP_KEYS[dataset]
    return df.drop_duplicates(subset=keys, keep="first").reset_index(drop=True)


def run(lineage: RunLineage) -> dict[str, dict]:
    ingest_dt = io.CONFIG.ingest_date
    results: dict[str, dict] = {}
    for dataset, model in MODELS.items():
        with lineage.step(
            step=f"silver_transform:{dataset}",
            source=io.bronze_path(dataset, ingest_dt),
            target=io.silver_path(dataset),
            column_mappings=[f"clean+cast; dedupe on {DEDUP_KEYS[dataset]}; validate via {model.__name__}"],
        ) as step:
            raw = io.read_parquet(io.bronze_path(dataset, ingest_dt))
            step.records_read = len(raw)

            cleaned = _clean(dataset, raw)
            deduped = _dedupe(dataset, cleaned)
            step.records_processed = len(deduped)

            valid_df, quarantine_df = validate_records(deduped, model)
            step.records_written = io.write_parquet(valid_df, io.silver_path(dataset))

            if not quarantine_df.empty:
                step.records_quarantined = io.write_parquet(
                    quarantine_df, io.quarantine_path(dataset, ingest_dt)
                )
                log.warning(
                    "Quarantined %d invalid %s row(s) -> dead-letter zone",
                    len(quarantine_df), dataset,
                )
            results[dataset] = {
                "read": step.records_read,
                "deduped": len(cleaned) - len(deduped),
                "written": step.records_written,
                "quarantined": step.records_quarantined,
            }
    log.info("Silver transform complete: %s", results)
    return results
