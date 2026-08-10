"""Establish the Alembic-managed PostgreSQL schema baseline.

Revision ID: 20260810_0001
Revises:
Create Date: 2026-08-10 00:00:00+00:00
"""

from collections.abc import Sequence

revision: str = "20260810_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Mark the initial schema baseline; approved tables arrive in later revisions."""


def downgrade() -> None:
    """The baseline contains no application objects to remove."""
