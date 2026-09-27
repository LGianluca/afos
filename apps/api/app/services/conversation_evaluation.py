"""Explicit human mapping to a server-governed pack, with persisted internal snapshots."""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal, Protocol
from uuid import UUID

from pydantic import Field, model_validator

from app.models.case_intake import (
    MAX_CASE_DOCUMENTS,
    CaseDocument,
    CaseFactInput,
    CaseObservation,
    PreEligibilityCaseIntakeV0,
)
from app.models.registry_backed_pre_eligibility import RegistryBackedPreEligibilityStatus
from app.models.rules import (
    BooleanValue,
    DateValue,
    DecimalValue,
    EvidenceRef,
    ExtractionMethod,
    IntegerValue,
    SourceType,
    StringValue,
)
from app.persistence.errors import PersistenceUnavailableError
from app.rule_packs.case_intake import prepare_pre_eligibility_case_from_executable_pack
from app.services.conversation_facts import (
    ConversationFactRevision,
    ConversationFactService,
    ConversationFactSheet,
    FactModel,
    FactTransaction,
)
from app.services.governed_evaluation import (
    GovernedEvaluationConflictError,
    GovernedEvaluationService,
    GovernedEvaluationUnavailableError,
    select_governed_pack,
)
from app.services.intake import DocumentStatus, DossierStatus
from app.services.opportunity_research import validate_jsonb_text
from app.services.projects import ProjectConflictError, ProjectNotFoundError, ProjectValidationError
from app.services.workflows.governed_pre_eligibility import execute_governed_pre_eligibility_workflow

ValueType = Literal["string", "boolean", "integer", "decimal", "date"]
HASH_PATTERN = r"^[0-9a-f]{64}$"
FACT_PATTERN = r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$"


class ConversationPackRead(FactModel):
    measure_id: str
    measure_version: str
    rule_pack_id: str
    rule_pack_version: str
    selection_sha256: str


class ConversationEvaluationField(FactModel):
    fact_id: str
    value_type: ValueType
    accepts_declaration: bool
    accepts_document: bool
    conditions: list[str]
    evidence_requirements: list[str]


class ConversationEvidenceDocument(FactModel):
    document_id: UUID
    dossier_id: UUID
    display_name: str
    media_type: str
    byte_size: int
    sha256_digest: str
    revision: int
    created_at: datetime
    updated_at: datetime


class ConversationDocumentScope(FactModel):
    dossier_id: UUID
    display_name: str
    updated_at: datetime
    documents: list[ConversationEvidenceDocument]
    truncated: bool


class ConversationEvaluationForm(FactModel):
    pack: ConversationPackRead
    fields: list[ConversationEvaluationField]
    fact_sheet: ConversationFactSheet
    context_sha256: str
    document_scope: ConversationDocumentScope | None


class ConversationFactMapping(FactModel):
    fact_id: str = Field(pattern=FACT_PATTERN, max_length=200)
    field_key: str = Field(max_length=40)
    revision_id: UUID
    value: str = Field(min_length=1, max_length=1600)

    @model_validator(mode="after")
    def bounded_text(self):
        validate_jsonb_text(self.value)
        if not self.value.strip() or len(self.value.encode()) > 6400:
            raise ValueError("invalid mapping value")
        return self


class ConversationDocumentMapping(FactModel):
    fact_id: str = Field(pattern=FACT_PATTERN, max_length=200)
    document_id: UUID
    page: int = Field(ge=1, le=100_000)
    value: str = Field(min_length=1, max_length=1600)
    quote: str = Field(min_length=1, max_length=1600)
    human_verified: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def explicit_verification(cls, value):
        if isinstance(value, dict) and value.get("human_verified") is not True:
            raise ValueError("explicit document verification required")
        return value

    @model_validator(mode="after")
    def bounded_text(self):
        for value in (self.value, self.quote):
            validate_jsonb_text(value)
            if not value.strip() or len(value.encode()) > 6400:
                raise ValueError("invalid document mapping")
        return self


class EvaluateConversationRequest(FactModel):
    idempotency_key: UUID
    pack_sha256: str = Field(pattern=HASH_PATTERN)
    context_sha256: str = Field(pattern=HASH_PATTERN)
    human_confirmed: Literal[True]
    mappings: list[ConversationFactMapping] = Field(max_length=100)
    dossier_id: UUID | None = None
    document_mappings: list[ConversationDocumentMapping] = Field(default_factory=list, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if isinstance(value, dict) and value.get("human_confirmed") is not True:
            raise ValueError("explicit human confirmation required")
        return value

    @model_validator(mode="after")
    def unique_facts(self):
        identifiers = [item.fact_id for item in (*self.mappings, *self.document_mappings)]
        if len(identifiers) > 100 or len(identifiers) != len(set(identifiers)):
            raise ValueError("duplicate fact mapping")
        if self.document_mappings and self.dossier_id is None:
            raise ValueError("document dossier required")
        return self


class ConversationMappedFact(FactModel):
    fact_id: str
    value_type: ValueType
    value: str
    source: ConversationFactRevision


class ConversationMappedDocument(FactModel):
    fact_id: str
    value_type: ValueType
    value: str
    source: ConversationEvidenceDocument
    page: int
    quote: str
    verified_by_user_id: UUID
    verified_by_name: str
    verified_at: datetime


class ConversationRuleResult(FactModel):
    rule_id: str
    state: Literal["PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "CONFLICT"]
    reason_code: str
    message: str


class ConversationEvaluationSummary(FactModel):
    evaluation_id: UUID
    conversation_id: UUID
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime
    pack: ConversationPackRead
    snapshot_sha256: str
    outcome: Literal["ELIGIBLE", "NOT_ELIGIBLE", "NOT_DETERMINABLE"]
    reason_codes: list[str]
    missing_fact_paths: list[str]


class ConversationEvaluationRead(ConversationEvaluationSummary):
    context_sha256: str
    mappings: list[ConversationMappedFact]
    rule_results: list[ConversationRuleResult]
    document_scope: ConversationDocumentScope | None = None
    document_mappings: list[ConversationMappedDocument] = Field(default_factory=list)


class ConversationEvaluationHistory(FactModel):
    items: list[ConversationEvaluationSummary]
    next_cursor: UUID | None


@dataclass(frozen=True, slots=True, repr=False)
class ConversationEvaluationRecord:
    evaluation_id: UUID
    conversation_id: UUID
    actor_user_id: UUID
    created_at: datetime
    idempotency_key: UUID
    request_hash: str
    summary: dict
    detail: dict
    artifact: dict
    artifact_sha256: str


class EvaluationTransaction(FactTransaction, Protocol):
    def evaluation_dossier(self, organization_id, workspace_id, project_id, dossier_id): ...
    def evaluation_documents(self, organization_id, workspace_id, project_id, dossier_id, limit): ...
    def evaluation_replay(self, conversation_id: UUID, user_id: UUID, key: UUID): ...
    def evaluation_read(self, conversation_id: UUID, evaluation_id: UUID): ...
    def evaluation_history(self, conversation_id: UUID, after, limit): ...
    def add_evaluation(self, record: ConversationEvaluationRecord) -> None: ...


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(value) -> str:
    return sha256(_json(value).encode()).hexdigest()


def _saved_evaluation(record: ConversationEvaluationRecord, conversation_id: UUID) -> ConversationEvaluationRead:
    """Check the saved public view against its artifact and authorized row identity."""
    try:
        artifact = record.artifact
        if (artifact["schema_version"] not in {
                "afos.conversation-evaluation/v1", "afos.conversation-evaluation/v2",
            } or _digest(artifact) != record.artifact_sha256):
            raise ValueError("invalid artifact")
        result = ConversationEvaluationRead.model_validate_json(_json(record.detail))
        saved = ConversationEvaluationRead.model_validate_json(_json(artifact["result"]))
        detail = result.model_dump(mode="json")
        summary = {key: detail[key] for key in ConversationEvaluationSummary.model_fields}
        if (result != saved or record.summary != summary
                or record.conversation_id != conversation_id or result.conversation_id != conversation_id
                or result.evaluation_id != record.evaluation_id
                or result.actor_user_id != record.actor_user_id or result.created_at != record.created_at
                or artifact["outcome"]["status"] != "COMPLETED"
                or result.snapshot_sha256 != artifact["snapshot"]["case_snapshot_sha256"]):
            raise ValueError("invalid evaluation binding")
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        raise PersistenceUnavailableError("saved evaluation unavailable") from None


def _context(sheet, now, document_scope=None) -> str:
    data = {"fact_sheet": sheet.model_dump(mode="json"), "as_of": now.date().isoformat()}
    if document_scope is not None:
        data["document_scope"] = document_scope.model_dump(mode="json")
    return _digest(data)


def _request_fingerprint(request) -> str:
    data = request.model_dump(mode="json")
    # Preserve replay of declaration-only requests saved before this additive contract.
    if request.dossier_id is None and not request.document_mappings:
        data.pop("dossier_id")
        data.pop("document_mappings")
    return _digest(data)


def _typed(value_type: str, raw: str):
    value = raw.strip()
    if value_type == "string":
        return StringValue(type="string", value=value)
    if value_type == "boolean" and value in {"true", "false"}:
        return BooleanValue(type="boolean", value=value == "true")
    if value_type == "integer" and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,15})", value):
        number = int(value)
        if abs(number) <= 9007199254740991:
            return IntegerValue(type="integer", value=number)
    if value_type == "decimal" and re.fullmatch(
        r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,12})?", value,
    ):
        return DecimalValue(type="decimal", value=value)
    if value_type == "date" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return DateValue(type="date", value=value)
    raise ValueError("invalid typed mapping")


def _display_value(value) -> str:
    data = value.model_dump(mode="json")["value"]
    return ("true" if data else "false") if type(data) is bool else str(data)


def _pack(selected) -> ConversationPackRead:
    entry = selected.entry
    return ConversationPackRead(
        measure_id=entry.measure_id, measure_version=entry.measure_version,
        rule_pack_id=entry.pack_id, rule_pack_version=entry.pack_version,
        selection_sha256=_digest(entry.model_dump(mode="json")),
    )


def _fields(selected) -> list[ConversationEvaluationField]:
    fields = []
    operators = {"equals": "uguale a", "not_equals": "diverso da", "exists": "presente",
                 "in": "uno tra", "gte": "maggiore o uguale a", "lte": "minore o uguale a"}
    for field in GovernedEvaluationService._form_fields(selected.entry, selected.catalog):
        accepts = True
        accepts_document = True
        conditions, requirements = [], []
        for binding in field.bindings:
            pairs = binding.evidence_requirements
            # Every binding must accept this evidence; no document/registry promotion.
            if pairs and not any(
                pair.source_type is SourceType.HUMAN_DECLARATION
                and pair.extraction_method is ExtractionMethod.HUMAN_DECLARED for pair in pairs
            ):
                accepts = False
            if not pairs or not any(
                pair.source_type is SourceType.DOCUMENT
                and pair.extraction_method is ExtractionMethod.HUMAN_VERIFIED for pair in pairs
            ):
                accepts_document = False
            expected = binding.expected
            values = expected if isinstance(expected, tuple) else (() if expected is None else (expected,))
            role = "Applicabilità" if binding.role.value == "APPLICABILITY" else "Requisito"
            conditions.append(f"{role}: {operators[binding.operator.value]} "
                              + ", ".join(_display_value(value) for value in values))
            requirements.extend(f"{pair.source_type.value}/{pair.extraction_method.value}"
                                for pair in pairs)
        fields.append(ConversationEvaluationField(
            fact_id=field.fact_id, value_type=field.value_type.value,
            accepts_declaration=accepts, accepts_document=accepts_document, conditions=conditions,
            evidence_requirements=sorted(set(requirements)),
        ))
    return fields


class ConversationEvaluationService(ConversationFactService):
    def __init__(self, transaction_factory, registry_provider=None, **kwargs):
        super().__init__(transaction_factory, **kwargs)
        self._registry_provider = registry_provider

    def _select(self, now):
        if self._registry_provider is None:
            raise PersistenceUnavailableError("governed registry unavailable")
        try:
            return select_governed_pack(self._registry_provider, now)
        except GovernedEvaluationConflictError:
            raise ProjectConflictError("resource conflict") from None
        except GovernedEvaluationUnavailableError:
            raise PersistenceUnavailableError("governed registry unavailable") from None

    @staticmethod
    def _catalog(selected):
        try:
            return _fields(selected)
        except GovernedEvaluationUnavailableError:
            raise PersistenceUnavailableError("governed registry unavailable") from None

    @staticmethod
    def _document_scope(tx, conversation, dossier_id):
        if dossier_id is None:
            return None
        ids = (conversation.organization_id, conversation.workspace_id, conversation.project_id)
        dossier = tx.evaluation_dossier(*ids, dossier_id)
        if dossier is None:
            raise ProjectNotFoundError("resource not found")
        if dossier.status is not DossierStatus.ACTIVE:
            raise ProjectConflictError("resource conflict")
        rows = tx.evaluation_documents(*ids, dossier_id, MAX_CASE_DOCUMENTS + 1)
        # No storage paths or signed URLs enter the form, its digest or the snapshot.
        documents = []
        for row in rows[:MAX_CASE_DOCUMENTS]:
            if (row.status is not DocumentStatus.AVAILABLE or row.media_type != "application/pdf"
                    or not row.storage_bucket or not row.storage_key or row.byte_size <= 0):
                raise ProjectConflictError("resource conflict")
            documents.append(ConversationEvidenceDocument(**{
                key: getattr(row, key) for key in ConversationEvidenceDocument.model_fields
            }))
        return ConversationDocumentScope(
            dossier_id=dossier.dossier_id, display_name=dossier.display_name,
            updated_at=dossier.updated_at, documents=documents,
            truncated=len(rows) > MAX_CASE_DOCUMENTS,
        )

    def evaluation_form(self, actor, organization_id, workspace_id, conversation_id, dossier_id=None):
        if dossier_id is not None:
            self._uuid(dossier_id)
        with self._scope(actor, organization_id, workspace_id, write=False, lock=True) as (tx, _, access):
            conversation = self._read_conversation(
                tx, organization_id, workspace_id, conversation_id, write=False,
            )
            self._project(tx, organization_id, workspace_id, conversation.project_id, lock=True)
            document_scope = self._document_scope(tx, conversation, dossier_id)
            if tx.conversation(organization_id, workspace_id, conversation_id, lock=True) is None:
                raise ProjectNotFoundError("resource not found")
            now = self._now().astimezone(UTC)
            self._require_principal(tx, actor, now, lock=True)
            selected = self._select(now)
            sheet = self._fact_sheet(tx, conversation, access)
            return ConversationEvaluationForm(
                pack=_pack(selected), fields=self._catalog(selected), fact_sheet=sheet,
                context_sha256=_context(sheet, now, document_scope), document_scope=document_scope,
            )

    def evaluate_conversation(self, actor, organization_id, workspace_id, conversation_id,
                              request: EvaluateConversationRequest):
        request = EvaluateConversationRequest.model_validate(request.model_dump())
        fingerprint = _request_fingerprint(request)
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, _, access):
            conversation = self._read_conversation(
                tx, organization_id, workspace_id, conversation_id, write=False,
            )
            project = self._project(tx, organization_id, workspace_id, conversation.project_id, lock=True)
            self._require_active(project)
            self._require_principal(tx, actor, self._now(), lock=True)
            previous = tx.evaluation_replay(conversation_id, actor.user_id, request.idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                return _saved_evaluation(previous, conversation_id)
            # Match the intake lock order, then lock the conversation snapshot last.
            document_scope = self._document_scope(tx, conversation, request.dossier_id)
            if tx.conversation(organization_id, workspace_id, conversation_id, lock=True) is None:
                raise ProjectNotFoundError("resource not found")
            now = self._now().astimezone(UTC)
            self._require_principal(tx, actor, now, lock=True)
            selected = self._select(now)
            pack = _pack(selected)
            sheet = self._fact_sheet(tx, conversation, access)
            if (request.pack_sha256 != pack.selection_sha256
                    or request.context_sha256 != _context(sheet, now, document_scope)):
                raise ProjectConflictError("resource conflict")
            catalog = {field.fact_id: field for field in self._catalog(selected)}
            sources = {field.field_key: field for field in sheet.fields}
            mapped, facts = [], []
            actor_name = tx.fact_user_names({actor.user_id})[actor.user_id]
            for mapping in sorted(request.mappings, key=lambda item: item.fact_id):
                field, source = catalog.get(mapping.fact_id), sources.get(mapping.field_key)
                if field is None or not field.accepts_declaration:
                    raise ProjectValidationError("invalid fact mapping")
                if (source is None or source.state != "CONFIRMED" or source.current is None
                        or source.current.action != "CONFIRM"
                        or source.current.revision_id != mapping.revision_id):
                    raise ProjectConflictError("resource conflict")
                try:
                    value = _typed(field.value_type, mapping.value)
                except (ValueError, TypeError):
                    raise ProjectValidationError("invalid typed mapping") from None
                mapped.append(ConversationMappedFact(
                    fact_id=mapping.fact_id, value_type=field.value_type,
                    value=_display_value(value), source=source.current,
                ))
                facts.append(CaseFactInput(path=mapping.fact_id, observations=(CaseObservation(
                    value=value,
                    evidence=EvidenceRef(
                        evidence_id=f"confirmation:{mapping.revision_id}:{mapping.fact_id}",
                        source_id=str(actor.user_id), source_type=SourceType.HUMAN_DECLARATION,
                        extraction_method=ExtractionMethod.HUMAN_DECLARED, locator=None,
                    ),
                    # The canonical intake timestamp has whole-second precision.
                    observed_at=now.replace(microsecond=0), observation_version="1",
                ),)))
            documents = {} if document_scope is None else {
                document.document_id: document for document in document_scope.documents
            }
            mapped_documents, used_documents = [], {}
            for mapping in sorted(request.document_mappings, key=lambda item: item.fact_id):
                field, document = catalog.get(mapping.fact_id), documents.get(mapping.document_id)
                if field is None or not field.accepts_document or document is None:
                    raise ProjectValidationError("invalid document mapping")
                if document.created_at > now:
                    raise ProjectConflictError("resource conflict")
                try:
                    value = _typed(field.value_type, mapping.value)
                except (ValueError, TypeError):
                    raise ProjectValidationError("invalid typed mapping") from None
                mapped_documents.append(ConversationMappedDocument(
                    fact_id=mapping.fact_id, value_type=field.value_type,
                    value=_display_value(value), source=document, page=mapping.page,
                    quote=mapping.quote.strip(), verified_by_user_id=actor.user_id,
                    verified_by_name=actor_name, verified_at=now,
                ))
                used_documents[document.document_id] = document
                facts.append(CaseFactInput(path=mapping.fact_id, observations=(CaseObservation(
                    value=value,
                    evidence=EvidenceRef(
                        evidence_id=f"document:{document.document_id}:{mapping.fact_id}",
                        source_id=str(document.document_id), source_type=SourceType.DOCUMENT,
                        document_id=str(document.document_id), document_version="1",
                        page=mapping.page, locator=None,
                        extraction_method=ExtractionMethod.HUMAN_VERIFIED,
                    ),
                    observed_at=now.replace(microsecond=0), observation_version="1",
                ),)))
            document_catalog = tuple(CaseDocument(
                document_id=str(document.document_id), document_version="1",
                document_type="REGISTERED_DOCUMENT", media_type=document.media_type,
                content_sha256=document.sha256_digest,
                received_at=document.created_at.astimezone(UTC).replace(microsecond=0),
                source_label=document.display_name[:100],
            ) for _, document in sorted(used_documents.items()))
            evaluation_id = self._new_id()
            entry = selected.entry
            intake = PreEligibilityCaseIntakeV0(
                case_id=str(evaluation_id), applicant_id=str(organization_id),
                project_id=str(conversation.project_id), pack_id=entry.pack_id,
                pack_version=entry.pack_version, pack_semantic_sha256=entry.draft_pack_semantic_sha256,
                as_of=now.date(), prepared_at=now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                prepared_by=str(actor.user_id), documents=document_catalog,
                facts=tuple(sorted(facts, key=lambda fact: fact.path)),
            )
            prepared = prepare_pre_eligibility_case_from_executable_pack(
                entry.executable_rule_pack, intake,
            )
            snapshot = prepared.snapshot
            if snapshot is None:
                raise ProjectValidationError("invalid evaluation input")
            outcome = execute_governed_pre_eligibility_workflow(snapshot, selected.registry)
            if (outcome.status is not RegistryBackedPreEligibilityStatus.COMPLETED
                    or outcome.evaluation is None):
                raise PersistenceUnavailableError("governed evaluation unavailable")
            results = outcome.evaluation.runtime_evaluation_report.rule_results
            result = ConversationEvaluationRead(
                evaluation_id=evaluation_id, conversation_id=conversation_id,
                actor_user_id=actor.user_id,
                actor_display_name=actor_name,
                created_at=now, pack=pack, snapshot_sha256=snapshot.case_snapshot_sha256,
                outcome=outcome.evaluation.aggregate_state.value,
                reason_codes=sorted({item.reason_code.value for item in results}),
                missing_fact_paths=list(snapshot.missing_fact_paths), context_sha256=request.context_sha256,
                mappings=mapped, document_scope=document_scope, document_mappings=mapped_documents,
                rule_results=[ConversationRuleResult(
                    rule_id=item.rule_id, state=item.state.value,
                    reason_code=item.reason_code.value, message=item.message,
                ) for item in results],
            )
            detail = result.model_dump(mode="json")
            summary = {key: detail[key] for key in ConversationEvaluationSummary.model_fields}
            artifact = {
                "schema_version": "afos.conversation-evaluation/v2",
                "request": request.model_dump(mode="json"), "result": detail,
                "fact_sheet": sheet.model_dump(mode="json"),
                "document_scope": document_scope.model_dump(mode="json") if document_scope else None,
                "snapshot": snapshot.model_dump(mode="json"),
                "selected_entry": entry.model_dump(mode="json"),
                "outcome": outcome.model_dump(mode="json"),
            }
            try:
                validate_jsonb_text(artifact)
            except ValueError:
                raise ProjectValidationError("invalid evaluation artifact") from None
            # Bounds apply before the sole commit; full artifacts stay private.
            if (len(_json(summary).encode()) > 120_000 or len(_json(detail).encode()) > 2_000_000
                    or len(_json(artifact).encode()) > 8_000_000):
                raise ProjectValidationError("evaluation artifact too large")
            tx.add_evaluation(ConversationEvaluationRecord(
                evaluation_id, conversation_id, actor.user_id, now, request.idempotency_key,
                fingerprint, summary, detail, artifact, _digest(artifact),
            ))
            return result

    def read_evaluation(self, actor, organization_id, workspace_id, conversation_id, evaluation_id):
        self._uuid(evaluation_id)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            record = tx.evaluation_read(conversation_id, evaluation_id)
            if record is None:
                raise ProjectNotFoundError("resource not found")
            return _saved_evaluation(record, conversation_id)

    def list_evaluations(self, actor, organization_id, workspace_id, conversation_id,
                         *, after=None, limit=50):
        after, limit = self._page_input(after, limit)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            rows = tx.evaluation_history(conversation_id, after, limit + 1)
            try:
                items = [ConversationEvaluationSummary.model_validate_json(_json(row))
                         for row in rows[:limit]]
                if any(item.conversation_id != conversation_id for item in items):
                    raise ValueError("invalid evaluation history binding")
            except (ValueError, TypeError):
                raise PersistenceUnavailableError("saved evaluation history unavailable") from None
            return ConversationEvaluationHistory(
                items=items, next_cursor=items[-1].evaluation_id if len(rows) > limit else None,
            )
