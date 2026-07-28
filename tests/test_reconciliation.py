"""Integration + reconciliation tests: run the whole pipeline end to end.

Uses a throwaway SQLite database (via DATABASE_URL) and a temp lake directory so
the test is hermetic and needs no running PostgreSQL. Exercises the real
``job.py`` entrypoint in a subprocess, then reconciles counts across layers and
verifies idempotency on rerun.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from seed.data import EXPECTED_ANSWERS

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _run_pipeline(env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "job.py", "--seed"],
        cwd=PROJECT_ROOT, env=env, capture_output=True, text=True,
    )


@pytest.fixture
def pipeline_env(tmp_path) -> dict:
    env = os.environ.copy()
    env.update({
        "IS_LOCAL": "true",
        "DATABASE_URL": f"sqlite:///{tmp_path/'acme.db'}",
        "DATA_LAKE_ROOT": str(tmp_path / "lake"),
        "INGEST_DATE": "2026-07-27",
    })
    return env


def _gold(env: dict, name: str) -> pd.DataFrame:
    return pd.read_parquet(Path(env["DATA_LAKE_ROOT"]) / "gold" / name / "data.parquet")


def test_end_to_end_business_answers(pipeline_env):
    proc = _run_pipeline(pipeline_env)
    assert proc.returncode == 0, f"pipeline failed:\n{proc.stdout}\n{proc.stderr}"

    answers = _gold(pipeline_env, "business_answers").iloc[0].to_dict()
    for key, value in EXPECTED_ANSWERS.items():
        assert answers[key] == value, f"{key}: got {answers[key]} expected {value}"


def test_reconciliation_counts_across_layers(pipeline_env):
    assert _run_pipeline(pipeline_env).returncode == 0
    lake = Path(pipeline_env["DATA_LAKE_ROOT"])

    silver_members = pd.read_parquet(lake / "silver" / "team_members" / "data.parquet")
    roster = _gold(pipeline_env, "team_roster")
    # No records dropped between Silver membership and Gold roster.
    assert len(roster) == len(silver_members) == 26  # 27 raw - 1 duplicate

    # A bad achievement row was quarantined, not silently lost.
    quarantine = list((lake / "silver" / "_quarantine" / "achievements").rglob("*.parquet"))
    assert quarantine, "expected a quarantined achievement row"
    assert len(pd.read_parquet(quarantine[0])) == 1


def test_idempotent_rerun(pipeline_env):
    assert _run_pipeline(pipeline_env).returncode == 0
    first = _gold(pipeline_env, "team_roster")
    first_answers = _gold(pipeline_env, "business_answers").iloc[0].to_dict()

    assert _run_pipeline(pipeline_env).returncode == 0  # run again
    second = _gold(pipeline_env, "team_roster")
    second_answers = _gold(pipeline_env, "business_answers").iloc[0].to_dict()

    assert len(first) == len(second)          # no duplicate rows on rerun
    assert first_answers == second_answers    # stable outputs
