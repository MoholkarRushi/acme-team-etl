"""Unit tests for Gold business-metric calculations (the 7 questions).

These assert against the hand-computed ground truth in seed/data.py.
"""
from __future__ import annotations

from jobs.gold_aggregate import (
    build_business_answers,
    build_monthly_achievements,
    build_roster,
    build_team_metrics,
    team_location_of,
)


def test_roster_grain_and_leader_flag(employees_df, teams_df, team_members_df):
    roster = build_roster(employees_df, teams_df, team_members_df)
    # One row per (team, member); leaders flagged exactly once per team.
    assert roster.duplicated(subset=["team_id", "employee_id"]).sum() == 0
    leaders_per_team = roster[roster["is_leader"]].groupby("team_id").size()
    assert (leaders_per_team == 1).all()


def test_team_locations(employees_df, teams_df, team_members_df):
    metrics = build_team_metrics(employees_df, teams_df, team_members_df)
    loc = dict(zip(metrics["team_id"], metrics["team_location"]))
    assert loc == {1: "New York", 2: "London", 3: "Bangalore",
                   4: "Singapore", 5: "London", 6: "New York"}


def test_q4_leader_not_colocated(employees_df, teams_df, team_members_df, expected):
    m = build_team_metrics(employees_df, teams_df, team_members_df)
    assert int(m["leader_not_colocated"].sum()) == expected["leader_not_colocated"]
    remote = set(m.loc[m["leader_not_colocated"], "team_id"])
    assert remote == {2, 5}  # Fraud, Mobile


def test_q5_leader_is_non_direct(employees_df, teams_df, team_members_df, expected):
    m = build_team_metrics(employees_df, teams_df, team_members_df)
    assert int(m["leader_is_non_direct"].sum()) == expected["leader_is_non_direct"]
    assert set(m.loc[m["leader_is_non_direct"], "team_id"]) == {3, 6}


def test_q6_non_direct_ratio_above_20pct(employees_df, teams_df, team_members_df, expected):
    m = build_team_metrics(employees_df, teams_df, team_members_df)
    assert int(m["non_direct_ratio_above_20pct"].sum()) == expected["non_direct_ratio_above_20pct"]
    # Team 6 is exactly 20% and must be EXCLUDED (strictly greater than).
    row6 = m[m["team_id"] == 6].iloc[0]
    assert abs(row6["non_direct_ratio"] - 0.20) < 1e-9
    assert not bool(row6["non_direct_ratio_above_20pct"])
    assert set(m.loc[m["non_direct_ratio_above_20pct"], "team_id"]) == {1, 3, 5}


def test_q7_reporting_to_org_leader(employees_df, teams_df, team_members_df, expected):
    m = build_team_metrics(employees_df, teams_df, team_members_df)
    assert int(m["reports_to_org_leader"].sum()) == expected["reporting_to_org_leader"]
    assert set(m.loc[m["reports_to_org_leader"], "team_id"]) == {1, 2, 3, 5}


def test_business_answers_table(employees_df, teams_df, team_members_df, expected):
    m = build_team_metrics(employees_df, teams_df, team_members_df)
    answers = build_business_answers(m).iloc[0].to_dict()
    for key, value in expected.items():
        assert answers[key] == value, f"{key}: got {answers[key]} expected {value}"


def test_monthly_achievements_grain(achievements_df, teams_df):
    ma = build_monthly_achievements(achievements_df, teams_df)
    assert ma.duplicated(subset=["team_id", "month"]).sum() == 0
    # Team 1 has three distinct months.
    assert (ma[ma["team_id"] == 1].shape[0]) == 3
