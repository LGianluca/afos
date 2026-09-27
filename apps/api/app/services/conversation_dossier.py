"""Read saved internal dossiers and append human reviews without evaluating again."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import Field, model_validator

from app.models.case_intake import PreEligibilityCaseSnapshot
from app.models.pre_eligibility_dossier import DossierAction, EvidenceInventoryItem, RequirementFinding
from app.persistence.errors import PersistenceUnavailableError
from app.rule_packs.pre_eligibility_governance import PreEligibilityDossierV1
from app.services.conversation_evaluation import (
    HASH_PATTERN,
    ConversationEvaluationRead,
    ConversationEvaluationRecord,
    ConversationEvaluationService,
    ConversationEvaluationSummary,
    EvaluationTransaction,
    _digest,
    _json,
)
from app.services.conversation_facts import FactModel
from app.services.conversations import ConversationRecord
from app.services.opportunity_research import validate_jsonb_text
from app.services.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPermission,
    ProjectStatus,
    is_project_allowed,
)

ReviewDecision = Literal["REVIEWED", "CHANGES_REQUESTED"]
LIMITATIONS = (
    "Pre-valutazione interna riferita ai dati e al Rule Pack dello snapshot salvato.",
    "Non è una decisione amministrativa di ammissibilità né un dossier rilasciato all'esterno.",
    "La revisione registra il giudizio umano sul dossier; non cambia l'esito del motore.",
    "Pagina, estratto e valore dei PDF sono verificati dall'utente, senza confronto automatico del testo.",
    "Restano fuori i requisiti non modellati, la discrezionalità amministrativa e i controlli successivi.",
    "Modifiche successive a dati, documenti o regole richiedono una nuova valutazione e revisione.",
)


class ConversationDossierContent(FactModel):
    schema_version: Literal["afos.conversation-dossier/v1"]
    dossier_id: str
    project_id: UUID
    dossier_sha256: str
    as_of: date
    evaluation: ConversationEvaluationRead
    requirements: list[RequirementFinding]
    evidence_inventory: list[EvidenceInventoryItem]
    actions: list[DossierAction]
    limitations: list[str]


class ReviewConversationDossierRequest(FactModel):
    idempotency_key: UUID
    expected_revision: int = Field(ge=0, le=2147483646)
    content_sha256: str = Field(pattern=HASH_PATTERN)
    decision: ReviewDecision
    notes: str = Field(min_length=1, max_length=2000)
    human_confirmed: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if isinstance(value, dict) and value.get("human_confirmed") is not True:
            raise ValueError("explicit human review required")
        return value

    @model_validator(mode="after")
    def bounded_notes(self):
        validate_jsonb_text(self.notes)
        if not self.notes.strip() or len(self.notes.encode()) > 8000:
            raise ValueError("invalid review notes")
        return self


class ConversationDossierReview(FactModel):
    review_id: UUID
    evaluation_id: UUID
    revision: int
    content_sha256: str
    decision: ReviewDecision
    notes: str
    human_confirmed: Literal[True]
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime


class ConversationDossierRead(FactModel):
    content: ConversationDossierContent
    content_sha256: str
    revision: int
    review_state: Literal["UNREVIEWED", "REVIEWED", "CHANGES_REQUESTED"]
    latest_review: ConversationDossierReview | None
    can_review: bool


class ConversationDossierReviewHistory(FactModel):
    items: list[ConversationDossierReview]
    next_cursor: UUID | None


@dataclass(frozen=True, slots=True, repr=False)
class DossierReviewRecord:
    review_id: UUID
    evaluation_id: UUID
    revision: int
    content_sha256: str
    decision: str
    notes: str
    human_confirmed: bool
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime
    idempotency_key: UUID
    request_hash: str


class DossierTransaction(EvaluationTransaction, Protocol):
    def dossier_review_current(self, evaluation_id): ...
    def dossier_review_replay(self, evaluation_id, user_id, key): ...
    def dossier_review_history(self, evaluation_id, after, limit): ...
    def add_dossier_review(self, record: DossierReviewRecord) -> None: ...


def _public_review(record: DossierReviewRecord) -> ConversationDossierReview:
    return ConversationDossierReview(**{
        key: getattr(record, key) for key in ConversationDossierReview.model_fields
    })


def _content(record: ConversationEvaluationRecord, conversation: ConversationRecord) -> ConversationDossierContent:
    """Allowlist a persisted dossier; validate digests/bindings, never replay the engine."""
    try:
        artifact = record.artifact
        if (artifact["schema_version"] not in {
                "afos.conversation-evaluation/v1", "afos.conversation-evaluation/v2",
            } or _digest(artifact) != record.artifact_sha256):
            raise ValueError("invalid artifact")
        result = ConversationEvaluationRead.model_validate_json(_json(record.detail))
        saved_result = ConversationEvaluationRead.model_validate_json(_json(artifact["result"]))
        snapshot = PreEligibilityCaseSnapshot.model_validate_json(_json(artifact["snapshot"]))
        dossier = PreEligibilityDossierV1.model_validate_json(_json(artifact["outcome"]["dossier"]))
        detail = result.model_dump(mode="json")
        summary = {key: detail[key] for key in ConversationEvaluationSummary.model_fields}
        if (result != saved_result or record.summary != summary
                or record.conversation_id != conversation.conversation_id
                or result.conversation_id != conversation.conversation_id
                or result.evaluation_id != record.evaluation_id
                or result.actor_user_id != record.actor_user_id or result.created_at != record.created_at
                or artifact["outcome"]["status"] != "COMPLETED"
                or (snapshot.case_id, dossier.case_id) != (str(record.evaluation_id),) * 2
                or (snapshot.project_id, dossier.project_id) != (str(conversation.project_id),) * 2
                or (snapshot.applicant_id, dossier.applicant_id) != (str(conversation.organization_id),) * 2
                or dossier.evaluation_id != snapshot.evaluation_context.evaluation_id
                or (snapshot.case_snapshot_sha256, dossier.case_snapshot_sha256)
                != (result.snapshot_sha256,) * 2
                or (dossier.measure_id, dossier.measure_version, dossier.pack_id, dossier.pack_version)
                != (result.pack.measure_id, result.pack.measure_version,
                    result.pack.rule_pack_id, result.pack.rule_pack_version)
                or dossier.eligibility_state.value != result.outcome
                or list(dossier.scope_and_limitations.missing_fact_paths) != result.missing_fact_paths
                or dossier.document_catalog_sha256 != snapshot.document_catalog_sha256
                or dossier.fact_set_sha256 != snapshot.fact_set_sha256):
            raise ValueError("invalid dossier binding")
        expected_rules = sorted((r.rule_id, r.state, r.reason_code, r.message) for r in result.rule_results)
        actual_rules = sorted((r.rule_id, r.state.value, r.reason_code.value, r.message)
                              for r in dossier.requirements)
        if expected_rules != actual_rules:
            raise ValueError("invalid rule binding")
        content = ConversationDossierContent(
            schema_version="afos.conversation-dossier/v1", dossier_id=dossier.dossier_id,
            project_id=conversation.project_id, dossier_sha256=dossier.pre_eligibility_dossier_sha256,
            as_of=dossier.as_of, evaluation=result, requirements=list(dossier.requirements),
            evidence_inventory=list(dossier.evidence_inventory), actions=list(dossier.actions),
            limitations=list(LIMITATIONS),
        )
        if len(_json(content.model_dump(mode="json")).encode()) > 3_000_000:
            raise ValueError("dossier too large")
        return content
    except (ValueError, TypeError, KeyError, AttributeError):
        raise PersistenceUnavailableError("saved dossier unavailable") from None


class ConversationDossierService(ConversationEvaluationService):
    @staticmethod
    def _evaluation_record(tx: DossierTransaction, conversation_id: UUID,
                           evaluation_id: UUID) -> ConversationEvaluationRecord:
        record = tx.evaluation_read(conversation_id, evaluation_id)
        if record is None:
            raise ProjectNotFoundError("resource not found")
        return record

    def read_dossier(self, actor, organization_id, workspace_id, conversation_id, evaluation_id):
        self._uuid(evaluation_id)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, access):
            conversation = self._read_conversation(
                tx, organization_id, workspace_id, conversation_id, write=False,
            )
            record = self._evaluation_record(tx, conversation_id, evaluation_id)
            content = _content(record, conversation)
            fingerprint = _digest(content.model_dump(mode="json"))
            current = tx.dossier_review_current(evaluation_id)
            project = self._project(tx, organization_id, workspace_id, conversation.project_id, lock=False)
            return ConversationDossierRead(
                content=content, content_sha256=fingerprint,
                revision=current.revision if current else 0,
                review_state=current.decision if current and current.content_sha256 == fingerprint
                else "UNREVIEWED",
                latest_review=_public_review(current) if current else None,
                can_review=project.status == ProjectStatus.ACTIVE and is_project_allowed(
                    access.actor_organization_role, access.actor_workspace_role,
                    ProjectPermission.UPDATE_PROJECT,
                ),
            )

    def review_dossier(self, actor, organization_id, workspace_id, conversation_id, evaluation_id,
                       request: ReviewConversationDossierRequest):
        self._uuid(evaluation_id)
        request = ReviewConversationDossierRequest.model_validate(request.model_dump())
        fingerprint = _digest(request.model_dump(mode="json"))
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, _, _):
            conversation = self._read_conversation(
                tx, organization_id, workspace_id, conversation_id, write=True,
            )
            now = self._now().astimezone(UTC)
            self._require_principal(tx, actor, now, lock=True)
            evaluation = self._evaluation_record(tx, conversation_id, evaluation_id)
            previous = tx.dossier_review_replay(evaluation_id, actor.user_id, request.idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                return _public_review(previous)
            content = _content(evaluation, conversation)
            current = tx.dossier_review_current(evaluation_id)
            if (request.content_sha256 != _digest(content.model_dump(mode="json"))
                    or request.expected_revision != (current.revision if current else 0)):
                raise ProjectConflictError("resource conflict")
            record = DossierReviewRecord(
                self._new_id(), evaluation_id, request.expected_revision + 1,
                request.content_sha256, request.decision, request.notes.strip(), True,
                actor.user_id, tx.fact_user_names({actor.user_id})[actor.user_id], now,
                request.idempotency_key, fingerprint,
            )
            tx.add_dossier_review(record)
            return _public_review(record)

    def list_dossier_reviews(self, actor, organization_id, workspace_id, conversation_id,
                             evaluation_id, *, after=None, limit=20):
        self._uuid(evaluation_id)
        after, limit = self._page_input(after, limit)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            self._evaluation_record(tx, conversation_id, evaluation_id)
            records = tx.dossier_review_history(evaluation_id, after, limit + 1)
            return ConversationDossierReviewHistory(
                items=[_public_review(record) for record in records[:limit]],
                next_cursor=records[limit - 1].review_id if len(records) > limit else None,
            )
