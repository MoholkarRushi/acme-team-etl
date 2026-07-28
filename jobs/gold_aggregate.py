"""Gold layer — curated analytics (Silver -> Gold).

Builds the business-ready tables that answer the seven ACME questions:

  Q1  Who are the members of each team?          -> gold.team_roster
  Q2  Where are the teams located?               -> gold.team_locations
  Q3  Key achievements per team, per month?      -> gold.team_monthly_achievements
  Q4  Leaders not co-located with their team?    -> gold.team_metrics.leader_not_colocated
  Q5  Leaders who are non-direct staff?          -> gold.team_metrics.leader_is_non_direct
  Q6  Teams with non-direct ratio > 20%?         -> gold.team_metrics.non_direct_ratio_above_20pct
  Q7  Teams reporting to an organization leader?  -> gold.team_metrics.reports_to_org_leader

The transform functions are pure (DataFrame in -> DataFrame out) so they can be
unit-tested directly. ``run`` wires Silver reads to Gold writes.

Grain / cardinality contracts:
  * team_roster                -> one row per (team, member)
  * team_locations             -> one row per team
  * team_metrics               -> one row per team
  * team_monthly_achievements  -> one row per (team, month)
  * business_answers           -> one row (headline KPIs)
"""
from __future__ import annotations

import pandas as pd

from common import io
from common.lineage import RunLineage
from common.logging_utils import get_logger

log = get_logger("gold")

NON_DIRECT = "non-direct"
RATIO_THRESHOLD = 0.20


# ----------------------------- pure transforms -----------------------------
def team_location_of(roster: pd.DataFrame) -> pd.DataFrame:
    """Team location = most common member location (deterministic tie-break)."""
    counts = (
        roster.groupby(["team_id", "location"]).size().reset_index(name="n")
        .sort_values(["team_id", "n", "location"], ascending=[True, False, True])
    )
    top = counts.groupby("team_id", as_index=False).first()
    return top.rename(columns={"location": "team_location"})[["team_id", "team_location"]]


def build_roster(employees: pd.DataFrame, teams: pd.DataFrame, team_members: pd.DataFrame) -> pd.DataFrame:
    """One row per (team, member) with member attributes and an is_leader flag."""
    roster = (
        team_members
        .merge(teams[["team_id", "team_name", "leader_employee_id"]], on="team_id", how="left")
        .merge(employees[["employee_id", "full_name", "location", "employment_type", "title"]],
               on="employee_id", how="left")
    )
    roster["is_leader"] = roster["employee_id"] == roster["leader_employee_id"]
    return roster[[
        "team_id", "team_name", "employee_id", "full_name",
        "location", "employment_type", "title", "is_leader",
    ]].sort_values(["team_id", "employee_id"]).reset_index(drop=True)


def build_team_metrics(employees: pd.DataFrame, teams: pd.DataFrame, team_members: pd.DataFrame) -> pd.DataFrame:
    """One row per team with all leader/location/ratio/reporting flags (Q4–Q7)."""
    roster = build_roster(employees, teams, team_members)

    # Headcount + non-direct ratio per team.
    grp = roster.groupby("team_id")
    metrics = grp.agg(
        member_count=("employee_id", "nunique"),
        non_direct_count=("employment_type", lambda s: int((s == NON_DIRECT).sum())),
    ).reset_index()
    metrics["non_direct_ratio"] = metrics["non_direct_count"] / metrics["member_count"]
    metrics["non_direct_ratio_above_20pct"] = metrics["non_direct_ratio"] > RATIO_THRESHOLD

    # Team location.
    metrics = metrics.merge(team_location_of(roster), on="team_id", how="left")

    # Team + leader attributes.
    emp = employees.set_index("employee_id")
    metrics = metrics.merge(
        teams[["team_id", "team_name", "leader_employee_id", "reports_to_employee_id"]],
        on="team_id", how="left",
    )
    metrics["leader_location"] = metrics["leader_employee_id"].map(emp["location"])
    metrics["leader_employment_type"] = metrics["leader_employee_id"].map(emp["employment_type"])
    metrics["leader_is_non_direct"] = metrics["leader_employment_type"] == NON_DIRECT
    metrics["leader_not_colocated"] = metrics["leader_location"] != metrics["team_location"]

    # Reporting to an organization leader.
    org_leader_ids = set(employees.loc[employees["is_org_leader"] == True, "employee_id"])  # noqa: E712
    metrics["reports_to_org_leader"] = metrics["reports_to_employee_id"].isin(org_leader_ids)

    ordered = [
        "team_id", "team_name", "member_count", "non_direct_count",
        "non_direct_ratio", "non_direct_ratio_above_20pct",
        "leader_employee_id", "leader_location", "leader_employment_type",
        "leader_is_non_direct", "team_location", "leader_not_colocated",
        "reports_to_employee_id", "reports_to_org_leader",
    ]
    return metrics[ordered].sort_values("team_id").reset_index(drop=True)


def build_team_locations(metrics: pd.DataFrame) -> pd.DataFrame:
    return metrics[[
        "team_id", "team_name", "team_location", "leader_location", "leader_not_colocated",
    ]].copy()


def build_monthly_achievements(achievements: pd.DataFrame, teams: pd.DataFrame) -> pd.DataFrame:
    """One row per (team, month): count of achievements + average impact score."""
    a = achievements.merge(teams[["team_id", "team_name"]], on="team_id", how="left")
    out = (
        a.groupby(["team_id", "team_name", "month"])
        .agg(achievement_count=("achievement_id", "count"),
             avg_impact_score=("impact_score", "mean"),
             top_achievement=("title", "first"))
        .reset_index()
        .sort_values(["team_id", "month"]).reset_index(drop=True)
    )
    out["avg_impact_score"] = out["avg_impact_score"].round(2)
    return out


def build_business_answers(metrics: pd.DataFrame) -> pd.DataFrame:
    """Headline KPIs — the direct numeric answers to the count questions."""
    return pd.DataFrame([{
        "total_teams": int(metrics["team_id"].nunique()),
        "leader_not_colocated": int(metrics["leader_not_colocated"].sum()),
        "leader_is_non_direct": int(metrics["leader_is_non_direct"].sum()),
        "non_direct_ratio_above_20pct": int(metrics["non_direct_ratio_above_20pct"].sum()),
        "reporting_to_org_leader": int(metrics["reports_to_org_leader"].sum()),
    }])


# ----------------------------- job entrypoint -----------------------------
def run(lineage: RunLineage) -> dict[str, int]:
    employees = io.read_parquet(io.silver_path("employees"))
    teams = io.read_parquet(io.silver_path("teams"))
    team_members = io.read_parquet(io.silver_path("team_members"))
    achievements = io.read_parquet(io.silver_path("achievements"))

    written: dict[str, int] = {}

    def _emit(name: str, df: pd.DataFrame, source: str, mapping: str) -> None:
        with lineage.step(
            step=f"gold_aggregate:{name}",
            source=source,
            target=io.gold_path(name),
            column_mappings=[mapping],
        ) as step:
            step.records_read = len(df)
            step.records_processed = len(df)
            step.records_written = io.write_parquet(df, io.gold_path(name))
            written[name] = step.records_written

    roster = build_roster(employees, teams, team_members)
    metrics = build_team_metrics(employees, teams, team_members)

    _emit("team_roster", roster,
          "silver.employees + silver.teams + silver.team_members",
          "join members->employees; flag is_leader")
    _emit("team_metrics", metrics,
          "silver.employees + silver.teams + silver.team_members",
          "aggregate headcount/ratio; derive leader+location+reporting flags")
    _emit("team_locations", build_team_locations(metrics),
          "gold.team_metrics", "select team/leader locations + colocation flag")
    _emit("team_monthly_achievements", build_monthly_achievements(achievements, teams),
          "silver.achievements + silver.teams", "group by team,month; count + avg impact")
    _emit("business_answers", build_business_answers(metrics),
          "gold.team_metrics", "aggregate boolean flags into headline counts")

    log.info("Gold aggregation complete: %s", written)
    return written
