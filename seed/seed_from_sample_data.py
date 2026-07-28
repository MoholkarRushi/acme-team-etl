"""Seed the source database from the data-engineering-sample-teams-scenario dataset.

This loader reads from CSV and JSON files in the scenario folder and maps them
to the ACME schema. It handles various date formats and email-to-employee lookups.

Usage:
    python -m seed.seed_from_sample_data
"""
from __future__ import annotations

import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

# Allow running as `python seed/seed_from_sample_data.py` too.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.io import get_engine  # noqa: E402
from common.logging_utils import get_logger  # noqa: E402

log = get_logger("seed")

_DDL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ddl.sql")
_SCENARIO_ROOT = Path(__file__).parent.parent / "data-engineering-sample-teams-scenario"


def _run_ddl(conn) -> None:
    with open(_DDL_PATH) as fh:
        script = fh.read()
    for statement in [s.strip() for s in script.split(";") if s.strip()]:
        conn.execute(text(statement))
    log.info("DDL applied (tables dropped + recreated)")


def _insert(conn, table: str, columns: list[str], rows: list[tuple]) -> None:
    if not rows:
        log.info("No rows to insert into %s", table)
        return
    placeholders = ", ".join(f":{c}" for c in columns)
    collist = ", ".join(columns)
    stmt = text(f"INSERT INTO {table} ({collist}) VALUES ({placeholders})")
    conn.execute(stmt, [dict(zip(columns, r)) for r in rows])
    log.info("Inserted %d rows into %s", len(rows), table)


def _parse_date(date_str: str) -> str | None:
    """Parse various date formats and return YYYY-MM-DD format."""
    if not date_str or not date_str.strip():
        return None
    
    date_str = date_str.strip()
    formats = [
        "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d-%b-%Y",
        "%d/%m/%Y", "%Y-%m-%d", "%-m/%-d/%Y", "%B %d, %Y"
    ]
    
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    
    log.warning("Could not parse date: %s", date_str)
    return None


def _load_employees() -> tuple[list[tuple], dict[str, str]]:
    """Load employees from CSV.
    
    Returns: (employee_rows, email_to_emp_id mapping)
    """
    emp_file = _SCENARIO_ROOT / "employee_directory" / "employees.csv"
    employees = []
    email_to_id = {}
    
    MAX_EMPLOYEES = 500  # Limit to first 500 for reasonable performance
    
    with open(emp_file) as f:
        reader = csv.DictReader(f)
        employee_id = 0
        for idx, row in enumerate(reader, start=1):
            if idx > MAX_EMPLOYEES:
                break
            employee_id = idx  # Simple numeric ID
            emp_id = row.get("emp_id", f"EMP-{idx:05d}")
            full_name = row.get("full_name", "Unknown")
            location = row.get("location_code", "Unknown")
            employment_type = row.get("employment_type", "direct")
            
            # Normalize employment type
            if "non" in employment_type.lower():
                employment_type = "non-direct"
            else:
                employment_type = "direct"
            
            title = row.get("department", "Unknown")
            email = row.get("email", "").lower().strip()
            
            # Determine if org leader (heuristic: VP in title or org leader designation)
            is_org_leader = False
            if email:
                email_to_id[email] = employee_id
            
            employees.append((
                employee_id,
                full_name,
                location,
                employment_type,
                title,
                is_org_leader
            ))
    
    log.info("Loaded %d employees", len(employees))
    return employees, email_to_id


def _load_teams(email_to_id: dict[str, str]) -> tuple[list[tuple], dict[str, str]]:
    """Load teams from JSON.
    
    Returns: (team_rows, team_name_to_id mapping)
    """
    teams_file = _SCENARIO_ROOT / "project_tracking" / "teams.json"
    teams = []
    team_name_to_id = {}
    
    MAX_TEAMS = 100  # Limit to first 100 teams
    
    with open(teams_file) as f:
        data = json.load(f)
    
    for idx, row in enumerate(data[:MAX_TEAMS], start=1):
        team_id_str = row.get("team_id", f"TM-{idx:03d}")
        # Convert team_id to numeric
        team_id = idx
        team_name = row.get("team_name", "Unknown")
        
        leader_email = row.get("team_leader_email", "").lower().strip()
        leader_emp_id = email_to_id.get(leader_email, 1)  # Default to 1 if not found
        
        reporting_manager_email = row.get("reporting_manager_email", "").lower().strip()
        reports_to_emp_id = email_to_id.get(reporting_manager_email, 1)  # Default to 1
        
        team_name_to_id[team_name] = team_id
        
        teams.append((
            team_id,
            team_name,
            leader_emp_id,
            reports_to_emp_id
        ))
    
    log.info("Loaded %d teams", len(teams))
    return teams, team_name_to_id


def _load_team_members(email_to_id: dict[str, str], team_name_to_id: dict[str, str]) -> list[tuple]:
    """Load team members from CSV."""
    team_members_file = _SCENARIO_ROOT / "project_tracking" / "team_membership.csv"
    team_members = []
    seen = set()  # Track duplicates
    
    MAX_MEMBERS = 2000  # Limit to first 2000 team member records
    count = 0
    
    with open(team_members_file) as f:
        reader = csv.DictReader(f)
        for row in reader:
            if count >= MAX_MEMBERS:
                break
            
            team_code = row.get("team_code", "").strip()
            employee_email = row.get("employee_email", "").lower().strip()
            
            # Map to team_id (extract numeric part)
            if team_code.startswith("TM-"):
                try:
                    team_id = int(team_code[3:])
                    if team_id > 100:  # Only keep teams we loaded
                        continue
                except ValueError:
                    continue
            else:
                continue
            
            employee_id = email_to_id.get(employee_email)
            if not employee_id:
                continue
            
            # Skip duplicates
            key = (team_id, employee_id)
            if key not in seen:
                seen.add(key)
                team_members.append((team_id, employee_id))
                count += 1
    
    log.info("Loaded %d team members", len(team_members))
    return team_members


def _load_achievements(team_name_to_id: dict[str, str]) -> list[tuple]:
    """Load achievements from JSON."""
    achievements_file = _SCENARIO_ROOT / "performance_management" / "monthly_achievements.json"
    achievements = []
    
    MAX_ACHIEVEMENTS = 500  # Limit to first 500 achievements
    
    with open(achievements_file) as f:
        data = json.load(f)
    
    achievement_id = 0
    for idx, row in enumerate(data[:MAX_ACHIEVEMENTS], start=1):
        achievement_id = idx
        team_name = row.get("team_name", "Unknown")
        team_id = team_name_to_id.get(team_name, 1)  # Default to 1 if not found
        month_str = row.get("month", "2026-07")
        title = row.get("title", "Unknown")
        description = row.get("category", "")
        impact_score = row.get("impact_score", 5)
        
        # Parse month and convert to YYYY-MM-DD format
        month_date = _parse_month(month_str)
        
        # Ensure impact_score is in valid range (1-10)
        try:
            impact_score = float(impact_score)
            if not (1 <= impact_score <= 10):
                impact_score = min(10, max(1, impact_score))
        except (ValueError, TypeError):
            impact_score = 5
        
        achievements.append((
            achievement_id,
            team_id,
            month_date,
            title,
            description,
            impact_score
        ))
    
    log.info("Loaded %d achievements", len(achievements))
    return achievements


def _parse_month(month_str: str) -> str:
    """Parse month string and return YYYY-MM-DD format (1st of month)."""
    if not month_str or not month_str.strip():
        return "2026-07-01"
    
    month_str = month_str.strip()
    
    # Try YYYY-MM format first
    if len(month_str) == 7 and month_str[4] == '-':
        try:
            return f"{month_str}-01"
        except ValueError:
            pass
    
    # Try text month formats
    month_formats = [
        "%B %Y",  # January 2026
        "%b %Y",  # Jan 2026
        "%Y-%m",  # 2026-07
    ]
    
    for fmt in month_formats:
        try:
            parsed = datetime.strptime(month_str, fmt)
            return parsed.strftime("%Y-%m-01")
        except ValueError:
            continue
    
    log.warning("Could not parse month: %s, defaulting to 2026-07-01", month_str)
    return "2026-07-01"


def seed() -> None:
    """Load data from the sample scenario and seed the database."""
    engine = get_engine()
    
    # Load all data
    employees, email_to_id = _load_employees()
    teams, team_name_to_id = _load_teams(email_to_id)
    team_members = _load_team_members(email_to_id, team_name_to_id)
    achievements = _load_achievements(team_name_to_id)
    
    # Insert into database
    with engine.begin() as conn:  # single transaction
        _run_ddl(conn)
        _insert(conn, "employees",
                ["employee_id", "full_name", "location", "employment_type", "title", "is_org_leader"],
                employees)
        _insert(conn, "teams",
                ["team_id", "team_name", "leader_employee_id", "reports_to_employee_id"],
                teams)
        _insert(conn, "team_members", ["team_id", "employee_id"], team_members)
        _insert(conn, "achievements",
                ["achievement_id", "team_id", "month", "title", "description", "impact_score"],
                achievements)
    
    log.info("Seeding from sample data complete.")


if __name__ == "__main__":
    seed()
