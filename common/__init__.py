"""Shared, reusable utilities for the ACME team-analytics ETL pipeline.

These modules are deliberately factored out of the individual jobs so that
database access, storage I/O, schema validation, logging, and lineage are
defined once and reused (per the Data Engineer Guide's code-reuse note).
"""
