# ACME Team Analytics — Data Engineering Pipeline

A batch ETL pipeline on a **medallion (Bronze → Silver → Gold)** data lake that ingests ACME
team data from **PostgreSQL**, cleans and validates it, and curates analytics tables that
answer seven critical business questions — explored in a **Jupyter notebook**.

Built for the Citi Coding Workshop **Data Engineer** track. The same code runs locally and in
the cloud with no code changes (behaviour is switched via environment variables).

---

## 1. Architecture

```
PostgreSQL (source)                     Data Lake (local FS or S3)
  employees                     ┌──────────────────────────────────────────┐
  teams            ── ingest ──▶│ BRONZE  raw, immutable, partitioned by     │
  team_members                  │         year=YYYY/month=MM/day=DD          │
  achievements                  ├──────────────────────────────────────────┤
                                │ SILVER  cleaned, cast, deduped, validated  │
                                │         (Pydantic) + _quarantine/ zone     │
                                ├──────────────────────────────────────────┤
                                │ GOLD    curated tables answering Q1–Q7     │
                                └──────────────────────────────────────────┘
                                                    │
                                          Jupyter notebook (charts + narrative)
        + lineage manifest per run under  _lineage/<run_id>.json
```

The seven business questions and where each is answered:

| # | Question | Gold artifact |
|---|----------|---------------|
| Q1 | Who are the members of each team? | `team_roster` |
| Q2 | Where are the teams located? | `team_locations` |
| Q3 | Key achievements per team, per month? | `team_monthly_achievements` |
| Q4 | Teams whose leader is not co-located? | `team_metrics.leader_not_colocated` |
| Q5 | Teams whose leader is non-direct staff? | `team_metrics.leader_is_non_direct` |
| Q6 | Teams with non-direct ratio > 20%? | `team_metrics.non_direct_ratio_above_20pct` |
| Q7 | Teams reporting to an organization leader? | `team_metrics.reports_to_org_leader` |

`business_answers` is a one-row summary of the five counting questions.

---

## 2. Repository layout

```
acme-team-etl/
├── job.py                  # entrypoint: bronze -> silver -> gold + lineage manifest
├── config.py               # env-driven config; IS_LOCAL local/cloud branching
├── requirements.txt
├── .env.sample
├── common/                 # reusable, factored-out helpers (no duplicated logic)
│   ├── io.py               #   PostgreSQL reads + parquet/S3 I/O + medallion paths
│   ├── schemas.py          #   Pydantic contracts + validate/quarantine splitter
│   ├── lineage.py          #   per-step counts, timings, status, source->target map
│   └── logging_utils.py    #   structured INFO/WARN/ERROR logging
├── jobs/
│   ├── bronze_ingest.py    #   PostgreSQL -> Bronze (raw, partitioned, idempotent)
│   ├── silver_transform.py #   Bronze -> Silver (clean, dedupe, validate, quarantine)
│   └── gold_aggregate.py   #   Silver -> Gold (pure transforms answering Q1–Q7)
├── seed/
│   ├── ddl.sql             #   portable source schema
│   ├── data.py             #   deterministic synthetic dataset + EXPECTED_ANSWERS
│   └── seed_postgres.py    #   loads DDL + data into the source DB
├── tests/                  # pytest: schemas, silver, gold metrics, reconciliation
└── notebooks/
    └── analytics.ipynb     # answers Q1–Q7 with narrative + charts
```

---

## 3. Setup & run (local)

The workshop convention is to place this folder under `data/acme-team-etl/` in your cloned
`coding-workshop-participant` repo. It also runs standalone.

```sh
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure (the VDI injects POSTGRES_* automatically; otherwise:)
cp .env.sample .env          # then export the vars, or set them in your shell

# 3. Seed the source PostgreSQL database
python -m seed.seed_postgres

# 4. Run the full pipeline (bronze -> silver -> gold)
python job.py                # or: python job.py --seed   (seed + run in one shot)

# 5. Explore the results
jupyter notebook notebooks/analytics.ipynb
```

Run a single stage with `python job.py --stage {bronze|silver|gold}`.

### Configuration (all via environment variables)

| Variable | Local default | Cloud |
|----------|---------------|-------|
| `IS_LOCAL` | `true` | `false` |
| `POSTGRES_HOST/PORT/NAME/USER/PASS` | `localhost:5432` … | AWS Aurora endpoint (SSL required) |
| `DATA_LAKE_ROOT` | `./data-lake` | — |
| `S3_BUCKET` | — | lake bucket (used when `IS_LOCAL=false`) |
| `S3_ENDPOINT_URL` | — | set for LocalStack (`http://localhost:4566`) |
| `DATABASE_URL` | *(optional)* | full SQLAlchemy URL override |
| `INGEST_DATE` | today (UTC) | pin the Bronze partition date |

When `IS_LOCAL=false`, `config.py` adds `sslmode=require` for Aurora and writes the lake to
`s3://$S3_BUCKET`. **No code changes** are needed to move between local and cloud.

### Cloud deployment (workshop)

Per the Data Engineer Guide, enable the EKS job environment and deploy:

```sh
echo "export TF_VAR_aws_eks_enabled=true" >> ~/.bashrc
source ~/.bashrc
../bin/deploy-backend.sh
kubectl logs -f job/python-job
```

---

## 4. Data quality, lineage & resilience

**Schema validation (Pydantic).** Every Silver dataset has an explicit contract in
`common/schemas.py`: required non-null fields, enforced types, and domain constraints
(`employment_type ∈ {direct, non-direct}`, `impact_score ∈ 1..10`, month coerced to the first
of the month). Invalid rows do **not** fail the pipeline — they are routed to
`silver/_quarantine/<dataset>/…` with a `_error` reason column (dead-letter zone).

**Deduplication.** Silver deduplicates on each dataset's natural key
(e.g. `team_members` on `(team_id, employee_id)`).

**Idempotency.** Bronze overwrites only the current ingest-date partition; Silver and Gold
overwrite their dataset paths. Running any stage twice produces identical output with no
duplicate rows (covered by `test_idempotent_rerun`).

**Lineage & observability.** Each run writes `_lineage/<run_id>.json` capturing, per step:
source → target, records read / processed / written / quarantined, start/end/duration, and
status. Structured `INFO/WARN/ERROR` logs stream to stdout (captured by `tee` / `kubectl logs`).

**Error handling.** DB engine uses `pool_pre_ping` for transient-failure resilience; the
top-level entrypoint records failures to the lineage manifest and exits non-zero.

### Source → target mapping (lineage summary)

| Layer | Source | Target | Transformation |
|-------|--------|--------|----------------|
| Bronze | `postgres.<table>` | `bronze/<table>/year=/month=/day=` | raw passthrough |
| Silver | `bronze/<table>` | `silver/<table>` | trim, cast, lowercase enums, dedupe, Pydantic validate, quarantine |
| Gold | `silver.*` | `gold/team_roster` | join members → employees; flag leader |
| Gold | `silver.*` | `gold/team_metrics` | headcount + non-direct ratio; derive leader/location/reporting flags |
| Gold | `gold.team_metrics` | `gold/team_locations` | team & leader location + colocation flag |
| Gold | `silver.achievements` | `gold/team_monthly_achievements` | group by (team, month); count + avg impact |
| Gold | `gold.team_metrics` | `gold/business_answers` | aggregate flags into headline counts |

---

## 5. Testing & evidence

```sh
pytest -q                                   # 19 tests
pytest --cov=jobs --cov=common --cov=seed   # with coverage
```

Test suite:
- **Schema/validation** (`test_schemas.py`) — enum/domain/non-null rules; valid vs quarantine split.
- **Silver** (`test_silver_transform.py`) — dedupe removes the injected duplicate; cleaning/casting.
- **Gold metrics** (`test_gold_aggregate.py`) — each of Q1–Q7 asserted against hand-computed
  ground truth in `seed/data.py`, including the **exactly-20%** edge case (Team 6) being excluded.
- **Integration + reconciliation** (`test_reconciliation.py`) — runs the real `job.py` end to
  end on a throwaway SQLite DB, reconciles Silver↔Gold row counts, confirms the quarantined row,
  and verifies idempotency across two runs.

> Note: the integration tests run `job.py` in a **subprocess** (for clean env isolation), so the
> `--cov` numbers reflect only in-process unit tests. Bronze/Silver/Gold I/O is fully exercised
> end-to-end by those integration tests.

**Verified answers** (from `gold/business_answers`, matching `EXPECTED_ANSWERS`):

| Metric | Value | Teams |
|--------|-------|-------|
| Total teams | 6 | — |
| Q4 Leaders not co-located | 2 | Fraud, Mobile |
| Q5 Non-direct leaders | 2 | Analytics, Data Engineering |
| Q6 Non-direct ratio > 20% | 3 | Payments (25%), Analytics (40%), Mobile (40%) |
| Q7 Reporting to org leader | 4 | Payments, Fraud, Analytics, Mobile |

Reconciliation from the run manifest: `team_members` 27 raw → 26 Silver (1 duplicate removed) →
26 Gold roster (0 dropped); `achievements` 12 → 11 valid + 1 quarantined.

---

## 6. Assumptions, trade-offs & limitations

**Assumptions**
- A team's *location* is the most common member location (deterministic alphabetical tie-break).
- The team *leader* is counted as a team member.
- "Reporting to an organization leader" means the team's `reports_to_employee_id` points to an
  employee flagged `is_org_leader = true`.
- The >20% non-direct threshold is **strictly greater than** (exactly 20% is excluded).
- Source systems (Employee Directory, Project Tracking, Performance Mgmt) are simulated by a
  seeded PostgreSQL database, per the "self-service, no integrations" requirement.

**Trade-offs**
- **Pandas over Spark.** The Data Engineer Guide recommends Python/Pandas; for this data volume
  it is simpler, faster to run, and has no JVM/jar setup. The I/O and transform layers are
  cleanly separated, so swapping in PySpark later touches only `common/io.py` and the job bodies.
- **Storage abstraction** (`common/io.py`) writes parquet to a local path or `s3://` transparently,
  so local and cloud share one code path.
- **SQLite in tests** keeps the integration test hermetic (no running Postgres needed) while the
  production target remains PostgreSQL via the same SQLAlchemy layer.

**Known limitations**
- No incremental/CDC ingestion — Bronze is a full snapshot per ingest date (idempotent by date).
- Retry/backoff is limited to SQLAlchemy `pool_pre_ping`; a full exponential-backoff wrapper
  would harden transient S3/DB failures further.
- The dataset is synthetic and intentionally small to make every answer verifiable.
