"""Data lineage & observability.

Tracks, for every step of every run:
  * source -> target dataset mapping (where columns are renamed / cast / aggregated)
  * records read, processed, written, quarantined
  * start time, end time, duration, exit status

A run manifest is persisted to the lake under ``_lineage/`` so any Gold number
can be traced back to its raw source and audited later.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any

from .logging_utils import get_logger

log = get_logger("lineage")


@dataclass
class StepLineage:
    step: str                      # e.g. "bronze_ingest:employees"
    source: str                    # e.g. "postgres.public.employees"
    target: str                    # e.g. "bronze/employees/year=2026/month=07/day=27"
    records_read: int = 0
    records_processed: int = 0
    records_written: int = 0
    records_quarantined: int = 0
    started_at: str = ""
    ended_at: str = ""
    duration_seconds: float = 0.0
    status: str = "PENDING"        # SUCCESS | FAILED | PENDING
    notes: str = ""
    column_mappings: list[str] = field(default_factory=list)


class RunLineage:
    """Collects StepLineage entries for one pipeline run and writes a manifest."""

    def __init__(self, run_id: str):
        self.run_id = run_id
        self.started_at = datetime.now(timezone.utc)
        self.steps: list[StepLineage] = []

    def step(self, step: str, source: str, target: str, column_mappings: list[str] | None = None) -> "_StepContext":
        return _StepContext(self, step, source, target, column_mappings or [])

    def to_dict(self) -> dict[str, Any]:
        ended = datetime.now(timezone.utc)
        return {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "ended_at": ended.isoformat(),
            "duration_seconds": round((ended - self.started_at).total_seconds(), 3),
            "status": "FAILED" if any(s.status == "FAILED" for s in self.steps) else "SUCCESS",
            "steps": [asdict(s) for s in self.steps],
        }

    def summary_table(self) -> str:
        rows = ["step | read | processed | written | quarantined | status"]
        for s in self.steps:
            rows.append(
                f"{s.step} | {s.records_read} | {s.records_processed} | "
                f"{s.records_written} | {s.records_quarantined} | {s.status}"
            )
        return "\n".join(rows)


class _StepContext:
    """Context manager that times a step and records its outcome."""

    def __init__(self, run: RunLineage, step: str, source: str, target: str, column_mappings: list[str]):
        self.run = run
        self.entry = StepLineage(
            step=step, source=source, target=target, column_mappings=column_mappings
        )
        self._t0 = None

    def __enter__(self) -> StepLineage:
        self._t0 = datetime.now(timezone.utc)
        self.entry.started_at = self._t0.isoformat()
        log.info("START step=%s source=%s target=%s", self.entry.step, self.entry.source, self.entry.target)
        return self.entry

    def __exit__(self, exc_type, exc, tb) -> bool:
        t1 = datetime.now(timezone.utc)
        self.entry.ended_at = t1.isoformat()
        self.entry.duration_seconds = round((t1 - self._t0).total_seconds(), 3)
        if exc_type is None:
            self.entry.status = "SUCCESS"
            log.info(
                "END   step=%s read=%d processed=%d written=%d quarantined=%d duration=%.3fs status=SUCCESS",
                self.entry.step, self.entry.records_read, self.entry.records_processed,
                self.entry.records_written, self.entry.records_quarantined, self.entry.duration_seconds,
            )
        else:
            self.entry.status = "FAILED"
            self.entry.notes = f"{exc_type.__name__}: {exc}"
            log.error("FAILED step=%s error=%s", self.entry.step, self.entry.notes)
        self.run.steps.append(self.entry)
        return False  # never swallow exceptions
