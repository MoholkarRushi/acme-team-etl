"""Seed the source database with the synthetic ACME dataset.

Runs the portable DDL, then inserts the deterministic rows from ``data.py``.
Idempotent: the DDL drops and recreates the tables, so re-running yields the
same state. Works against PostgreSQL (workshop target) or any SQLAlchemy URL
(the smoke test points DATABASE_URL at SQLite).

Usage:
    python -m seed.seed_postgres
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import text

# Allow running as `python seed/seed_postgres.py` too.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.io import get_engine  # noqa: E402
from common.logging_utils import get_logger  # noqa: E402
from seed import data  # noqa: E402

log = get_logger("seed")

_DDL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ddl.sql")


def _run_ddl(conn) -> None:
    with open(_DDL_PATH) as fh:
        script = fh.read()
    for statement in [s.strip() for s in script.split(";") if s.strip()]:
        conn.execute(text(statement))
    log.info("DDL applied (tables dropped + recreated)")


def _insert(conn, table: str, columns: list[str], rows: list[tuple]) -> None:
    placeholders = ", ".join(f":{c}" for c in columns)
    collist = ", ".join(columns)
    stmt = text(f"INSERT INTO {table} ({collist}) VALUES ({placeholders})")
    conn.execute(stmt, [dict(zip(columns, r)) for r in rows])
    log.info("Inserted %d rows into %s", len(rows), table)


def seed() -> None:
    engine = get_engine()
    with engine.begin() as conn:  # single transaction
        _run_ddl(conn)
        _insert(conn, "employees",
                ["employee_id", "full_name", "location", "employment_type", "title", "is_org_leader"],
                data.EMPLOYEES)
        _insert(conn, "teams",
                ["team_id", "team_name", "leader_employee_id", "reports_to_employee_id"],
                data.TEAMS)
        _insert(conn, "team_members", ["team_id", "employee_id"], data.TEAM_MEMBERS)
        _insert(conn, "achievements",
                ["achievement_id", "team_id", "month", "title", "description", "impact_score"],
                data.ACHIEVEMENTS)
    log.info("Seeding complete.")


if __name__ == "__main__":
    seed()
