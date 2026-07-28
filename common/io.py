"""Storage & database I/O abstraction.

One place that knows *how* to read PostgreSQL and *how* to read/write the data
lake, so jobs never care whether the lake is a local folder or S3. Medallion
paths and partitioning conventions are centralized here.

Layout (identical for local FS and s3://bucket):
    <base>/bronze/<dataset>/year=YYYY/month=MM/day=DD/data.parquet
    <base>/silver/<dataset>/data.parquet
    <base>/silver/_quarantine/<dataset>/year=YYYY/month=MM/day=DD/data.parquet
    <base>/gold/<dataset>/data.parquet
    <base>/_lineage/<run_id>.json
"""
from __future__ import annotations

import json
import os
from datetime import date

import pandas as pd
from sqlalchemy import create_engine, text

from config import CONFIG
from .logging_utils import get_logger

log = get_logger("io")

_engine = None


# ----------------------------- PostgreSQL -----------------------------
def get_engine():
    """Lazily create a shared SQLAlchemy engine with a pre-ping for resilience."""
    global _engine
    if _engine is None:
        log.info("Creating DB engine (is_local=%s)", CONFIG.is_local)
        _engine = create_engine(CONFIG.database_url, pool_pre_ping=True, future=True)
    return _engine


def read_sql(query: str) -> pd.DataFrame:
    """Read a SQL query into a DataFrame."""
    with get_engine().connect() as conn:
        return pd.read_sql(text(query), conn)


def read_table(table: str) -> pd.DataFrame:
    return read_sql(f"SELECT * FROM {table}")


# ----------------------------- Path helpers -----------------------------
def _join(*parts: str) -> str:
    base = CONFIG.lake_base
    if base.startswith("s3://"):
        return base.rstrip("/") + "/" + "/".join(p.strip("/") for p in parts)
    return os.path.join(base, *parts)


def _partition_suffix(d: date) -> str:
    return f"year={d.year:04d}/month={d.month:02d}/day={d.day:02d}"


def bronze_path(dataset: str, d: date) -> str:
    return _join("bronze", dataset, _partition_suffix(d), "data.parquet")


def silver_path(dataset: str) -> str:
    return _join("silver", dataset, "data.parquet")


def quarantine_path(dataset: str, d: date) -> str:
    return _join("silver", "_quarantine", dataset, _partition_suffix(d), "data.parquet")


def gold_path(dataset: str) -> str:
    return _join("gold", dataset, "data.parquet")


def lineage_path(run_id: str) -> str:
    return _join("_lineage", f"{run_id}.json")


# ----------------------------- Parquet I/O -----------------------------
def _ensure_local_dir(path: str) -> None:
    if not path.startswith("s3://"):
        os.makedirs(os.path.dirname(path), exist_ok=True)


def write_parquet(df: pd.DataFrame, path: str) -> int:
    """Write a DataFrame to parquet (local FS or S3). Overwrites for idempotency.

    Returns the number of rows written.
    """
    _ensure_local_dir(path)
    df.to_parquet(path, index=False, engine="pyarrow", storage_options=CONFIG.storage_options or None)
    log.info("WROTE %d rows -> %s", len(df), path)
    return len(df)


def read_parquet(path: str) -> pd.DataFrame:
    return pd.read_parquet(path, engine="pyarrow", storage_options=CONFIG.storage_options or None)


def write_json(obj: dict, path: str) -> None:
    _ensure_local_dir(path)
    payload = json.dumps(obj, indent=2, default=str)
    if path.startswith("s3://"):
        import s3fs  # imported lazily; only needed in cloud mode

        fs = s3fs.S3FileSystem(**(CONFIG.storage_options.get("client_kwargs", {}) and
                                  {"client_kwargs": CONFIG.storage_options["client_kwargs"]} or {}))
        with fs.open(path, "w") as fh:
            fh.write(payload)
    else:
        with open(path, "w") as fh:
            fh.write(payload)
    log.info("WROTE lineage manifest -> %s", path)
