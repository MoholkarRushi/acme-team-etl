"""Unit tests for Silver cleaning & deduplication logic."""
from __future__ import annotations

import pandas as pd

from jobs.silver_transform import _clean, _dedupe


def test_dedupe_team_members(team_members_raw_df):
    deduped = _dedupe("team_members", team_members_raw_df)
    # Raw has the duplicate (1, 11); deduped must not.
    assert len(deduped) == len(team_members_raw_df) - 1
    dupes = deduped.duplicated(subset=["team_id", "employee_id"]).sum()
    assert dupes == 0


def test_clean_strips_and_lowercases_employment_type():
    df = pd.DataFrame([{
        "employee_id": 1, "full_name": "  Alice  ", "location": " NY ",
        "employment_type": "DIRECT", "title": " Eng ", "is_org_leader": False,
    }])
    cleaned = _clean("employees", df)
    row = cleaned.iloc[0]
    assert row["full_name"] == "Alice"
    assert row["location"] == "NY"
    assert row["employment_type"] == "direct"


def test_clean_parses_achievement_month():
    df = pd.DataFrame([{
        "achievement_id": 1, "team_id": 1, "month": "2026-07-15",
        "title": "t", "description": "d", "impact_score": 5,
    }])
    cleaned = _clean("achievements", df)
    assert str(cleaned.iloc[0]["month"]) == "2026-07-15"
