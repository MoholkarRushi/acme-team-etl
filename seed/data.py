"""Deterministic synthetic ACME dataset.

Hand-crafted so every business question has a known, verifiable answer (the
tests assert against EXPECTED_ANSWERS below). Two rows are intentionally
"dirty" to demonstrate quarantine and dedup without changing the org counts:
  * an achievement with impact_score=99 (out of the 1..10 domain)  -> quarantined
  * a duplicated team_members row (team 1, employee 11)            -> deduped
"""
from __future__ import annotations

# (employee_id, full_name, location, employment_type, title, is_org_leader)
EMPLOYEES = [
    (1,  "Alice Anderson", "New York",  "direct",     "VP Engineering",      True),
    (2,  "Bob Brown",      "London",    "direct",     "VP Data",             True),
    (10, "Carol Chen",     "New York",  "direct",     "Engineering Manager", False),
    (11, "Dan Davis",      "New York",  "direct",     "Engineer",            False),
    (12, "Eve Evans",      "New York",  "direct",     "Engineer",            False),
    (13, "Frank Foster",   "New York",  "non-direct", "Contractor Engineer", False),
    (20, "Grace Green",    "New York",  "direct",     "Engineering Manager", False),
    (21, "Heidi Hall",     "London",    "direct",     "Engineer",            False),
    (22, "Ivan Ivanov",    "London",    "direct",     "Engineer",            False),
    (23, "Judy Jones",     "London",    "direct",     "Engineer",            False),
    (30, "Ken King",       "Bangalore", "non-direct", "Contractor Lead",     False),
    (31, "Liam Lee",       "Bangalore", "direct",     "Analyst",             False),
    (32, "Mia Moore",      "Bangalore", "direct",     "Analyst",             False),
    (33, "Nina Nair",      "Bangalore", "non-direct", "Contractor Analyst",  False),
    (34, "Omar Ortiz",     "Bangalore", "direct",     "Analyst",             False),
    (40, "Priya Patel",    "Singapore", "direct",     "Platform Manager",    False),
    (41, "Quinn Quill",    "Singapore", "direct",     "Engineer",            False),
    (42, "Ravi Rao",       "Singapore", "direct",     "Engineer",            False),
    (50, "Sara Singh",     "Bangalore", "direct",     "Mobile Manager",      False),
    (51, "Tom Turner",     "London",    "direct",     "Engineer",            False),
    (52, "Uma Upton",      "London",    "non-direct", "Contractor Engineer", False),
    (53, "Vik Verma",      "London",    "non-direct", "Contractor Engineer", False),
    (54, "Will White",     "London",    "direct",     "Engineer",            False),
    (60, "Xena Xu",        "New York",  "non-direct", "Contractor Lead",     False),
    (61, "Yara Yang",      "New York",  "direct",     "Data Engineer",       False),
    (62, "Zane Zack",      "New York",  "direct",     "Data Engineer",       False),
    (63, "Amy Adams",      "New York",  "direct",     "Data Engineer",       False),
    (64, "Ben Baker",      "New York",  "direct",     "Data Engineer",       False),
]

# (team_id, team_name, leader_employee_id, reports_to_employee_id)
TEAMS = [
    (1, "Payments",         10, 1),    # reports to org leader (1)
    (2, "Fraud",            20, 2),    # remote leader (NY leader, London team); reports to org leader
    (3, "Analytics",        30, 1),    # non-direct leader; reports to org leader
    (4, "Platform",         40, 10),   # reports to a manager (not an org leader)
    (5, "Mobile",           50, 2),    # remote leader (Bangalore leader, London team); reports to org leader
    (6, "Data Engineering", 60, 40),   # non-direct leader; exactly 20% non-direct; not org-leader report
]

# (team_id, employee_id) -- leader is included as a member
TEAM_MEMBERS = [
    (1, 10), (1, 11), (1, 12), (1, 13),
    (1, 11),                                  # <-- intentional duplicate (deduped in Silver)
    (2, 20), (2, 21), (2, 22), (2, 23),
    (3, 30), (3, 31), (3, 32), (3, 33), (3, 34),
    (4, 40), (4, 41), (4, 42),
    (5, 50), (5, 51), (5, 52), (5, 53), (5, 54),
    (6, 60), (6, 61), (6, 62), (6, 63), (6, 64),
]

# (achievement_id, team_id, month, title, description, impact_score)
ACHIEVEMENTS = [
    (100, 1, "2026-05-01", "Launched instant payouts",   "Cut settlement time from T+1 to real time.", 9),
    (101, 1, "2026-06-01", "Reduced payment failures",    "Failure rate down 30% via retry logic.",     7),
    (102, 1, "2026-07-01", "PCI audit passed",            "Zero critical findings.",                    8),
    (103, 2, "2026-05-01", "New fraud model",             "Recall up 12 points.",                       8),
    (104, 2, "2026-07-01", "Chargeback automation",       "Manual review volume halved.",               6),
    (105, 3, "2026-06-01", "Self-serve dashboards",       "Adopted by 40 stakeholders.",                7),
    (106, 3, "2026-07-01", "Data quality framework",      "Automated 200 checks.",                      9),
    (107, 4, "2026-06-01", "CI/CD revamp",                "Deploy time from 40m to 6m.",                8),
    (108, 5, "2026-07-01", "Offline mode",                "App usable with no connectivity.",           7),
    (109, 6, "2026-05-01", "Lakehouse migration",         "Query cost down 45%.",                       9),
    (110, 6, "2026-07-01", "Streaming ingestion",         "Freshness from 24h to 5m.",                  8),
    # Intentionally invalid: impact_score out of the 1..10 domain -> quarantined in Silver.
    (999, 6, "2026-07-01", "Bad row",                     "Impact score out of range.",                 99),
]

# Ground-truth answers, used by both the notebook narrative and the tests.
EXPECTED_ANSWERS = {
    "total_teams": 6,
    "leader_not_colocated": 2,       # Fraud, Mobile
    "leader_is_non_direct": 2,       # Analytics, Data Engineering
    "non_direct_ratio_above_20pct": 3,  # Payments(25%), Analytics(40%), Mobile(40%)  [Data Eng = 20% excluded]
    "reporting_to_org_leader": 4,    # Payments, Fraud, Analytics, Mobile
}
