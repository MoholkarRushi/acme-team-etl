"""Schema contracts & data-quality rules (Pydantic v2).

Each Silver dataset has an explicit contract:
  * required, non-null columns
  * enforced data types
  * domain constraints (employment_type enum, positive scores, 0-100 ratios,
    valid month grain, etc.)

`validate_records` splits a DataFrame into (valid, quarantined) so a few bad
rows never fail the whole pipeline — invalid rows are routed to a dead-letter
folder with the reason attached, exactly as the guide requires.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator


class EmploymentType(str, Enum):
    DIRECT = "direct"
    NON_DIRECT = "non-direct"


class Employee(BaseModel):
    model_config = ConfigDict(extra="ignore")
    employee_id: int
    full_name: str = Field(min_length=1)
    location: str = Field(min_length=1)
    employment_type: EmploymentType
    title: str = Field(min_length=1)
    is_org_leader: bool = False

    @field_validator("full_name", "location", "title", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class Team(BaseModel):
    model_config = ConfigDict(extra="ignore")
    team_id: int
    team_name: str = Field(min_length=1)
    leader_employee_id: int
    reports_to_employee_id: Optional[int] = None


class TeamMember(BaseModel):
    model_config = ConfigDict(extra="ignore")
    team_id: int
    employee_id: int


class Achievement(BaseModel):
    model_config = ConfigDict(extra="ignore")
    achievement_id: int
    team_id: int
    month: date                       # normalized to first day of the month
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    impact_score: int = Field(ge=1, le=10)  # domain constraint: 1..10

    @field_validator("month", mode="before")
    @classmethod
    def _to_month_start(cls, v):
        ts = pd.to_datetime(v)
        return date(ts.year, ts.month, 1)


# Registry so jobs can look a model up by dataset name.
MODELS: dict[str, type[BaseModel]] = {
    "employees": Employee,
    "teams": Team,
    "team_members": TeamMember,
    "achievements": Achievement,
}


def validate_records(df: pd.DataFrame, model: type[BaseModel]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate each row against a Pydantic model.

    Returns (valid_df, quarantine_df). ``quarantine_df`` carries the original
    columns plus a ``_error`` column describing why the row was rejected.
    """
    valid_rows: list[dict] = []
    bad_rows: list[dict] = []
    for raw in df.to_dict(orient="records"):
        try:
            obj = model(**raw)
            valid_rows.append(obj.model_dump())
        except Exception as exc:  # noqa: BLE001 - we want any validation error
            bad = dict(raw)
            bad["_error"] = str(exc).replace("\n", " ")
            bad_rows.append(bad)

    valid_df = pd.DataFrame(valid_rows) if valid_rows else pd.DataFrame(columns=list(model.model_fields))
    quarantine_df = pd.DataFrame(bad_rows)
    # Normalize enum values to their string form for storage.
    for col in valid_df.columns:
        if valid_df[col].map(lambda x: isinstance(x, Enum)).any():
            valid_df[col] = valid_df[col].map(lambda x: x.value if isinstance(x, Enum) else x)
    return valid_df, quarantine_df
