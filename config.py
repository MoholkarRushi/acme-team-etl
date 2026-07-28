"""
Centralized, environment-driven configuration.

All configuration is externalized via environment variables (never hardcoded),
matching the workshop's Data Engineer Guide. The same code runs locally and in
the cloud; behaviour is switched with IS_LOCAL.

Env vars (from the Data Engineer Guide):
    IS_LOCAL       "true" (local) | "false" (cloud)
    POSTGRES_HOST  PostgreSQL hostname   (local: localhost)
    POSTGRES_PORT  PostgreSQL port       (local: 5432)
    POSTGRES_NAME  PostgreSQL database name
    POSTGRES_USER  PostgreSQL username
    POSTGRES_PASS  PostgreSQL password

Extra knobs (sensible local defaults, override in cloud):
    DATA_LAKE_ROOT  Local filesystem root for the lake (default ./data-lake)
    S3_BUCKET       Bucket name for the lake in cloud mode
    S3_ENDPOINT_URL Custom S3 endpoint (e.g. LocalStack http://localhost:4566)
    DATABASE_URL    Full SQLAlchemy URL override (used for tests / sqlite smoke)
    INGEST_DATE     Override ingestion date as YYYY-MM-DD (default: today, UTC)
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, timezone


def _as_bool(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Config:
    is_local: bool = field(default_factory=lambda: _as_bool(os.getenv("IS_LOCAL"), True))

    # --- PostgreSQL source ---
    pg_host: str = field(default_factory=lambda: os.getenv("POSTGRES_HOST", "localhost"))
    pg_port: str = field(default_factory=lambda: os.getenv("POSTGRES_PORT", "5432"))
    pg_name: str = field(default_factory=lambda: os.getenv("POSTGRES_NAME", "acme"))
    pg_user: str = field(default_factory=lambda: os.getenv("POSTGRES_USER", "postgres"))
    pg_pass: str = field(default_factory=lambda: os.getenv("POSTGRES_PASS", "postgres"))

    # --- Data lake storage ---
    lake_root: str = field(default_factory=lambda: os.getenv("DATA_LAKE_ROOT", "./data-lake"))
    s3_bucket: str = field(default_factory=lambda: os.getenv("S3_BUCKET", ""))
    s3_endpoint_url: str = field(default_factory=lambda: os.getenv("S3_ENDPOINT_URL", ""))

    # --- Overrides ---
    database_url_override: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))
    ingest_date_override: str = field(default_factory=lambda: os.getenv("INGEST_DATE", ""))

    # ---------- Derived helpers ----------
    @property
    def database_url(self) -> str:
        """SQLAlchemy connection URL. Cloud Aurora requires SSL; local does not."""
        if self.database_url_override:
            return self.database_url_override
        sslmode = "" if self.is_local else "?sslmode=require"
        return (
            f"postgresql+psycopg2://{self.pg_user}:{self.pg_pass}"
            f"@{self.pg_host}:{self.pg_port}/{self.pg_name}{sslmode}"
        )

    @property
    def lake_base(self) -> str:
        """Base URI for the data lake. Local => filesystem path; cloud => s3://bucket."""
        if self.is_local:
            return os.path.abspath(self.lake_root)
        if not self.s3_bucket:
            raise ValueError("S3_BUCKET must be set when IS_LOCAL is false")
        return f"s3://{self.s3_bucket}"

    @property
    def storage_options(self) -> dict:
        """Extra kwargs passed to pandas/pyarrow for S3 (endpoint for LocalStack)."""
        if self.is_local or not self.s3_endpoint_url:
            return {}
        return {"client_kwargs": {"endpoint_url": self.s3_endpoint_url}}

    @property
    def ingest_date(self) -> date:
        if self.ingest_date_override:
            return datetime.strptime(self.ingest_date_override, "%Y-%m-%d").date()
        return datetime.now(timezone.utc).date()


# Singleton used across the codebase.
CONFIG = Config()
