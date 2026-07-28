-- Source-system schema for ACME team analytics.
-- Written with portable types (INTEGER/TEXT/BOOLEAN/DATE) so the same DDL runs
-- on PostgreSQL (the workshop target) and on SQLite (used for the smoke test).
-- IDs are explicit (no SERIAL) so seeding is deterministic and idempotent.

DROP TABLE IF EXISTS achievements;
DROP TABLE IF EXISTS team_members;
DROP TABLE IF EXISTS teams;
DROP TABLE IF EXISTS employees;

CREATE TABLE employees (
    employee_id     INTEGER PRIMARY KEY,
    full_name       TEXT    NOT NULL,
    location        TEXT    NOT NULL,
    employment_type TEXT    NOT NULL,   -- 'direct' | 'non-direct'
    title           TEXT    NOT NULL,
    is_org_leader   BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE teams (
    team_id                INTEGER PRIMARY KEY,
    team_name              TEXT    NOT NULL,
    leader_employee_id     INTEGER NOT NULL REFERENCES employees(employee_id),
    reports_to_employee_id INTEGER REFERENCES employees(employee_id)
);

CREATE TABLE team_members (
    team_id     INTEGER NOT NULL REFERENCES teams(team_id),
    employee_id INTEGER NOT NULL REFERENCES employees(employee_id)
);

CREATE TABLE achievements (
    achievement_id INTEGER PRIMARY KEY,
    team_id        INTEGER NOT NULL REFERENCES teams(team_id),
    month          DATE    NOT NULL,   -- first day of the month
    title          TEXT    NOT NULL,
    description    TEXT    NOT NULL,
    impact_score   INTEGER NOT NULL    -- 1..10
);
