"""document object-storage lifecycle

Revision ID: 20260825_0007
Revises: 20260821_0006
Create Date: 2026-08-25
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260825_0007"
down_revision: str | Sequence[str] | None = "20260821_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TYPE document_status RENAME TO document_status_legacy")
    lifecycle = sa.Enum(
        "UPLOADING", "AVAILABLE", "QUARANTINED", "FAILED", "ARCHIVED", name="document_status"
    )
    lifecycle.create(op.get_bind(), checkfirst=False)
    # Legacy metadata never had an object. It must not become evidence or downloadable.
    op.execute(
        "ALTER TABLE documents ALTER COLUMN status TYPE document_status "
        "USING 'ARCHIVED'::document_status"
    )
    sa.Enum(name="document_status_legacy").drop(op.get_bind(), checkfirst=False)
    op.add_column(
        "documents", sa.Column("revision", sa.Integer(), server_default="1", nullable=False)
    )
    op.add_column("documents", sa.Column("storage_bucket", sa.String(63), nullable=True))
    op.add_column("documents", sa.Column("storage_key", sa.String(1024), nullable=True))
    op.drop_constraint("uq_documents_dossier_normalized_name", "documents", type_="unique")
    op.drop_constraint("uq_documents_dossier_sha256_digest", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_dossier_name_revision",
        "documents",
        ["dossier_id", "normalized_name", "revision"],
    )
    op.create_unique_constraint(
        "uq_documents_dossier_digest_revision",
        "documents",
        ["dossier_id", "sha256_digest", "revision"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_documents_dossier_digest_revision", "documents", type_="unique")
    op.drop_constraint("uq_documents_dossier_name_revision", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_dossier_sha256_digest", "documents", ["dossier_id", "sha256_digest"]
    )
    op.create_unique_constraint(
        "uq_documents_dossier_normalized_name", "documents", ["dossier_id", "normalized_name"]
    )
    op.drop_column("documents", "storage_key")
    op.drop_column("documents", "storage_bucket")
    op.drop_column("documents", "revision")
    op.execute("ALTER TYPE document_status RENAME TO document_status_lifecycle")
    legacy = sa.Enum("REGISTERED", "ARCHIVED", name="document_status")
    legacy.create(op.get_bind(), checkfirst=False)
    op.execute(
        "ALTER TABLE documents ALTER COLUMN status TYPE document_status "
        "USING 'ARCHIVED'::document_status"
    )
    sa.Enum(name="document_status_lifecycle").drop(op.get_bind(), checkfirst=False)
