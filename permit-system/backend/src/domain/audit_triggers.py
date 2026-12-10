"""Append-only enforcement for AgentAction / HumanDecision (PostgreSQL + SQLite for offline tests)."""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.engine import Connection

APPEND_ONLY_TABLES = ("agent_actions", "human_decisions")


def install(conn: Connection) -> None:
    dialect = conn.dialect.name
    if dialect == "postgresql":
        conn.execute(text("""
            CREATE OR REPLACE FUNCTION forbid_audit_mutation() RETURNS trigger AS $$
            BEGIN
              RAISE EXCEPTION 'append-only audit table: % not permitted on %', TG_OP, TG_TABLE_NAME;
            END; $$ LANGUAGE plpgsql;"""))
        for t in APPEND_ONLY_TABLES:
            conn.execute(text(f"DROP TRIGGER IF EXISTS trg_{t}_append_only ON {t}"))
            conn.execute(text(
                f"CREATE TRIGGER trg_{t}_append_only BEFORE UPDATE OR DELETE ON {t} "
                "FOR EACH ROW EXECUTE FUNCTION forbid_audit_mutation()"))
    elif dialect == "sqlite":
        for t in APPEND_ONLY_TABLES:
            for op in ("UPDATE", "DELETE"):
                conn.execute(text(
                    f"CREATE TRIGGER IF NOT EXISTS trg_{t}_no_{op.lower()} BEFORE {op} ON {t} "
                    f"BEGIN SELECT RAISE(ABORT, 'append-only audit table'); END"))


def uninstall(conn: Connection) -> None:
    if conn.dialect.name == "postgresql":
        for t in APPEND_ONLY_TABLES:
            conn.execute(text(f"DROP TRIGGER IF EXISTS trg_{t}_append_only ON {t}"))
        conn.execute(text("DROP FUNCTION IF EXISTS forbid_audit_mutation()"))
