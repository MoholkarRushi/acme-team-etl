"""Shared pytest fixtures.

Builds Silver-equivalent DataFrames from the deterministic seed dataset so the
Gold transforms can be unit-tested without a database, and exposes the raw
(dirty) frames for the Silver cleaning/validation tests.
"""
from __future__ import annotations

import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seed import data  # noqa: E402


def _employees() -> pd.DataFrame:
    return pd.DataFrame(
        data.EMPLOYEES,
        columns=["employee_id", "full_name", "location", "employment_type", "title", "is_org_leader"],
    )


def _teams() -> pd.DataFrame:
    return pd.DataFrame(
        data.TEAMS,
        columns=["team_id", "team_name", "leader_employee_id", "reports_to_employee_id"],
    )


def _team_members_raw() -> pd.DataFrame:
    return pd.DataFrame(data.TEAM_MEMBERS, columns=["team_id", "employee_id"])


def _achievements_raw() -> pd.DataFrame:
    return pd.DataFrame(
        data.ACHIEVEMENTS,
        columns=["achievement_id", "team_id", "month", "title", "description", "impact_score"],
    )


@pytest.fixture
def employees_df() -> pd.DataFrame:
    return _employees()


@pytest.fixture
def teams_df() -> pd.DataFrame:
    return _teams()


@pytest.fixture
def team_members_raw_df() -> pd.DataFrame:
    return _team_members_raw()


@pytest.fixture
def team_members_df() -> pd.DataFrame:
    """Silver-equivalent: duplicate (1, 11) removed."""
    return _team_members_raw().drop_duplicates(subset=["team_id", "employee_id"]).reset_index(drop=True)


@pytest.fixture
def achievements_raw_df() -> pd.DataFrame:
    return _achievements_raw()


@pytest.fixture
def achievements_df() -> pd.DataFrame:
    """Silver-equivalent: invalid impact_score row (id 999) removed."""
    df = _achievements_raw()
    return df[df["impact_score"].between(1, 10)].reset_index(drop=True)


@pytest.fixture
def expected() -> dict:
    return data.EXPECTED_ANSWERS
