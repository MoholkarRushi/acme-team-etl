"""Unit tests for schema validation & data-quality rules."""
from __future__ import annotations

from common.schemas import Achievement, Employee, MODELS, validate_records


def test_valid_and_invalid_split(achievements_raw_df):
    valid, quarantine = validate_records(achievements_raw_df, Achievement)
    # 11 good rows, 1 bad (impact_score=99).
    assert len(valid) == 11
    assert len(quarantine) == 1
    assert quarantine.iloc[0]["achievement_id"] == 999
    assert "_error" in quarantine.columns


def test_impact_score_domain_constraint():
    good = [{"achievement_id": 1, "team_id": 1, "month": "2026-07-01",
             "title": "t", "description": "d", "impact_score": 10}]
    bad = [{"achievement_id": 2, "team_id": 1, "month": "2026-07-01",
            "title": "t", "description": "d", "impact_score": 0}]
    import pandas as pd
    v, q = validate_records(pd.DataFrame(good + bad), Achievement)
    assert len(v) == 1 and len(q) == 1


def test_employment_type_enum_rejected():
    import pandas as pd
    rows = [
        {"employee_id": 1, "full_name": "A", "location": "NY",
         "employment_type": "direct", "title": "Eng", "is_org_leader": False},
        {"employee_id": 2, "full_name": "B", "location": "NY",
         "employment_type": "temp", "title": "Eng", "is_org_leader": False},  # invalid enum
    ]
    v, q = validate_records(pd.DataFrame(rows), Employee)
    assert len(v) == 1 and len(q) == 1


def test_required_field_non_null():
    import pandas as pd
    rows = [{"employee_id": 1, "full_name": "", "location": "NY",
             "employment_type": "direct", "title": "Eng", "is_org_leader": False}]
    v, q = validate_records(pd.DataFrame(rows), Employee)
    assert len(v) == 0 and len(q) == 1  # empty full_name violates min_length


def test_all_datasets_have_models():
    assert set(MODELS) == {"employees", "teams", "team_members", "achievements"}
