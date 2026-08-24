from __future__ import annotations

import hmac
from collections.abc import Iterable
from datetime import date

from app.models.case_intake import (
    CASE_INTAKE_CONTRACT_VERSION,
    CASE_PREPARATION_MESSAGES,
    MAX_CASE_DOCUMENTS,
    MAX_CASE_EVIDENCE_IDS,
    MAX_CASE_FACT_PATHS,
    MAX_CASE_OBSERVATIONS,
    CaseFactRole,
    CaseFactValueType,
    CasePreparationFinding,
    CasePreparationReasonCode,
    CasePreparationStatus,
    ExpectedCaseFact,
    PreEligibilityCaseIntakeV0,
    PreEligibilityCasePreparationOutcome,
    PreEligibilityCaseSnapshot,
)
from app.models.release_governance import ExecutableRulePackV1
from app.models.rule_packs import (
    CompiledEditorialRule,
    DraftRulePackValidation,
    InterpretationSourceRef,
    IssueCode,
    IssueSeverity,
)
from app.models.rules import (
    BindingLevel,
    EvaluationContext,
    Fact,
    FactSet,
    LifecycleStatus,
    NormativeReference,
    Observation,
    Operator,
    PredicateApplicability,
    Rule,
)
from app.rule_packs.canonical import (
    editorial_rule_projection,
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from app.rule_packs.case_intake_hashes import (
    case_snapshot_record_sha256,
    document_catalog_sha256,
)
from app.rule_packs.runtime_evaluation_hashes import fact_set_sha256

_DRAFT_WARNING_ALLOWLIST = frozenset(
    {
        IssueCode.PUBLICATION_GATE_NOT_EVALUATED,
        IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED,
        IssueCode.INTERPRETATION_NOT_APPROVED,
    }
)


def prepare_pre_eligibility_case(
    draft_validation: DraftRulePackValidation,
    intake: PreEligibilityCaseIntakeV0,
) -> PreEligibilityCasePreparationOutcome:
    """Prepare an immutable case snapshot without evaluating any rule."""
    try:
        if type(draft_validation) is not DraftRulePackValidation:
            raise TypeError("unsupported draft validation instance")
        draft = DraftRulePackValidation.model_validate_json(draft_validation.model_dump_json())
        if type(intake) is not PreEligibilityCaseIntakeV0:
            raise TypeError("unsupported case intake instance")
        case = PreEligibilityCaseIntakeV0.model_validate_json(intake.model_dump_json())
    except Exception:
        return _blocked(CasePreparationReasonCode.INPUT_REVALIDATION_FAILED)

    findings: set[CasePreparationReasonCode] = set()
    catalog = _validate_draft_binding(draft, case, findings)
    _validate_limits(case, findings)
    _validate_temporality(draft, case, findings)
    _validate_case_content(case, catalog, findings)
    if findings:
        return _blocked(*findings)

    return _build_snapshot(
        case,
        catalog,
        measure_id=draft.manifest.measure_id,
        measure_version=draft.manifest.measure_version,
        effective_from=draft.manifest.effective_from,
        effective_to=draft.manifest.effective_to,
    )


def prepare_pre_eligibility_case_from_executable_pack(
    executable_pack: ExecutableRulePackV1,
    intake: PreEligibilityCaseIntakeV0,
) -> PreEligibilityCasePreparationOutcome:
    """Prepare through the canonical snapshot path from an authorized executable pack."""
    try:
        if type(executable_pack) is not ExecutableRulePackV1:
            raise TypeError("unsupported executable pack instance")
        pack = ExecutableRulePackV1.model_validate_json(executable_pack.model_dump_json())
        if type(intake) is not PreEligibilityCaseIntakeV0:
            raise TypeError("unsupported case intake instance")
        case = PreEligibilityCaseIntakeV0.model_validate_json(intake.model_dump_json())
    except Exception:
        return _blocked(CasePreparationReasonCode.INPUT_REVALIDATION_FAILED)

    findings: set[CasePreparationReasonCode] = set()
    if (case.pack_id, case.pack_version, case.pack_semantic_sha256) != (
        pack.pack_id,
        pack.pack_version,
        pack.draft_pack_semantic_sha256,
    ) or not pack.entries:
        findings.add(CasePreparationReasonCode.PACK_IDENTITY_MISMATCH)
    try:
        catalog = executable_fact_catalog(pack)
        periods = {(entry.rule.effective_from, entry.rule.effective_to) for entry in pack.entries}
        if len(periods) != 1 or not catalog:
            raise ValueError("executable fact catalog is incoherent")
        effective_from, effective_to = periods.pop()
    except Exception:
        findings.add(CasePreparationReasonCode.RULE_CATALOG_INVALID)
        catalog, effective_from, effective_to = (), None, None
    _validate_limits(case, findings)
    if effective_from is not None:
        _validate_case_temporality(case, effective_from, effective_to, findings)
    _validate_case_content(case, catalog, findings)
    if findings:
        return _blocked(*findings)
    return _build_snapshot(
        case,
        catalog,
        measure_id=pack.measure_id,
        measure_version=pack.measure_version,
        effective_from=effective_from,
        effective_to=effective_to,
    )


def executable_fact_catalog(
    executable_pack: ExecutableRulePackV1,
) -> tuple[ExpectedCaseFact, ...]:
    """Derive the canonical expected fact catalog from one executable pack."""
    if type(executable_pack) is not ExecutableRulePackV1:
        raise TypeError("unsupported executable pack instance")
    catalog = tuple(
        sorted(
            (
                binding
                for entry in executable_pack.entries
                for binding in _fact_catalog_entries(entry.rule)
            ),
            key=lambda item: (item.rule_id, item.rule_version, item.fact_path),
        )
    )
    types_by_path: dict[str, set[CaseFactValueType]] = {}
    for item in catalog:
        types_by_path.setdefault(item.fact_path, set()).add(item.value_type)
    if not catalog or any(len(value_types) != 1 for value_types in types_by_path.values()):
        raise ValueError("executable fact catalog is incoherent")
    return catalog


def _build_snapshot(
    case: PreEligibilityCaseIntakeV0,
    catalog: tuple[ExpectedCaseFact, ...],
    *,
    measure_id: str,
    measure_version: str,
    effective_from: date,
    effective_to: date | None,
) -> PreEligibilityCasePreparationOutcome:
    try:
        documents = tuple(
            sorted(case.documents, key=lambda item: (item.document_id, item.document_version))
        )
        facts = FactSet(
            facts=tuple(
                Fact(
                    path=item.path,
                    observations=tuple(
                        Observation(
                            value=observation.value,
                            evidence=observation.evidence,
                            observed_at=observation.observed_at,
                            effective_date=observation.effective_date,
                            observation_version=observation.observation_version,
                        )
                        for observation in sorted(
                            item.observations,
                            key=lambda value: value.evidence.evidence_id,
                        )
                    ),
                )
                for item in sorted(case.facts, key=lambda value: value.path)
            )
        )
        present = tuple(fact.path for fact in facts.facts)
        expected_paths = tuple(sorted({item.fact_path for item in catalog}))
        values = {
            "schema_version": "afos.pre-eligibility-case-snapshot/v0",
            "contract_version": CASE_INTAKE_CONTRACT_VERSION,
            "case_id": case.case_id,
            "applicant_id": case.applicant_id,
            "project_id": case.project_id,
            "measure_id": measure_id,
            "measure_version": measure_version,
            "pack_id": case.pack_id,
            "pack_version": case.pack_version,
            "pack_semantic_sha256": case.pack_semantic_sha256,
            "pack_effective_from": effective_from,
            "pack_effective_to": effective_to,
            "as_of": case.as_of,
            "prepared_at": case.prepared_at,
            "prepared_by": case.prepared_by,
            "document_catalog": documents,
            "facts": facts,
            "evaluation_context": EvaluationContext(evaluation_id=case.case_id, as_of=case.as_of),
            "expected_fact_catalog": catalog,
            "present_fact_paths": present,
            "missing_fact_paths": tuple(
                path for path in expected_paths if path not in set(present)
            ),
            "document_catalog_sha256": document_catalog_sha256(documents),
            "fact_set_sha256": fact_set_sha256(facts),
        }
        snapshot = PreEligibilityCaseSnapshot(
            **values, case_snapshot_sha256=case_snapshot_record_sha256(**values)
        )
        snapshot = PreEligibilityCaseSnapshot.model_validate_json(snapshot.model_dump_json())
    except Exception:
        return _blocked(CasePreparationReasonCode.SNAPSHOT_CONSTRUCTION_FAILED)
    return PreEligibilityCasePreparationOutcome(
        status=CasePreparationStatus.READY, snapshot=snapshot, blocking_findings=()
    )


def _validate_draft_binding(
    draft: DraftRulePackValidation,
    case: PreEligibilityCaseIntakeV0,
    findings: set[CasePreparationReasonCode],
) -> tuple[ExpectedCaseFact, ...]:
    report = draft.report
    manifest = draft.manifest
    if (
        not report.is_structurally_valid
        or report.error_count != 0
        or manifest is None
        or report.pack_semantic_sha256 is None
        or not draft.compiled_rules
        or any(
            issue.severity is not IssueSeverity.WARNING
            or issue.issue_code not in _DRAFT_WARNING_ALLOWLIST
            for issue in report.issues
        )
    ):
        findings.add(CasePreparationReasonCode.DRAFT_VALIDATION_MISMATCH)
        return ()
    if not _draft_warnings_match(draft):
        findings.add(CasePreparationReasonCode.DRAFT_VALIDATION_MISMATCH)
    if (
        report.pack_id != manifest.pack_id
        or report.pack_version != manifest.pack_version
        or case.pack_id != manifest.pack_id
        or case.pack_version != manifest.pack_version
    ):
        findings.add(CasePreparationReasonCode.PACK_IDENTITY_MISMATCH)
    try:
        recalculated = semantic_sha256(pack_projection(manifest, draft.compiled_rules))
    except Exception:
        findings.add(CasePreparationReasonCode.DRAFT_VALIDATION_MISMATCH)
        return ()
    if not hmac.compare_digest(
        recalculated, report.pack_semantic_sha256
    ) or not hmac.compare_digest(case.pack_semantic_sha256, report.pack_semantic_sha256):
        findings.add(CasePreparationReasonCode.PACK_HASH_MISMATCH)

    declarations = {
        (item.rule_id, item.rule_version, item.path, item.source_sha256)
        for item in manifest.rule_files
    }
    compiled_keys = {
        (
            item.rule.id,
            item.rule.rule_version,
            item.source_file,
            item.source_sha256,
        )
        for item in draft.compiled_rules
    }
    rule_ids = [item.rule.id for item in draft.compiled_rules]
    rule_versions = [(item.rule.id, item.rule.rule_version) for item in draft.compiled_rules]
    fact_paths = [item.rule.fact_path for item in draft.compiled_rules]
    digest_by_path = {item.source_file: item for item in report.artifact_digests}
    expected_artifact_paths = {
        "manifest.yaml",
        *(item.path for item in manifest.rule_files),
        *(item.path for item in manifest.test_vector_files),
    }
    manifest_digest = digest_by_path.get("manifest.yaml")
    source_keys = [(item.source_id, item.source_version) for item in manifest.normative_sources]
    interpretation_keys = [
        (item.interpretation_id, item.interpretation_version) for item in manifest.interpretations
    ]
    sources = set(source_keys)
    interpretations = {
        (item.interpretation_id, item.interpretation_version): item
        for item in manifest.interpretations
    }
    test_declarations = {item.path: item.source_sha256 for item in manifest.test_vector_files}
    invalid = (
        declarations != compiled_keys
        or len(declarations) != len(manifest.rule_files)
        or len(rule_ids) != len(set(rule_ids))
        or len(rule_versions) != len(set(rule_versions))
        or len(fact_paths) != len(set(fact_paths))
        or len(source_keys) != len(sources)
        or len(interpretation_keys) != len(interpretations)
        or len(test_declarations) != len(manifest.test_vector_files)
        or set(digest_by_path) != expected_artifact_paths
        or manifest.lifecycle_status is not LifecycleStatus.DRAFT
        or manifest.binding_level is not BindingLevel.UNVALIDATED
        or manifest_digest is None
        or manifest_digest.semantic_sha256 != semantic_sha256(manifest_projection(manifest))
    )
    for interpretation in manifest.interpretations:
        if any(
            (reference.source_id, reference.source_version) not in sources
            for reference in interpretation.source_refs
        ):
            invalid = True
    for path, source_sha256 in test_declarations.items():
        digest = digest_by_path.get(path)
        if (
            digest is None
            or digest.source_sha256 != source_sha256
            or digest.semantic_sha256 is not None
        ):
            invalid = True
    catalog: list[ExpectedCaseFact] = []
    for item in draft.compiled_rules:
        rule = item.rule
        interpretation = interpretations.get((item.interpretation_id, item.interpretation_version))
        try:
            entries = _rule_fact_catalog_entries(item)
            semantic = semantic_sha256(
                editorial_rule_projection(
                    rule=rule,
                    measure_id=item.measure_id,
                    interpretation_id=item.interpretation_id,
                    interpretation_version=item.interpretation_version,
                )
            )
        except Exception:
            invalid = True
            continue
        if (
            rule.lifecycle_status is not LifecycleStatus.DRAFT
            or rule.binding_level is not BindingLevel.UNVALIDATED
            or rule.is_executable
            or item.measure_id != manifest.measure_id
            or interpretation is None
            or not hmac.compare_digest(semantic, item.semantic_sha256)
            or item.source_file not in digest_by_path
            or digest_by_path[item.source_file].source_sha256 != item.source_sha256
            or digest_by_path[item.source_file].semantic_sha256 != item.semantic_sha256
            or rule.effective_from != manifest.effective_from
            or rule.effective_to != manifest.effective_to
        ):
            invalid = True
        if interpretation is not None and not _rule_source_chain_matches(
            rule.normative_references, interpretation.source_refs, sources
        ):
            invalid = True
        catalog.extend(entries)
    types_by_path: dict[str, set[CaseFactValueType]] = {}
    for entry in catalog:
        types_by_path.setdefault(entry.fact_path, set()).add(entry.value_type)
    if any(len(value_types) != 1 for value_types in types_by_path.values()):
        invalid = True
    if invalid or not catalog:
        findings.add(CasePreparationReasonCode.RULE_CATALOG_INVALID)
        return ()
    return tuple(
        sorted(catalog, key=lambda item: (item.rule_id, item.rule_version, item.fact_path))
    )


def _rule_source_chain_matches(
    normative_references: tuple[NormativeReference, ...],
    interpretation_references: tuple[InterpretationSourceRef, ...],
    sources: set[tuple[str, str]],
) -> bool:
    rule_keys = tuple(
        (reference.source_id, reference.source_version, reference.locator)
        for reference in normative_references
    )
    interpretation_keys = {
        (reference.source_id, reference.source_version, reference.locator)
        for reference in interpretation_references
    }
    return (
        bool(rule_keys)
        and bool(interpretation_keys)
        and len(rule_keys) == len(set(rule_keys))
        and all(
            (source_id, source_version) in sources for source_id, source_version, _ in rule_keys
        )
        and all(key in interpretation_keys for key in rule_keys)
    )


def _rule_fact_catalog_entries(
    item: CompiledEditorialRule,
) -> tuple[ExpectedCaseFact, ...]:
    return _fact_catalog_entries(item.rule)


def _fact_catalog_entries(rule: Rule) -> tuple[ExpectedCaseFact, ...]:
    requirement_type = _required_value_type(rule.operator, rule.expected)
    bindings: dict[str, tuple[CaseFactValueType, set[CaseFactRole]]] = {
        rule.fact_path: (requirement_type, {CaseFactRole.REQUIREMENT})
    }
    if isinstance(rule.applicability, PredicateApplicability):
        applicability_type = _required_value_type(
            rule.applicability.operator, rule.applicability.expected
        )
        existing = bindings.get(rule.applicability.fact_path)
        if existing is not None:
            if existing[0] is not applicability_type:
                raise ValueError("fact path has conflicting rule and applicability types")
            existing[1].add(CaseFactRole.APPLICABILITY)
        else:
            bindings[rule.applicability.fact_path] = (
                applicability_type,
                {CaseFactRole.APPLICABILITY},
            )
    return tuple(
        ExpectedCaseFact(
            rule_id=rule.id,
            rule_version=rule.rule_version,
            fact_path=path,
            value_type=value_type,
            fact_roles=tuple(sorted(roles, key=lambda role: role.value)),
        )
        for path, (value_type, roles) in sorted(bindings.items())
    )


def _draft_warnings_match(draft: DraftRulePackValidation) -> bool:
    manifest = draft.manifest
    if manifest is None:
        return False
    expected = {
        (
            IssueCode.PUBLICATION_GATE_NOT_EVALUATED,
            "manifest.yaml",
            "",
            "publication gate is not evaluated by the draft boundary",
            None,
        )
    }
    if manifest.test_vector_files:
        expected.add(
            (
                IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED,
                "manifest.yaml",
                "/test_vector_files",
                "test vector content is not evaluated by the draft boundary",
                None,
            )
        )
    interpretation_status = {
        (item.interpretation_id, item.interpretation_version): item.status
        for item in manifest.interpretations
    }
    expected.update(
        (
            IssueCode.INTERPRETATION_NOT_APPROVED,
            item.source_file,
            "/interpretation_id",
            "draft rule references an interpretation that is not approved",
            item.rule.id,
        )
        for item in draft.compiled_rules
        if interpretation_status.get((item.interpretation_id, item.interpretation_version))
        is not LifecycleStatus.APPROVED
    )
    actual = tuple(
        (
            issue.issue_code,
            issue.source_file,
            issue.field_path,
            issue.message,
            issue.rule_id,
        )
        for issue in draft.report.issues
    )
    return len(actual) == len(expected) and set(actual) == expected


def _required_value_type(operator: Operator, expected: object) -> CaseFactValueType:
    if operator is Operator.EXISTS:
        raise ValueError("exists does not determine a fact value type")
    values = expected if isinstance(expected, tuple) else (expected,)
    types = {getattr(value, "type", None) for value in values}
    if len(types) != 1 or None in types:
        raise ValueError("rule does not declare one required fact value type")
    return CaseFactValueType(types.pop())


def _validate_limits(
    case: PreEligibilityCaseIntakeV0,
    findings: set[CasePreparationReasonCode],
) -> None:
    observation_count = sum(len(item.observations) for item in case.facts)
    if (
        len(case.facts) > MAX_CASE_FACT_PATHS
        or observation_count > MAX_CASE_OBSERVATIONS
        or observation_count > MAX_CASE_EVIDENCE_IDS
        or len(case.documents) > MAX_CASE_DOCUMENTS
    ):
        findings.add(CasePreparationReasonCode.INPUT_LIMIT_EXCEEDED)


def _validate_temporality(
    draft: DraftRulePackValidation,
    case: PreEligibilityCaseIntakeV0,
    findings: set[CasePreparationReasonCode],
) -> None:
    manifest = draft.manifest
    if manifest is None:
        return
    if manifest.effective_from is None:
        findings.add(CasePreparationReasonCode.TEMPORAL_INCONSISTENCY)
        return
    _validate_case_temporality(case, manifest.effective_from, manifest.effective_to, findings)


def _validate_case_temporality(
    case: PreEligibilityCaseIntakeV0,
    effective_from: date,
    effective_to: date | None,
    findings: set[CasePreparationReasonCode],
) -> None:
    if (
        case.as_of < effective_from
        or (effective_to is not None and case.as_of > effective_to)
        or any(document.received_at > case.prepared_datetime for document in case.documents)
        or any(
            observation.observed_at > case.prepared_datetime
            or (observation.effective_date is not None and observation.effective_date > case.as_of)
            for fact in case.facts
            for observation in fact.observations
        )
    ):
        findings.add(CasePreparationReasonCode.TEMPORAL_INCONSISTENCY)


def _validate_case_content(
    case: PreEligibilityCaseIntakeV0,
    catalog: tuple[ExpectedCaseFact, ...],
    findings: set[CasePreparationReasonCode],
) -> None:
    catalog_types = {item.fact_path: item.value_type.value for item in catalog}
    paths = [item.path for item in case.facts]
    if len(paths) != len(set(paths)):
        findings.add(CasePreparationReasonCode.RULE_CATALOG_INVALID)
    if any(path not in catalog_types for path in paths):
        findings.add(CasePreparationReasonCode.UNKNOWN_FACT_PATH)
    if any(
        observation.value.type != catalog_types.get(fact.path)
        for fact in case.facts
        for observation in fact.observations
    ):
        findings.add(CasePreparationReasonCode.FACT_VALUE_TYPE_MISMATCH)

    evidence_ids = [
        observation.evidence.evidence_id for fact in case.facts for observation in fact.observations
    ]
    if len(evidence_ids) != len(set(evidence_ids)):
        findings.add(CasePreparationReasonCode.DUPLICATE_EVIDENCE_ID)

    document_keys = [(item.document_id, item.document_version) for item in case.documents]
    document_ids = [item.document_id for item in case.documents]
    if len(document_keys) != len(set(document_keys)) or len(document_ids) != len(set(document_ids)):
        findings.add(CasePreparationReasonCode.DOCUMENT_CATALOG_INVALID)
    versions_by_id = {item.document_id: item.document_version for item in case.documents}
    for evidence in _evidence(case):
        if evidence.document_id is None:
            continue
        if evidence.document_id not in versions_by_id:
            findings.add(CasePreparationReasonCode.DOCUMENT_REFERENCE_NOT_FOUND)
        elif versions_by_id[evidence.document_id] != evidence.document_version:
            findings.add(CasePreparationReasonCode.DOCUMENT_VERSION_MISMATCH)


def _evidence(case: PreEligibilityCaseIntakeV0) -> Iterable[object]:
    return (observation.evidence for fact in case.facts for observation in fact.observations)


def _blocked(
    *codes: CasePreparationReasonCode,
) -> PreEligibilityCasePreparationOutcome:
    findings = tuple(
        CasePreparationFinding(reason_code=code, message=CASE_PREPARATION_MESSAGES[code])
        for code in sorted(set(codes), key=lambda value: value.value)
    )
    return PreEligibilityCasePreparationOutcome(
        status=CasePreparationStatus.BLOCKED,
        snapshot=None,
        blocking_findings=findings,
    )
