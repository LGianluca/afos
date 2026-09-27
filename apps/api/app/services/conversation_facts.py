"""Human-confirmed conversation data; no evaluation or automatic fact promotion."""

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.conversations import ConversationService, ConversationTransaction, MessageRecord
from app.services.opportunity_research import ResearchReport, validate_jsonb_text
from app.services.projects import (
    ProjectConflictError,
    ProjectNotFoundError,
    ProjectPermission,
    ProjectStatus,
    ProjectValidationError,
    is_project_allowed,
)

FACT_FIELDS = {
    "company_name": "Impresa / soggetto richiedente",
    "activity": "Attività svolta",
    "company_size": "Dimensione dell'impresa",
    "registered_office": "Sede legale",
    "operating_site": "Sede operativa",
    "investment_location": "Sede dell'investimento",
    "territory_context": "Territorio dichiarato, da precisare",
    "investment_description": "Investimento previsto",
    "expense_description": "Spese previste e trattamento IVA",
    "investment_amount": "Importo dell'investimento dichiarato (EUR)",
    "timing": "Tempi previsti",
}
PROFILE_FIELDS = {
    "territory": "territory_context", "activity": "activity", "size": "company_size",
    "investment": "investment_description", "amount": "investment_amount", "timing": "timing",
}
MONEY = re.compile(r"^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?$")


class FactModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ChangeConversationFactRequest(FactModel):
    idempotency_key: UUID
    expected_revision: int = Field(ge=0, le=2147483646)
    expected_message_sequence: int = Field(ge=0)
    action: Literal["CONFIRM", "REVOKE"]
    value: str | None = Field(default=None, max_length=1600)
    proposal_report_turn_id: UUID | None = None
    proposal_fact_index: int | None = Field(default=None, ge=0, le=11)

    @model_validator(mode="after")
    def consistent_action(self):
        if (self.proposal_report_turn_id is None) != (self.proposal_fact_index is None):
            raise ValueError("incomplete proposal")
        if self.action == "REVOKE":
            if self.value is not None or self.proposal_report_turn_id is not None:
                raise ValueError("invalid withdrawal")
        elif self.value is None or not self.value.strip():
            raise ValueError("missing confirmation value")
        validate_jsonb_text(self.value)
        return self


class FactProvenance(FactModel):
    kind: Literal["MANUAL", "PROFILE", "CORRECTED_PROFILE", "REVOKED"]
    proposal_value: str | None = None
    proposal_nature: Literal["USER_DECLARED", "INFERRED"] | None = None
    quote: str | None = None
    report_sha256: str | None = None
    message_sha256: str | None = None
    declared_by_user_id: UUID | None = None
    declared_by_name: str | None = None
    declared_at: datetime | None = None


class ConversationFactRevision(FactModel):
    revision_id: UUID
    conversation_id: UUID
    field_key: str
    revision: int
    action: Literal["CONFIRM", "REVOKE"]
    value: str | None
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime
    reviewed_message_sequence: int
    source_report_turn_id: UUID | None
    source_message_id: UUID | None
    source_profile_index: int | None
    provenance: FactProvenance


class ConversationFactProposal(FactModel):
    report_turn_id: UUID
    profile_fact_index: int
    report_finished_at: datetime
    value: str
    nature: Literal["USER_DECLARED", "INFERRED"]
    message_id: UUID
    message_sequence: int
    quote: str
    declared_by_user_id: UUID
    declared_by_name: str
    declared_at: datetime


class ConversationFactField(FactModel):
    field_key: str
    label: str
    value_type: Literal["text", "decimal"]
    state: Literal["MISSING", "PROPOSED", "DIFFERING_PROPOSALS", "CONFIRMED", "REVIEW"]
    current: ConversationFactRevision | None
    proposals: list[ConversationFactProposal]
    omitted_proposals: int


class ConversationFactSheet(FactModel):
    conversation_id: UUID
    message_sequence: int
    can_edit: bool
    fields: list[ConversationFactField]
    reports_truncated: bool
    excluded_proposals: int


class ConversationFactHistory(FactModel):
    items: list[ConversationFactRevision]
    next_cursor: UUID | None


@dataclass(frozen=True, slots=True)
class FactReportRecord:
    turn_id: UUID
    input_sequence: int
    research_report: dict


@dataclass(frozen=True, slots=True, repr=False)
class FactRevisionRecord:
    revision_id: UUID
    conversation_id: UUID
    field_key: str
    revision: int
    action: str
    value: str | None
    actor_user_id: UUID
    actor_display_name: str
    created_at: datetime
    reviewed_message_sequence: int
    source_report_turn_id: UUID | None
    source_message_id: UUID | None
    source_profile_index: int | None
    provenance: dict
    idempotency_key: UUID
    request_hash: str


class FactTransaction(ConversationTransaction, Protocol):
    def fact_reports(self, conversation_id: UUID, limit: int) -> tuple[FactReportRecord, ...]: ...
    def fact_report(self, conversation_id: UUID, turn_id: UUID) -> FactReportRecord | None: ...
    def fact_messages(self, conversation_id: UUID, ids: set[UUID]) -> tuple[MessageRecord, ...]: ...
    def fact_user_names(self, ids: set[UUID]) -> dict[UUID, str]: ...
    def latest_sequence(self, conversation_id: UUID) -> int: ...
    def fact_current(self, conversation_id: UUID, field_key: str) -> FactRevisionRecord | None: ...
    def fact_replay(self, conversation_id: UUID, user_id: UUID, key: UUID): ...
    def fact_history(self, conversation_id: UUID, field_key: str, after, limit): ...
    def add_fact_revision(self, record: FactRevisionRecord) -> None: ...


def public_revision(record: FactRevisionRecord) -> ConversationFactRevision:
    values = {k: v for k, v in asdict(record).items() if k in ConversationFactRevision.model_fields}
    # JSONB carries ISO strings; the strict JSON parser restores UUIDs/dates only.
    values["provenance"] = FactProvenance.model_validate_json(json.dumps(record.provenance))
    return ConversationFactRevision(**values)


def _value(field_key: str, value: str) -> str:
    validate_jsonb_text(value)
    if not value.strip() or len(value) > 1600 or len(value.encode()) > 6400:
        raise ValueError("invalid fact value")
    value = value.strip()
    if field_key == "investment_amount":
        if not MONEY.fullmatch(value):
            raise ValueError("invalid decimal amount")
        return format(Decimal(value), ".2f")
    return value


def _comparison(field_key: str, value: str) -> str:
    try:
        return _value(field_key, value).casefold()
    except ValueError:
        return value.strip().casefold()


def _proposals(tx: FactTransaction, conversation_id: UUID, rows: tuple):
    reports = [(row, ResearchReport.model_validate(row.research_report)) for row in rows]
    ids = set()
    for _, report in reports:
        for fact in report.profile.facts:
            try:
                ids.add(UUID(fact.message_id))
            except ValueError:
                pass
    messages = {m.message_id: m for m in tx.fact_messages(conversation_id, ids)}
    names = tx.fact_user_names({m.created_by_user_id for m in messages.values()
                               if m.created_by_user_id is not None})
    proposals, excluded = [], 0
    for row, report in reports:
        for index, fact in enumerate(report.profile.facts):
            try:
                message = messages.get(UUID(fact.message_id))
            except ValueError:
                message = None
            if (
                message is None or message.role != "user" or message.created_by_user_id is None
                or message.sequence > row.input_sequence or not fact.quote.strip()
                or fact.quote not in message.content
            ):
                excluded += 1
                continue
            proposal = ConversationFactProposal(
                report_turn_id=row.turn_id, profile_fact_index=index,
                report_finished_at=report.finished_at, value=fact.value, nature=fact.nature,
                message_id=message.message_id, message_sequence=message.sequence, quote=fact.quote,
                declared_by_user_id=message.created_by_user_id,
                declared_by_name=names[message.created_by_user_id], declared_at=message.created_at,
            )
            proposals.append((PROFILE_FIELDS[fact.field], proposal, report, message))
    return proposals, excluded


class ConversationFactService(ConversationService):
    def get_fact_sheet(self, actor, organization_id, workspace_id, conversation_id):
        with self._scope(actor, organization_id, workspace_id, write=False, lock=True) as (tx, _, access):
            conversation = self._read_conversation(
                tx, organization_id, workspace_id, conversation_id, write=False,
            )
            # One consistent snapshot against message, report and fact writers.
            self._project(tx, organization_id, workspace_id, conversation.project_id, lock=True)
            if tx.conversation(organization_id, workspace_id, conversation_id, lock=True) is None:
                raise ProjectNotFoundError("resource not found")
            self._require_principal(tx, actor, self._now(), lock=True)
            return self._fact_sheet(tx, conversation, access)

    def _fact_sheet(self, tx, conversation, access):
        project = self._project(
            tx, conversation.organization_id, conversation.workspace_id,
            conversation.project_id, lock=False,
        )
        reports = tx.fact_reports(conversation.conversation_id, 6)
        candidates, excluded = _proposals(tx, conversation.conversation_id, reports[:5])
        fields = []
        for field_key, label in FACT_FIELDS.items():
            current = tx.fact_current(conversation.conversation_id, field_key)
            proposals = [p for key, p, _, _ in candidates if key == field_key]
            distinct = {_comparison(field_key, p.value) for p in proposals}
            state = "MISSING" if not proposals else (
                "DIFFERING_PROPOSALS" if len(distinct) > 1 else "PROPOSED"
            )
            if current is not None and current.action == "CONFIRM":
                state = "REVIEW" if any(
                    (p.message_sequence > current.reviewed_message_sequence
                     or p.report_finished_at > current.created_at)
                    and _comparison(field_key, p.value) != _comparison(field_key, current.value)
                    for p in proposals
                ) else "CONFIRMED"
            fields.append(ConversationFactField(
                field_key=field_key, label=label,
                value_type="decimal" if field_key == "investment_amount" else "text",
                state=state, current=public_revision(current) if current else None,
                proposals=proposals[:5], omitted_proposals=max(0, len(proposals) - 5),
            ))
        return ConversationFactSheet(
            conversation_id=conversation.conversation_id,
            message_sequence=tx.latest_sequence(conversation.conversation_id),
            can_edit=project.status == ProjectStatus.ACTIVE and is_project_allowed(
                access.actor_organization_role, access.actor_workspace_role,
                ProjectPermission.UPDATE_PROJECT,
            ),
            fields=fields, reports_truncated=len(reports) > 5, excluded_proposals=excluded,
        )

    def change_fact(self, actor, organization_id, workspace_id, conversation_id,
                    field_key: str, request: ChangeConversationFactRequest):
        if field_key not in FACT_FIELDS:
            raise ProjectValidationError("invalid fact field")
        try:
            request = ChangeConversationFactRequest.model_validate(request.model_dump())
            value = _value(field_key, request.value) if request.action == "CONFIRM" else None
        except (ValueError, TypeError):
            raise ProjectValidationError("invalid fact request") from None
        fingerprint = sha256(json.dumps(
            {"field_key": field_key, **request.model_dump(mode="json")}, sort_keys=True,
        ).encode()).hexdigest()
        with self._scope(actor, organization_id, workspace_id, write=True) as (tx, now, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=True)
            now = self._now()
            self._require_principal(tx, actor, now, lock=True)
            previous = tx.fact_replay(conversation_id, actor.user_id, request.idempotency_key)
            if previous is not None:
                self._same_payload(previous.request_hash, fingerprint)
                return public_revision(previous)
            current = tx.fact_current(conversation_id, field_key)
            if (
                request.expected_revision != (current.revision if current else 0)
                or request.expected_message_sequence != tx.latest_sequence(conversation_id)
                or (request.action == "REVOKE" and (current is None or current.action != "CONFIRM"))
            ):
                raise ProjectConflictError("resource conflict")
            source_message_id = None
            provenance = FactProvenance(kind="REVOKED" if request.action == "REVOKE" else "MANUAL")
            if request.proposal_report_turn_id is not None:
                row = tx.fact_report(conversation_id, request.proposal_report_turn_id)
                if row is None:
                    raise ProjectNotFoundError("resource not found")
                proposals, _ = _proposals(tx, conversation_id, (row,))
                selected = next((item for item in proposals if item[0] == field_key
                                 and item[1].profile_fact_index == request.proposal_fact_index), None)
                if selected is None:
                    raise ProjectValidationError("invalid fact proposal")
                _, proposal, report, message = selected
                source_message_id = proposal.message_id
                provenance = FactProvenance(
                    kind="PROFILE" if _comparison(field_key, proposal.value) ==
                    _comparison(field_key, value) else "CORRECTED_PROFILE",
                    proposal_value=proposal.value, proposal_nature=proposal.nature,
                    quote=proposal.quote,
                    report_sha256=sha256(report.model_dump_json().encode()).hexdigest(),
                    message_sha256=sha256(message.content.encode()).hexdigest(),
                    declared_by_user_id=proposal.declared_by_user_id,
                    declared_by_name=proposal.declared_by_name, declared_at=proposal.declared_at,
                )
            record = FactRevisionRecord(
                self._new_id(), conversation_id, field_key, (current.revision if current else 0) + 1,
                request.action, value, actor.user_id, tx.fact_user_names({actor.user_id})[actor.user_id],
                now, request.expected_message_sequence, request.proposal_report_turn_id,
                source_message_id, request.proposal_fact_index, provenance.model_dump(mode="json"),
                request.idempotency_key, fingerprint,
            )
            tx.add_fact_revision(record)
            return public_revision(record)

    def list_fact_history(self, actor, organization_id, workspace_id, conversation_id,
                          field_key: str, *, after=None, limit=20):
        if field_key not in FACT_FIELDS:
            raise ProjectValidationError("invalid fact field")
        after, limit = self._page_input(after, limit)
        with self._scope(actor, organization_id, workspace_id, write=False) as (tx, _, _):
            self._read_conversation(tx, organization_id, workspace_id, conversation_id, write=False)
            records = tx.fact_history(conversation_id, field_key, after, limit + 1)
            return ConversationFactHistory(
                items=[public_revision(r) for r in records[:limit]],
                next_cursor=records[limit - 1].revision_id if len(records) > limit else None,
            )
