from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from test_release_registry_governance import registry as build_registry

from app.adapters.release_registry_json_file import load_governed_release_registry_json_file
from app.models.case_intake import CaseFactRole, CaseFactValueType, ExpectedCaseFact
from app.models.rules import (
    BooleanValue,
    EvidenceQualification,
    ExtractionMethod,
    IntegerValue,
    Operator,
    PredicateApplicability,
    QualifiedEvidencePolicy,
    SourceType,
    StringValue,
)
from app.rule_packs.case_intake import _fact_catalog_entries, executable_fact_catalog
from app.rule_packs.registry_bootstrap import (
    EXPECTED_ACTIVE_FROM,
    EXPECTED_ACTIVE_TO,
    EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
    EXPECTED_REGISTRY_ENTRY_ID,
    EXPECTED_REGISTRY_ENTRY_SHA256,
    EXPECTED_REGISTRY_ID,
    EXPECTED_REGISTRY_SHA256,
    RegistryBootstrapRequest,
    build_authoritative_registry_snapshot,
)
from app.rule_packs.release_registry_governance import ResolutionStatusV1
from app.services import governed_evaluation as governed_service_module
from app.services.governed_evaluation import (
    EvidenceMode,
    EvidenceRequirement,
    EvidenceSubmission,
    FactSubmission,
    GovernedEvaluationAuthorizationDeniedError,
    GovernedEvaluationConflictError,
    GovernedEvaluationService,
    GovernedEvaluationUnavailableError,
    GovernedEvaluationValidationError,
)
from app.services.intake import DossierRecord, DossierStatus
from app.services.projects import ProjectRecord, ProjectStatus
from app.services.tenancy import (
    Actor,
    OrganizationRole,
    OrganizationStatus,
    WorkspaceRecord,
    WorkspaceRole,
    WorkspaceStatus,
)

NOW = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bb2-bbbbbbbbbbbb")
PROJECT = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
DOSSIER = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
USER = UUID("11111111-1111-4111-8111-111111111111")
SESSION = UUID("22222222-2222-4222-8222-222222222222")
ACTOR = Actor(USER, SESSION)


@pytest.fixture
def governed_registry(tmp_path):
    return build_registry(tmp_path)


def _access(role=OrganizationRole.OWNER, workspace_role=None):
    return SimpleNamespace(
        workspace=WorkspaceRecord(
            WORKSPACE,
            ORG,
            "Workspace",
            "workspace",
            WorkspaceStatus.ACTIVE,
            NOW,
            NOW,
        ),
        organization_status=OrganizationStatus.ACTIVE,
        actor_organization_role=role,
        actor_workspace_role=workspace_role,
    )


def _transaction(role=OrganizationRole.OWNER, workspace_role=None):
    tx = MagicMock()
    tx.principal_is_active.return_value = True
    tx.workspace_access.return_value = _access(role, workspace_role)
    tx.project.return_value = ProjectRecord(
        PROJECT,
        ORG,
        WORKSPACE,
        "Project",
        "project",
        ProjectStatus.ACTIVE,
        USER,
        NOW,
        NOW,
    )
    tx.dossier.return_value = DossierRecord(
        DOSSIER,
        ORG,
        WORKSPACE,
        PROJECT,
        "Dossier",
        "dossier",
        DossierStatus.ACTIVE,
        USER,
        NOW,
        NOW,
    )
    tx.locked_documents.return_value = ()
    return tx


def _service(tx, governed_registry):
    return GovernedEvaluationService(
        lambda: tx,
        lambda: governed_registry,
        clock=lambda: NOW,
    )


def test_form_is_derived_from_the_single_active_registry_entry(governed_registry) -> None:
    tx = _transaction()
    form = _service(tx, governed_registry).get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)

    entry = governed_registry.entries[0]
    assert (form.measure_id, form.measure_version) == (
        entry.measure_id,
        entry.measure_version,
    )
    assert {item.fact_id for item in form.fields} == {
        item.rule.fact_path for item in entry.executable_rule_pack.entries
    }
    assert all(item.bindings for item in form.fields)
    assert all(
        binding.role.value == "REQUIREMENT" for item in form.fields for binding in item.bindings
    )
    tx.principal_is_active.assert_called_once_with(USER, SESSION, NOW, lock=True)
    tx.workspace_access.assert_called_once_with(ORG, WORKSPACE, USER, lock=True)
    tx.project.assert_called_once_with(ORG, WORKSPACE, PROJECT, lock=True)
    tx.dossier.assert_called_once_with(ORG, WORKSPACE, PROJECT, DOSSIER, lock=True)
    tx.commit.assert_called_once_with()
    tx.rollback.assert_not_called()
    tx.close.assert_called_once_with()


def test_form_projects_requirement_and_predicate_applicability_policies_separately(
    governed_registry,
) -> None:
    base = governed_registry.entries[0].executable_rule_pack.entries[0].rule
    applicability_path = "applicant.synthetic_applicability"
    requirement_policy = QualifiedEvidencePolicy(
        allowed_qualifications=(
            EvidenceQualification(
                source_type=SourceType.DOCUMENT,
                extraction_method=ExtractionMethod.HUMAN_VERIFIED,
            ),
        )
    )
    applicability_policy = QualifiedEvidencePolicy(
        allowed_qualifications=(
            EvidenceQualification(
                source_type=SourceType.HUMAN_DECLARATION,
                extraction_method=ExtractionMethod.HUMAN_DECLARED,
            ),
        )
    )
    rule = base.model_copy(
        update={
            "applicability": PredicateApplicability(
                mode="predicate",
                fact_path=applicability_path,
                operator=Operator.EQUALS,
                expected=BooleanValue(type="boolean", value=True),
            ),
            "requirement_evidence_policy": requirement_policy,
            "applicability_evidence_policy": applicability_policy,
        }
    )
    expected = rule.expected[0] if isinstance(rule.expected, tuple) else rule.expected
    assert expected is not None
    catalog = (
        ExpectedCaseFact(
            rule_id=rule.id,
            rule_version=rule.rule_version,
            fact_path=rule.fact_path,
            value_type=CaseFactValueType(expected.type),
            fact_roles=(CaseFactRole.REQUIREMENT,),
        ),
        ExpectedCaseFact(
            rule_id=rule.id,
            rule_version=rule.rule_version,
            fact_path=applicability_path,
            value_type=CaseFactValueType.BOOLEAN,
            fact_roles=(CaseFactRole.APPLICABILITY,),
        ),
    )
    fake_entry = SimpleNamespace(
        executable_rule_pack=SimpleNamespace(entries=(SimpleNamespace(rule=rule),))
    )

    fields = GovernedEvaluationService._form_fields(fake_entry, catalog)

    by_id = {item.fact_id: item for item in fields}
    requirement = by_id[rule.fact_path].bindings
    applicability = by_id[applicability_path].bindings
    assert requirement[0].role is CaseFactRole.REQUIREMENT
    assert requirement[0].evidence_mode.value == "REQUIRED"
    assert requirement[0].evidence_requirements[0].source_type is SourceType.DOCUMENT
    assert applicability[0].role is CaseFactRole.APPLICABILITY
    assert applicability[0].evidence_mode.value == "OPTIONAL"
    assert applicability[0].operator is Operator.EQUALS
    assert applicability[0].expected == BooleanValue(type="boolean", value=True)
    assert applicability[0].evidence_requirements[0].source_type is SourceType.HUMAN_DECLARATION


@pytest.mark.parametrize(
    ("operator", "expected"),
    [
        (Operator.EQUALS, BooleanValue(type="boolean", value=True)),
        (Operator.GTE, IntegerValue(type="integer", value=10)),
        (
            Operator.IN,
            (
                StringValue(type="string", value="A"),
                StringValue(type="string", value="B"),
            ),
        ),
    ],
)
def test_form_preserves_governed_operator_and_expected_without_input_domain(
    governed_registry, operator, expected
) -> None:
    base = governed_registry.entries[0].executable_rule_pack.entries[0].rule
    rule = base.model_copy(update={"operator": operator, "expected": expected})
    first = expected[0] if isinstance(expected, tuple) else expected
    catalog = (
        ExpectedCaseFact(
            rule_id=rule.id,
            rule_version=rule.rule_version,
            fact_path=rule.fact_path,
            value_type=CaseFactValueType(first.type),
            fact_roles=(CaseFactRole.REQUIREMENT,),
        ),
    )
    fake_entry = SimpleNamespace(
        executable_rule_pack=SimpleNamespace(entries=(SimpleNamespace(rule=rule),))
    )
    field = GovernedEvaluationService._form_fields(fake_entry, catalog)[0]
    assert field.bindings[0].operator is operator
    assert field.bindings[0].expected == expected
    assert not hasattr(field, "required")
    assert not hasattr(field, "allowed_values")


def test_form_fails_closed_on_incompatible_shared_fact_types(governed_registry) -> None:
    rule = governed_registry.entries[0].executable_rule_pack.entries[0].rule
    catalog = (
        ExpectedCaseFact(
            rule_id=rule.id,
            rule_version=rule.rule_version,
            fact_path=rule.fact_path,
            value_type=CaseFactValueType.STRING,
            fact_roles=(CaseFactRole.REQUIREMENT,),
        ),
        ExpectedCaseFact(
            rule_id=f"{rule.id}.OTHER",
            rule_version=rule.rule_version,
            fact_path=rule.fact_path,
            value_type=CaseFactValueType.BOOLEAN,
            fact_roles=(CaseFactRole.REQUIREMENT,),
        ),
    )
    fake_entry = SimpleNamespace(
        executable_rule_pack=SimpleNamespace(entries=(SimpleNamespace(rule=rule),))
    )
    with pytest.raises(GovernedEvaluationUnavailableError):
        GovernedEvaluationService._form_fields(fake_entry, catalog)


def test_form_deduplicates_a_coherent_shared_fact_deterministically(governed_registry) -> None:
    rule = governed_registry.entries[0].executable_rule_pack.entries[0].rule
    expected = rule.expected[0] if isinstance(rule.expected, tuple) else rule.expected
    assert expected is not None
    catalog = tuple(
        ExpectedCaseFact(
            rule_id=rule_id,
            rule_version=rule.rule_version,
            fact_path=rule.fact_path,
            value_type=CaseFactValueType(expected.type),
            fact_roles=(CaseFactRole.REQUIREMENT,),
        )
        for rule_id in (rule.id, f"{rule.id}.OTHER")
    )
    fake_entry = SimpleNamespace(
        executable_rule_pack=SimpleNamespace(
            entries=(SimpleNamespace(rule=rule), SimpleNamespace(rule=rule))
        )
    )
    fields = GovernedEvaluationService._form_fields(fake_entry, catalog)
    assert len(fields) == 1
    assert len(fields[0].bindings) == 1


def test_exists_operator_fails_closed_when_value_type_is_not_governed(
    governed_registry,
) -> None:
    base = governed_registry.entries[0].executable_rule_pack.entries[0].rule
    exists_rule = base.model_copy(update={"operator": Operator.EXISTS, "expected": None})
    with pytest.raises(ValueError, match="does not determine a fact value type"):
        _fact_catalog_entries(exists_rule)


@pytest.mark.parametrize(
    ("organization_role", "workspace_role", "allowed"),
    [
        (OrganizationRole.OWNER, None, True),
        (OrganizationRole.ADMIN, None, True),
        (OrganizationRole.MEMBER, WorkspaceRole.MANAGER, True),
        (OrganizationRole.MEMBER, WorkspaceRole.CONTRIBUTOR, True),
        (OrganizationRole.MEMBER, WorkspaceRole.VIEWER, False),
    ],
)
def test_rbac_matrix(governed_registry, organization_role, workspace_role, allowed) -> None:
    tx = _transaction(organization_role, workspace_role)
    service = _service(tx, governed_registry)
    if allowed:
        service.get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)
        tx.commit.assert_called_once_with()
    else:
        with pytest.raises(GovernedEvaluationAuthorizationDeniedError):
            service.get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)
        tx.rollback.assert_called_once_with()
        tx.commit.assert_not_called()
    tx.close.assert_called_once_with()


def test_evaluation_builds_deterministic_server_owned_snapshot(governed_registry) -> None:
    first_tx = _transaction()
    second_tx = _transaction()
    first = _service(first_tx, governed_registry).evaluate(
        ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ()
    )
    second = _service(second_tx, governed_registry).evaluate(
        ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ()
    )

    assert first.snapshot == second.snapshot
    assert first.snapshot.case_snapshot_sha256 == second.snapshot.case_snapshot_sha256
    assert first.snapshot.case_id == str(DOSSIER)
    assert first.snapshot.prepared_by == str(USER)
    assert first.snapshot.missing_fact_paths
    assert first.outcome.evaluation is not None
    assert all(
        observation.evidence.locator is None
        for fact in first.snapshot.facts.facts
        for observation in fact.observations
    )
    first_tx.locked_documents.assert_called_once_with(ORG, WORKSPACE, PROJECT, DOSSIER)
    first_tx.commit.assert_called_once_with()


def test_internal_fact_set_fixes_canonical_locator_to_none(governed_registry) -> None:
    entry = governed_registry.entries[0]
    rule = entry.executable_rule_pack.entries[0].rule
    value = rule.expected[0] if isinstance(rule.expected, tuple) else rule.expected
    assert value is not None
    tx = _transaction()
    result = _service(tx, governed_registry).evaluate(
        ACTOR,
        ORG,
        WORKSPACE,
        PROJECT,
        DOSSIER,
        (FactSubmission(rule.fact_path, value),),
    )
    observation = result.snapshot.facts.facts[0].observations[0]
    assert observation.evidence.locator is None


def test_duplicate_unknown_and_type_mismatched_facts_fail_after_scope_revalidation(
    governed_registry,
) -> None:
    entry = governed_registry.entries[0]
    rule = entry.executable_rule_pack.entries[0].rule
    fact_id = rule.fact_path
    expected = rule.expected[0] if isinstance(rule.expected, tuple) else rule.expected
    wrong_type = (
        StringValue(type="string", value="wrong-type")
        if isinstance(expected, BooleanValue)
        else BooleanValue(type="boolean", value=True)
    )
    invalid_inputs = (
        (
            FactSubmission(fact_id, BooleanValue(type="boolean", value=True)),
            FactSubmission(fact_id, BooleanValue(type="boolean", value=False)),
        ),
        (FactSubmission("unknown.fact", BooleanValue(type="boolean", value=True)),),
        (FactSubmission(fact_id, wrong_type),),
    )
    for facts in invalid_inputs:
        tx = _transaction()
        with pytest.raises(GovernedEvaluationValidationError):
            _service(tx, governed_registry).evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, facts)
        tx.principal_is_active.assert_called_once_with(USER, SESSION, NOW, lock=True)
        tx.rollback.assert_called_once_with()
        tx.commit.assert_not_called()


def test_evidence_mode_is_enforced_at_the_command_boundary() -> None:
    fact_id = "applicant.example"
    value = BooleanValue(type="boolean", value=True)
    catalog = (
        ExpectedCaseFact(
            rule_id="rule", rule_version="1.0.0", fact_path=fact_id,
            value_type=CaseFactValueType.BOOLEAN, fact_roles=(CaseFactRole.REQUIREMENT,),
        ),
    )
    document_pair = EvidenceRequirement(SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED)
    document_evidence = EvidenceSubmission(UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"), 1)
    required = {fact_id: (EvidenceMode.REQUIRED, (document_pair,))}
    optional = {fact_id: (EvidenceMode.OPTIONAL, (document_pair,))}
    forbidden = {fact_id: (EvidenceMode.FORBIDDEN, ())}

    with pytest.raises(GovernedEvaluationValidationError):
        GovernedEvaluationService._facts((FactSubmission(fact_id, value),), catalog, required)
    assert GovernedEvaluationService._facts(
        (FactSubmission(fact_id, value, document_evidence),), catalog, required
    )
    assert GovernedEvaluationService._facts((FactSubmission(fact_id, value),), catalog, optional)
    assert GovernedEvaluationService._facts(
        (FactSubmission(fact_id, value, document_evidence),), catalog, optional
    )
    assert GovernedEvaluationService._facts((FactSubmission(fact_id, value),), catalog, forbidden)
    with pytest.raises(GovernedEvaluationValidationError):
        GovernedEvaluationService._facts(
            (FactSubmission(fact_id, value, document_evidence),), catalog, forbidden
        )


def test_cross_dossier_document_reference_is_rejected_and_rolled_back(
    governed_registry,
) -> None:
    tx = _transaction()
    entry = governed_registry.entries[0]
    rule = entry.executable_rule_pack.entries[0].rule
    value = rule.expected[0] if isinstance(rule.expected, tuple) else rule.expected
    assert value is not None
    facts = (
        FactSubmission(
            rule.fact_path,
            value,
            EvidenceSubmission(
                document_id=UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"),
                page=1,
            ),
        ),
    )

    with pytest.raises(GovernedEvaluationValidationError):
        _service(tx, governed_registry).evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, facts)
    tx.rollback.assert_called_once_with()
    tx.commit.assert_not_called()


def test_uuid_subclass_is_rejected_at_the_service_boundary(governed_registry) -> None:
    class HostileUuid(UUID):
        pass

    entry = governed_registry.entries[0]
    rule = entry.executable_rule_pack.entries[0].rule
    value = rule.expected[0] if isinstance(rule.expected, tuple) else rule.expected
    assert value is not None
    facts = (
        FactSubmission(
            rule.fact_path,
            value,
            EvidenceSubmission(
                document_id=HostileUuid("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"),
                page=1,
            ),
        ),
    )
    tx = _transaction()
    with pytest.raises(GovernedEvaluationValidationError):
        _service(tx, governed_registry).evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, facts)
    tx.rollback.assert_called_once_with()
    tx.locked_documents.assert_not_called()


@pytest.mark.parametrize(
    ("position", "selectable"),
    [
        ("before", False),
        ("registry-001-2026-08-24", False),
        ("from", True),
        ("inside", True),
        ("to", True),
        ("after", False),
    ],
)
def test_get_and_post_share_exact_pack_effective_period(
    governed_registry, monkeypatch, position, selectable
) -> None:
    entry = governed_registry.entries[0]
    effective_from = date(2026, 10, 22)
    effective_to = date(2026, 12, 15)
    fake_pack = SimpleNamespace(
        entries=tuple(
            SimpleNamespace(
                rule=item.rule.model_copy(
                    update={
                        "effective_from": effective_from,
                        "effective_to": effective_to,
                    }
                )
            )
            for item in entry.executable_rule_pack.entries
        )
    )
    entry_values = {name: getattr(entry, name) for name in type(entry).model_fields}
    entry_values.update(
        executable_rule_pack=fake_pack,
        active_from=effective_from - timedelta(days=366),
        active_to=effective_to + timedelta(days=366),
    )
    fake_entry = SimpleNamespace(**entry_values)
    fake_registry = SimpleNamespace(entries=(fake_entry,))
    catalog = executable_fact_catalog(entry.executable_rule_pack)
    nominal = _service(_transaction(), governed_registry).evaluate(
        ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ()
    )
    monkeypatch.setattr(
        governed_service_module,
        "resolve_executable_rule_pack_v1",
        lambda _registry, _request: SimpleNamespace(
            status=ResolutionStatusV1.RESOLVED,
            executable_rule_pack=fake_pack,
        ),
    )
    monkeypatch.setattr(
        governed_service_module,
        "executable_fact_catalog",
        lambda _pack: catalog,
    )
    monkeypatch.setattr(
        governed_service_module,
        "execute_governed_pre_eligibility_workflow",
        lambda _snapshot, _registry: nominal.outcome,
    )
    selected_date = {
        "before": effective_from - timedelta(days=1),
        "registry-001-2026-08-24": date(2026, 8, 24),
        "from": effective_from,
        "inside": effective_from + timedelta(days=1),
        "to": effective_to,
        "after": effective_to + timedelta(days=1),
    }[position]

    def clock() -> datetime:
        return datetime.combine(selected_date, datetime.min.time(), tzinfo=UTC)

    for operation in ("get", "post"):
        tx = _transaction()
        service = GovernedEvaluationService(
            lambda transaction=tx: transaction,
            lambda: governed_registry,
            clock=clock,
        )
        service._registry = lambda: fake_registry
        service._snapshot = lambda *_args: nominal.snapshot
        if selectable:
            if operation == "get":
                service.get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)
            else:
                service.evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ())
            tx.commit.assert_called_once_with()
        else:
            with pytest.raises(GovernedEvaluationConflictError):
                if operation == "get":
                    service.get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)
                else:
                    service.evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ())
            tx.rollback.assert_called_once_with()


def test_registry_outside_activation_interval_is_sanitized(governed_registry) -> None:
    tx = _transaction()
    service = GovernedEvaluationService(
        lambda: tx,
        lambda: governed_registry,
        clock=lambda: datetime(2030, 1, 1, tzinfo=UTC),
    )
    with pytest.raises(
        GovernedEvaluationUnavailableError, match="^governed registry is unavailable$"
    ) as captured:
        service.get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)
    assert "governed-registry" not in repr(captured.value)
    tx.principal_is_active.assert_called_once_with(
        USER, SESSION, datetime(2030, 1, 1, tzinfo=UTC), lock=True
    )
    tx.rollback.assert_called_once_with()


def test_authoritative_registry_001_is_temporally_consistent_for_get_and_post() -> None:
    configured = os.environ.get("AFOS_TEST_AUTHORITATIVE_REGISTRY_ROOT")
    if configured is None:
        pytest.skip("AFOS_TEST_AUTHORITATIVE_REGISTRY_ROOT is not configured")
    root = Path(configured)
    repository_root = Path(__file__).resolve().parents[3]
    request = RegistryBootstrapRequest(
        approval_directory=root / "approval-001",
        release_directory=root / "release-001",
        registry_directory=root / "registry-001",
        rule_pack_directory=(
            repository_root / "rule-packs" / "it" / "piemonte" / "voucher-digitalizzazione-pmi-2026"
        ),
        output_path=None,
    )
    bootstrapped, encoded = build_authoritative_registry_snapshot(request)
    loaded = load_governed_release_registry_json_file(
        root / "registry-001" / "05-registry-snapshot.json"
    )
    assert loaded == bootstrapped
    assert encoded == (root / "registry-001" / "05-registry-snapshot.json").read_bytes()
    entry = loaded.entries[0]
    assert (
        loaded.registry_id,
        loaded.registry_sha256,
        entry.registry_entry_id,
        entry.registry_entry_sha256,
        entry.executable_rule_pack_sha256,
        entry.active_from.isoformat(),
        entry.active_to.isoformat(),
    ) == (
        EXPECTED_REGISTRY_ID,
        EXPECTED_REGISTRY_SHA256,
        EXPECTED_REGISTRY_ENTRY_ID,
        EXPECTED_REGISTRY_ENTRY_SHA256,
        EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        EXPECTED_ACTIVE_FROM,
        EXPECTED_ACTIVE_TO,
    )

    failures = []
    for operation in ("get", "post"):
        tx = _transaction()
        service = GovernedEvaluationService(
            lambda transaction=tx: transaction,
            lambda: loaded,
            clock=lambda: datetime(2026, 8, 24, 12, 0, tzinfo=UTC),
        )
        with pytest.raises(GovernedEvaluationConflictError) as captured:
            if operation == "get":
                service.get_form(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER)
            else:
                service.evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ())
        failures.append((type(captured.value), str(captured.value)))
        tx.rollback.assert_called_once_with()
        tx.commit.assert_not_called()
        tx.close.assert_called_once_with()
    assert failures == [
        (GovernedEvaluationConflictError, "resource conflict"),
        (GovernedEvaluationConflictError, "resource conflict"),
    ]
