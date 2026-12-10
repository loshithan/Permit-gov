"""Initial schema: all entities, rationale CHECK, append-only triggers on AgentAction / HumanDecision.

Revision ID: 0001
Revises:
"""
from alembic import op
from src.domain import (
    audit_triggers,
    models,  # noqa: F401
)
from src.domain.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    # Baseline: the ORM metadata is the single source of truth for the first revision (tables, FKs, indexes and the
    # `ck_departure_requires_rationale` CHECK on human_decisions). Later revisions must be explicit op.* migrations.
    Base.metadata.create_all(bind)
    audit_triggers.install(bind)  # BEFORE UPDATE/DELETE trigger => immutable audit trail at the database level


def downgrade() -> None:
    bind = op.get_bind()
    audit_triggers.uninstall(bind)
    Base.metadata.drop_all(bind)
