"""SQLAlchemy adapter for governed evaluation preparation."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.intake import SQLAlchemyIntakeTransaction, _document
from app.db.models.document import Document
from app.db.session import acquire_session
from app.services.governed_evaluation import (
    GovernedEvaluationService,
    GovernedRegistryProvider,
)
from app.services.intake import DocumentRecord


class SQLAlchemyGovernedEvaluationTransaction(SQLAlchemyIntakeTransaction):
    """Read-only evaluation UoW with ordered row locks for the Document catalog."""

    def locked_documents(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
    ) -> tuple[DocumentRecord, ...]:
        statement = (
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.workspace_id == workspace_id,
                Document.project_id == project_id,
                Document.dossier_id == dossier_id,
            )
            .order_by(Document.document_id)
            .with_for_update(of=Document)
        )
        return tuple(_document(row) for row in self._scalars(statement))


def create_governed_evaluation_transaction_factory(
    session_factory: Callable[[], Session],
) -> Callable[[], SQLAlchemyGovernedEvaluationTransaction]:
    def factory() -> SQLAlchemyGovernedEvaluationTransaction:
        return SQLAlchemyGovernedEvaluationTransaction(acquire_session(session_factory))

    return factory


def create_governed_evaluation_service(
    session_factory: object,
    registry_provider: GovernedRegistryProvider,
) -> GovernedEvaluationService:
    if not callable(session_factory):
        raise TypeError("governed evaluation session factory is not callable")
    return GovernedEvaluationService(
        create_governed_evaluation_transaction_factory(
            cast(Callable[[], Session], session_factory)
        ),
        registry_provider,
    )


__all__ = [
    "SQLAlchemyGovernedEvaluationTransaction",
    "create_governed_evaluation_service",
    "create_governed_evaluation_transaction_factory",
]
