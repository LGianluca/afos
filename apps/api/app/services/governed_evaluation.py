"""Tenant-scoped preparation and command boundary for governed evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.models.approval_governance import AssuranceLevel
from app.models.case_intake import (
    CaseDocument,
    CaseFactInput,
    CaseFactRole,
    CaseFactValueType,
    CaseObservation,
    ExpectedCaseFact,
    PreEligibilityCaseIntakeV0,
    PreEligibilityCaseSnapshot,
)
from app.models.registry_backed_pre_eligibility import RegistryBackedPreEligibilityStatus
from app.models.release_registry import RulePackReleaseActivationStatus
from app.models.rules import (
    EvaluationContext,
    EvidenceRef,
    ExpectedValue,
    ExtractionMethod,
    Operator,
    PredicateApplicability,
    QualifiedEvidencePolicy,
    SourceType,
    TypedValue,
)
from app.persistence.unit_of_work import UnitOfWork, unit_of_work_scope
from app.rule_packs.case_intake import (
    executable_fact_catalog,
    prepare_pre_eligibility_case_from_executable_pack,
)
from app.rule_packs.release_registry_governance import (
    ResolutionStatusV1,
    RulePackReleaseRegistryEntryV1,
    RulePackReleaseRegistryV1,
    RulePackReleaseResolutionRequestV1,
    load_server_controlled_governed_registry,
    resolve_executable_rule_pack_v1,
)
from app.services.authentication import AuthenticationRequiredError
from app.services.intake import (
    DocumentRecord,
    DocumentStatus,
    DossierRecord,
    DossierStatus,
)
from app.services.projects import (
    ProjectPermission,
    ProjectRecord,
    ProjectStatus,
    is_project_allowed,
)
from app.services.tenancy import (
    Actor,
    OrganizationStatus,
    WorkspaceAccess,
    WorkspaceStatus,
)
from app.services.workflows.governed_pre_eligibility import (
    GovernedPreEligibilityOutcome,
    execute_governed_pre_eligibility_workflow,
)

MAX_GOVERNED_FACTS = 100


class GovernedEvaluationError(RuntimeError):
    pass


class GovernedEvaluationValidationError(GovernedEvaluationError, ValueError):
    pass


class GovernedEvaluationAuthorizationDeniedError(GovernedEvaluationError):
    pass


class GovernedEvaluationNotFoundError(GovernedEvaluationError):
    pass


class GovernedEvaluationConflictError(GovernedEvaluationError):
    pass


class GovernedEvaluationUnavailableError(GovernedEvaluationError):
    pass


@dataclass(frozen=True, slots=True, repr=False)
class EvidenceSubmission:
    document_id: UUID | None = None
    page: int | None = None


class EvidenceMode(StrEnum):
    REQUIRED = "REQUIRED"
    OPTIONAL = "OPTIONAL"
    FORBIDDEN = "FORBIDDEN"


@dataclass(frozen=True, slots=True, repr=False)
class FactSubmission:
    fact_id: str
    value: TypedValue
    evidence: EvidenceSubmission | None = None


@dataclass(frozen=True, slots=True, repr=False)
class EvidenceRequirement:
    source_type: SourceType
    extraction_method: ExtractionMethod


@dataclass(frozen=True, slots=True, repr=False)
class GovernedFormField:
    fact_id: str
    value_type: CaseFactValueType
    bindings: tuple[GovernedFactBinding, ...]


@dataclass(frozen=True, slots=True, repr=False)
class GovernedFactBinding:
    role: CaseFactRole
    operator: Operator
    expected: ExpectedValue
    evidence_mode: EvidenceMode
    evidence_requirements: tuple[EvidenceRequirement, ...]


@dataclass(frozen=True, slots=True, repr=False)
class GovernedEvaluationForm:
    measure_id: str
    measure_version: str
    rule_pack_id: str
    rule_pack_version: str
    fields: tuple[GovernedFormField, ...]


@dataclass(frozen=True, slots=True, repr=False)
class GovernedEvaluationResult:
    snapshot: PreEligibilityCaseSnapshot
    outcome: GovernedPreEligibilityOutcome


@dataclass(frozen=True, slots=True, repr=False)
class SelectedGovernedPack:
    registry: RulePackReleaseRegistryV1
    entry: RulePackReleaseRegistryEntryV1
    catalog: tuple[ExpectedCaseFact, ...]


class GovernedEvaluationTransaction(UnitOfWork, Protocol):
    """One UoW locking User -> Session -> Org -> Workspace -> Project -> Dossier -> Documents."""

    def principal_is_active(
        self, user_id: UUID, session_id: UUID, now: datetime, *, lock: bool
    ) -> bool: ...

    def workspace_access(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        actor_user_id: UUID,
        *,
        lock: bool,
    ) -> WorkspaceAccess | None: ...

    def project(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        *,
        lock: bool,
    ) -> ProjectRecord | None: ...

    def dossier(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        *,
        lock: bool,
    ) -> DossierRecord | None: ...

    def locked_documents(
        self,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
    ) -> tuple[DocumentRecord, ...]: ...


class GovernedEvaluationTransactionFactory(Protocol):
    def __call__(self) -> GovernedEvaluationTransaction: ...


class GovernedEvaluationClock(Protocol):
    def __call__(self) -> datetime: ...


class GovernedRegistryProvider(Protocol):
    def __call__(self) -> RulePackReleaseRegistryV1: ...


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def select_governed_pack(
    registry_provider: GovernedRegistryProvider, now: datetime,
) -> SelectedGovernedPack:
    """Shared server-owned registry selection for dossier and conversation commands."""
    try:
        registry = load_server_controlled_governed_registry(registry_provider())
    except Exception:
        raise GovernedEvaluationUnavailableError("governed registry is unavailable") from None
    active_entries = tuple(
        entry
        for entry in registry.entries
        if entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
    )
    if len(active_entries) != 1:
        raise GovernedEvaluationUnavailableError("governed registry is unavailable")
    entry = active_entries[0]
    if not entry.active_from <= now.date() <= entry.active_to:
        raise GovernedEvaluationUnavailableError("governed registry is unavailable")
    request = RulePackReleaseResolutionRequestV1(
        measure_id=entry.measure_id,
        measure_version=entry.measure_version,
        minimum_assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
        evaluation_context=EvaluationContext(evaluation_id=str(UUID(int=0)), as_of=now.date()),
    )
    resolution = resolve_executable_rule_pack_v1(registry, request)
    if (
        resolution.status is not ResolutionStatusV1.RESOLVED
        or resolution.executable_rule_pack != entry.executable_rule_pack
    ):
        raise GovernedEvaluationUnavailableError("governed registry is unavailable")
    try:
        periods = {
            (item.rule.effective_from, item.rule.effective_to)
            for item in entry.executable_rule_pack.entries
        }
        if len(periods) != 1:
            raise ValueError("executable Rule Pack has no unique effective period")
        effective_from, effective_to = periods.pop()
        catalog = executable_fact_catalog(entry.executable_rule_pack)
    except Exception:
        raise GovernedEvaluationUnavailableError("governed registry is unavailable") from None
    if now.date() < effective_from or (effective_to is not None and now.date() > effective_to):
        raise GovernedEvaluationConflictError("resource conflict")
    return SelectedGovernedPack(registry=registry, entry=entry, catalog=catalog)


class GovernedEvaluationService:
    def __init__(
        self,
        transaction_factory: GovernedEvaluationTransactionFactory,
        registry_provider: GovernedRegistryProvider,
        *,
        clock: GovernedEvaluationClock = utc_now,
    ) -> None:
        self._transaction_factory = transaction_factory
        self._registry_provider = registry_provider
        self._clock = clock

    def get_form(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
    ) -> GovernedEvaluationForm:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(tx, actor, *ids, now)
            selected = self._selected_pack(now)
        entry = selected.entry
        return GovernedEvaluationForm(
            measure_id=entry.measure_id,
            measure_version=entry.measure_version,
            rule_pack_id=entry.pack_id,
            rule_pack_version=entry.pack_version,
            fields=self._form_fields(entry, selected.catalog),
        )

    def evaluate(
        self,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        facts: tuple[FactSubmission, ...],
    ) -> GovernedEvaluationResult:
        ids = self._ids(organization_id, workspace_id, project_id, dossier_id)
        now = self._now()
        with unit_of_work_scope(self._transaction_factory) as tx:
            self._scope(tx, actor, *ids, now)
            selected = self._selected_pack(now)
            entry = selected.entry
            submissions = self._facts(
                facts,
                selected.catalog,
                self._fact_evidence_policies(entry, selected.catalog),
            )
            documents = tx.locked_documents(*ids)
            if any(item.status is not DocumentStatus.AVAILABLE for item in documents):
                raise GovernedEvaluationConflictError("resource conflict")
            snapshot = self._snapshot(actor, ids, submissions, documents, entry, now)
            outcome = execute_governed_pre_eligibility_workflow(snapshot, selected.registry)
            if outcome.status is not RegistryBackedPreEligibilityStatus.COMPLETED:
                raise GovernedEvaluationError("governed evaluation failed")
        return GovernedEvaluationResult(snapshot=snapshot, outcome=outcome)

    def _selected_pack(self, now: datetime) -> SelectedGovernedPack:
        return select_governed_pack(self._registry_provider, now)

    def _registry(self) -> RulePackReleaseRegistryV1:
        try:
            return load_server_controlled_governed_registry(self._registry_provider())
        except Exception:
            raise GovernedEvaluationUnavailableError("governed registry is unavailable") from None

    @staticmethod
    def _form_fields(
        entry: RulePackReleaseRegistryEntryV1,
        catalog: tuple[ExpectedCaseFact, ...],
    ) -> tuple[GovernedFormField, ...]:
        rules = tuple(item.rule for item in entry.executable_rule_pack.entries)
        fields: list[GovernedFormField] = []
        for fact_id in sorted({item.fact_path for item in catalog}):
            value_types = {item.value_type for item in catalog if item.fact_path == fact_id}
            if len(value_types) != 1:
                raise GovernedEvaluationUnavailableError("governed registry is unavailable")
            bindings: list[GovernedFactBinding] = []
            for rule in rules:
                if rule.fact_path == fact_id:
                    bindings.append(
                        GovernedEvaluationService._form_binding(
                            CaseFactRole.REQUIREMENT,
                            rule.operator,
                            rule.expected,
                            rule.requirement_evidence_policy,
                        )
                    )
                if (
                    isinstance(rule.applicability, PredicateApplicability)
                    and rule.applicability.fact_path == fact_id
                ):
                    bindings.append(
                        GovernedEvaluationService._form_binding(
                            CaseFactRole.APPLICABILITY,
                            rule.applicability.operator,
                            rule.applicability.expected,
                            rule.applicability_evidence_policy,
                        )
                    )
            unique_bindings = tuple(dict.fromkeys(bindings))
            if not unique_bindings:
                raise GovernedEvaluationUnavailableError("governed registry is unavailable")
            fields.append(
                GovernedFormField(
                    fact_id=fact_id,
                    value_type=value_types.pop(),
                    bindings=unique_bindings,
                )
            )
        return tuple(fields)

    @staticmethod
    def _form_binding(
        role: CaseFactRole,
        operator: Operator,
        expected: ExpectedValue,
        policy: QualifiedEvidencePolicy | None,
    ) -> GovernedFactBinding:
        qualifications = () if policy is None else policy.allowed_qualifications
        evidence_mode = (
            EvidenceMode.FORBIDDEN
            if policy is None
            else (
                EvidenceMode.REQUIRED
                if any(item.source_type is SourceType.DOCUMENT for item in qualifications)
                else EvidenceMode.OPTIONAL
            )
        )
        return GovernedFactBinding(
            role=role,
            operator=operator,
            expected=expected,
            evidence_mode=evidence_mode,
            evidence_requirements=tuple(
                EvidenceRequirement(item.source_type, item.extraction_method)
                for item in qualifications
            ),
        )

    @staticmethod
    def _fact_evidence_policies(
        entry: RulePackReleaseRegistryEntryV1,
        catalog: tuple[ExpectedCaseFact, ...],
    ) -> dict[str, tuple[EvidenceMode, tuple[EvidenceRequirement, ...]]]:
        policies: dict[str, tuple[EvidenceMode, tuple[EvidenceRequirement, ...]]] = {}
        for field in GovernedEvaluationService._form_fields(entry, catalog):
            candidates = {
                (binding.evidence_mode, binding.evidence_requirements)
                for binding in field.bindings
            }
            if len(candidates) != 1:
                raise GovernedEvaluationUnavailableError("governed registry is unavailable")
            mode, requirements = candidates.pop()
            if mode is EvidenceMode.FORBIDDEN and requirements:
                raise GovernedEvaluationUnavailableError("governed registry is unavailable")
            if mode is EvidenceMode.REQUIRED and not any(
                item.source_type is SourceType.DOCUMENT
                and item.extraction_method is ExtractionMethod.HUMAN_VERIFIED
                for item in requirements
            ):
                raise GovernedEvaluationUnavailableError("governed registry is unavailable")
            policies[field.fact_id] = (mode, requirements)
        return policies

    @staticmethod
    def _facts(
        facts: tuple[FactSubmission, ...],
        catalog: tuple[ExpectedCaseFact, ...],
        policies: dict[str, tuple[EvidenceMode, tuple[EvidenceRequirement, ...]]],
    ) -> tuple[FactSubmission, ...]:
        if type(facts) is not tuple or len(facts) > MAX_GOVERNED_FACTS:
            raise GovernedEvaluationValidationError("governed evaluation request is invalid")
        if any(type(item) is not FactSubmission for item in facts):
            raise GovernedEvaluationValidationError("governed evaluation request is invalid")
        identifiers = tuple(item.fact_id for item in facts)
        expected = {item.fact_path: item.value_type.value for item in catalog}
        if len(identifiers) != len(set(identifiers)) or any(
            item.fact_id not in expected or item.value.type != expected.get(item.fact_id)
            for item in facts
        ):
            raise GovernedEvaluationValidationError("governed evaluation request is invalid")
        for item in facts:
            evidence = item.evidence
            mode, requirements = policies.get(item.fact_id, (None, ()))
            if mode is None or (
                mode is EvidenceMode.FORBIDDEN and (evidence is not None or requirements)
            ) or (mode is EvidenceMode.REQUIRED and evidence is None):
                raise GovernedEvaluationValidationError("governed evaluation request is invalid")
            if evidence is None:
                continue
            if type(evidence) is not EvidenceSubmission:
                raise GovernedEvaluationValidationError("governed evaluation request is invalid")
            if type(evidence.document_id) is not UUID or (
                type(evidence.page) is not int or not 1 <= evidence.page <= 100_000
            ):
                raise GovernedEvaluationValidationError("governed evaluation request is invalid")
            if EvidenceRequirement(
                SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED
            ) not in requirements:
                raise GovernedEvaluationValidationError("governed evaluation request is invalid")
        return tuple(sorted(facts, key=lambda item: item.fact_id))

    def _snapshot(
        self,
        actor: Actor,
        ids: tuple[UUID, ...],
        facts: tuple[FactSubmission, ...],
        documents: tuple[DocumentRecord, ...],
        entry: RulePackReleaseRegistryEntryV1,
        now: datetime,
    ) -> PreEligibilityCaseSnapshot:
        documents_by_id = {item.document_id: item for item in documents}
        document_catalog = tuple(
            CaseDocument(
                document_id=str(item.document_id),
                document_version="1",
                document_type="REGISTERED_DOCUMENT",
                media_type=item.media_type,
                content_sha256=item.sha256_digest,
                received_at=item.created_at,
                source_label=item.display_name,
            )
            for item in documents
        )
        case_facts = []
        for item in facts:
            evidence = item.evidence
            document = None if evidence is None else documents_by_id.get(evidence.document_id)
            if evidence is not None and evidence.document_id is not None and document is None:
                raise GovernedEvaluationValidationError("governed evaluation request is invalid")
            is_document = document is not None
            case_facts.append(
                CaseFactInput(
                    path=item.fact_id,
                    observations=(
                        CaseObservation(
                            value=item.value,
                            evidence=EvidenceRef(
                                evidence_id=f"fact:{item.fact_id}",
                                source_id=(
                                    str(document.document_id) if is_document else str(actor.user_id)
                                ),
                                source_type=(
                                    SourceType.DOCUMENT
                                    if is_document
                                    else SourceType.HUMAN_DECLARATION
                                ),
                                document_id=(str(document.document_id) if is_document else None),
                                document_version=("1" if is_document else None),
                                page=(evidence.page if is_document and evidence else None),
                                locator=None,
                                extraction_method=(
                                    ExtractionMethod.HUMAN_VERIFIED
                                    if is_document
                                    else ExtractionMethod.HUMAN_DECLARED
                                ),
                            ),
                            observed_at=now,
                            observation_version="1",
                        ),
                    ),
                )
            )
        if any(
            observation.evidence.locator is not None
            for fact in case_facts
            for observation in fact.observations
        ):
            raise GovernedEvaluationError("governed evidence invariant failed")
        prepared = now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        intake = PreEligibilityCaseIntakeV0(
            case_id=str(ids[3]),
            applicant_id=str(ids[0]),
            project_id=str(ids[2]),
            pack_id=entry.pack_id,
            pack_version=entry.pack_version,
            pack_semantic_sha256=entry.draft_pack_semantic_sha256,
            as_of=now.date(),
            prepared_at=prepared,
            prepared_by=str(actor.user_id),
            documents=document_catalog,
            facts=tuple(case_facts),
        )
        prepared_outcome = prepare_pre_eligibility_case_from_executable_pack(
            entry.executable_rule_pack, intake
        )
        if prepared_outcome.snapshot is None:
            raise GovernedEvaluationValidationError("governed evaluation request is invalid")
        return prepared_outcome.snapshot

    @staticmethod
    def _scope(
        tx: GovernedEvaluationTransaction,
        actor: Actor,
        organization_id: UUID,
        workspace_id: UUID,
        project_id: UUID,
        dossier_id: UUID,
        now: datetime,
    ) -> None:
        if (
            type(actor) is not Actor
            or type(actor.user_id) is not UUID
            or type(actor.session_id) is not UUID
        ):
            raise AuthenticationRequiredError("authentication required")
        if not tx.principal_is_active(actor.user_id, actor.session_id, now, lock=True):
            raise AuthenticationRequiredError("authentication required")
        access = tx.workspace_access(organization_id, workspace_id, actor.user_id, lock=True)
        if access is None or not is_project_allowed(
            access.actor_organization_role,
            access.actor_workspace_role,
            ProjectPermission.READ_PROJECT,
        ):
            raise GovernedEvaluationNotFoundError("resource not found")
        if (
            access.organization_status is not OrganizationStatus.ACTIVE
            or access.workspace.status is not WorkspaceStatus.ACTIVE
        ):
            raise GovernedEvaluationConflictError("resource conflict")
        if not is_project_allowed(
            access.actor_organization_role,
            access.actor_workspace_role,
            ProjectPermission.UPDATE_PROJECT,
        ):
            raise GovernedEvaluationAuthorizationDeniedError("authorization denied")
        project = tx.project(organization_id, workspace_id, project_id, lock=True)
        if project is None:
            raise GovernedEvaluationNotFoundError("resource not found")
        if project.status is not ProjectStatus.ACTIVE:
            raise GovernedEvaluationConflictError("resource conflict")
        dossier = tx.dossier(organization_id, workspace_id, project_id, dossier_id, lock=True)
        if dossier is None:
            raise GovernedEvaluationNotFoundError("resource not found")
        if dossier.status is not DossierStatus.ACTIVE:
            raise GovernedEvaluationConflictError("resource conflict")

    def _now(self) -> datetime:
        value = self._clock()
        if (
            type(value) is not datetime
            or value.tzinfo is None
            or value.utcoffset() is None
            or value.microsecond != 0
        ):
            raise GovernedEvaluationError("governed evaluation clock is invalid")
        return value

    @staticmethod
    def _ids(*values: UUID) -> tuple[UUID, ...]:
        if len(values) != 4 or any(type(value) is not UUID for value in values):
            raise GovernedEvaluationValidationError("governed evaluation request is invalid")
        return values


__all__ = [
    "select_governed_pack",
    "EvidenceRequirement",
    "EvidenceMode",
    "EvidenceSubmission",
    "FactSubmission",
    "GovernedEvaluationAuthorizationDeniedError",
    "GovernedEvaluationConflictError",
    "GovernedEvaluationError",
    "GovernedEvaluationForm",
    "GovernedFactBinding",
    "GovernedEvaluationNotFoundError",
    "GovernedEvaluationResult",
    "GovernedEvaluationService",
    "GovernedEvaluationTransaction",
    "GovernedEvaluationUnavailableError",
    "GovernedEvaluationValidationError",
    "GovernedFormField",
]
