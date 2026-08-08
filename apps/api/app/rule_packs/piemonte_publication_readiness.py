from __future__ import annotations

import hashlib
import hmac
from collections import Counter, defaultdict
from enum import StrEnum
from typing import NoReturn

from afos_api.rule_packs.candidate import prepare_candidate
from afos_api.rule_packs.candidate_models import (
    CandidatePreparationOutcome,
    CandidatePreparationStatus,
)
from afos_api.rule_packs.canonical import (
    editorial_rule_projection,
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from afos_api.rule_packs.loader import LoadedEditorialDocument, parse_editorial_yaml
from afos_api.rule_packs.models import (
    DraftRulePackManifest,
    DraftRulePackValidation,
    EditorialRule,
    IssueSeverity,
)
from afos_api.rule_packs.publication_policy import evaluate_publication_policy
from afos_api.rule_packs.publication_policy_hashes import (
    publication_policy_record_sha256,
)
from afos_api.rule_packs.publication_policy_models import (
    CANDIDATE_CONTRACT_VERSION,
    RULE_ENGINE_CONTRACT_VERSION,
    RUNNER_CONTRACT_VERSION,
    PublicationPolicyDecision,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
)
from afos_api.rule_packs.publication_readiness_hashes import (
    draft_artifact_source_catalog_sha256,
    publication_readiness_bundle_record_sha256,
)
from afos_api.rule_packs.publication_readiness_models import (
    FINDING_MESSAGES,
    DraftWarningSummary,
    InterpretationReviewCatalogEntry,
    PublicationReadinessBundleV0,
    PublicationReadinessFinding,
    PublicationReadinessOutcome,
    PublicationReadinessStatus,
    ReadinessFindingCode,
    ReadinessWarningCode,
    SourceReferenceCatalogEntry,
    required_human_review_checklist,
)
from afos_api.rule_packs.runner import run_candidate_tests
from afos_api.rule_packs.runner_models import (
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReportStatus,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0
from afos_api.rules.models import LifecycleStatus, ReasonCode, RuleState

EXPECTED_PACK_ID = "IT.PIE.VDPMI2026"
EXPECTED_PACK_VERSION = "0.2.1"
EXPECTED_MEASURE_ID = "IT.PIE.VDPMI2026"
EXPECTED_MEASURE_VERSION = "V7_17.07.2026"
EXPECTED_RULE_COUNT = 12
EXPECTED_SUITE_COUNT = 12
EXPECTED_CASE_COUNT = 49
EXPECTED_DOCUMENT_COUNT = 25


class PublicationReadinessInputCode(StrEnum):
    INPUT_DRAFT_INCOHERENT = "INPUT_DRAFT_INCOHERENT"
    DRAFT_NOT_STRUCTURALLY_VALID = "DRAFT_NOT_STRUCTURALLY_VALID"
    PIEMONTE_SCOPE_MISMATCH = "PIEMONTE_SCOPE_MISMATCH"
    DOCUMENT_CATALOG_INCOHERENT = "DOCUMENT_CATALOG_INCOHERENT"
    TEST_SUITE_CATALOG_INCOHERENT = "TEST_SUITE_CATALOG_INCOHERENT"
    WARNING_CATALOG_UNSUPPORTED = "WARNING_CATALOG_UNSUPPORTED"


INPUT_MESSAGES = {
    PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT: (
        "draft validation input is not coherent"
    ),
    PublicationReadinessInputCode.DRAFT_NOT_STRUCTURALLY_VALID: (
        "draft validation is not structurally valid"
    ),
    PublicationReadinessInputCode.PIEMONTE_SCOPE_MISMATCH: (
        "draft identity does not match the Piemonte readiness scope"
    ),
    PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT: (
        "declared document catalog is not coherent"
    ),
    PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT: (
        "rule test suite catalog is not coherent"
    ),
    PublicationReadinessInputCode.WARNING_CATALOG_UNSUPPORTED: (
        "draft warning catalog is unsupported"
    ),
}


class PublicationReadinessInputError(ValueError):
    def __init__(self, code: PublicationReadinessInputCode) -> None:
        self.code = code
        self.safe_message = INPUT_MESSAGES[code]
        super().__init__(self.safe_message)


def build_piemonte_publication_policy() -> PublicationPolicyV0:
    values = {
        "schema_version": "afos.publication-policy/v0",
        "policy_id": "IT.PIE.VDPMI2026.PUBLICATION.READINESS",
        "policy_version": "0.1.0",
        "candidate_contract_version": CANDIDATE_CONTRACT_VERSION,
        "runner_contract_version": RUNNER_CONTRACT_VERSION,
        "rule_engine_contract_version": RULE_ENGINE_CONTRACT_VERSION,
        "require_test_report_passed": True,
        "minimum_direct_coverage_basis_points": 10_000,
        "minimum_execution_coverage_basis_points": 10_000,
        "minimum_direct_cases_per_rule": 4,
        "minimum_aggregate_case_count": 0,
        "required_direct_rule_states_per_rule": (
            RuleState.CONFLICT,
            RuleState.FAIL,
            RuleState.PASS,
            RuleState.UNKNOWN,
        ),
        "required_direct_reason_codes_per_rule": (
            ReasonCode.EVIDENCE_CONFLICT,
            ReasonCode.MISSING_FACT,
            ReasonCode.PREDICATE_NOT_SATISFIED,
            ReasonCode.PREDICATE_SATISFIED,
        ),
        "required_aggregate_states": (),
        "required_aggregate_reason_codes": (),
        "target_pack_id": EXPECTED_PACK_ID,
        "target_pack_version": EXPECTED_PACK_VERSION,
        "target_measure_id": EXPECTED_MEASURE_ID,
        "target_measure_version": EXPECTED_MEASURE_VERSION,
    }
    digest = publication_policy_record_sha256(**values)
    return PublicationPolicyV0(**values, policy_sha256=digest)  # type: ignore[arg-type]


def build_piemonte_publication_readiness(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    test_suites: tuple[EditorialRuleTestSuiteV0, ...],
    *,
    candidate_id: str,
    candidate_created_at: str,
    candidate_created_by: str,
    run_id: str,
    executed_at: str,
    executed_by: str,
    evaluation_id: str,
    evaluated_at: str,
    evaluated_by: str,
) -> PublicationReadinessOutcome:
    _preflight_inputs(draft_validation, documents, test_suites)
    try:
        draft = _revalidate_draft(draft_validation)
        manifest = draft.manifest
        if manifest is None:
            _raise_input(PublicationReadinessInputCode.DRAFT_NOT_STRUCTURALLY_VALID)
        validated_documents = _validate_documents(draft, documents)
        suites = _validate_suites(draft, validated_documents, test_suites)
        warning_summary = _warning_summary(draft)
        source_catalog = _source_catalog(draft)
        interpretation_catalog = _interpretation_catalog(draft)
        policy = build_piemonte_publication_policy()
    except PublicationReadinessInputError as error:
        _raise_input(error.code)
    except Exception:
        _raise_input(PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT)

    findings: set[ReadinessFindingCode] = set()
    if any(
        item.lifecycle_status is not LifecycleStatus.APPROVED
        or item.reviewed_by is None
        or item.decision_record_id is None
        or item.reviewed_by == item.authored_by
        for item in interpretation_catalog
    ):
        findings.add(ReadinessFindingCode.INTERPRETATION_APPROVAL_REQUIRED)

    candidate_sha256 = None
    test_report_sha256 = None
    test_report_passed = None
    policy_evaluation_sha256 = None
    publication_policy_satisfied = None
    official_metrics: tuple[int, int, int, int, int, int] | None = None

    try:
        supplied_candidate_outcome: object = prepare_candidate(
            draft,
            validated_documents,
            candidate_id=candidate_id,
            created_at=candidate_created_at,
            created_by=candidate_created_by,
        )
    except Exception:
        supplied_candidate_outcome = None
    candidate_outcome = _revalidate_candidate_outcome(supplied_candidate_outcome)
    candidate = None if candidate_outcome is None else candidate_outcome.candidate
    if (
        candidate_outcome is None
        or candidate_outcome.report.status is not CandidatePreparationStatus.READY
        or candidate is None
    ):
        findings.add(ReadinessFindingCode.CANDIDATE_PREPARATION_BLOCKED)
    else:
        candidate_sha256 = candidate.candidate_sha256
        try:
            supplied_run_outcome: object = run_candidate_tests(
                candidate,
                run_id=run_id,
                executed_at=executed_at,
                executed_by=executed_by,
            )
        except Exception:
            supplied_run_outcome = None
        run_outcome = _revalidate_test_run_outcome(supplied_run_outcome)
        report = None if run_outcome is None else run_outcome.test_report
        if (
            run_outcome is None
            or run_outcome.status is not TestRunOutcomeStatus.COMPLETED
            or report is None
        ):
            findings.add(ReadinessFindingCode.TEST_RUN_BLOCKED)
        else:
            test_report_sha256 = report.test_report_sha256
            test_report_passed = report.status is TestRunReportStatus.PASSED
            official_metrics = (
                report.total_case_count,
                report.passed_case_count,
                report.failed_case_count,
                0,
                report.coverage.summary.direct_coverage_basis_points,
                report.coverage.summary.execution_coverage_basis_points,
            )
            if not test_report_passed:
                findings.add(ReadinessFindingCode.TEST_REPORT_NOT_PASSED)
            try:
                supplied_policy_outcome: object = evaluate_publication_policy(
                    candidate,
                    report,
                    policy,
                    evaluation_id=evaluation_id,
                    evaluated_at=evaluated_at,
                    evaluated_by=evaluated_by,
                )
            except Exception:
                supplied_policy_outcome = None
            policy_outcome = _revalidate_policy_outcome(supplied_policy_outcome)
            evaluation = None if policy_outcome is None else policy_outcome.evaluation
            if (
                policy_outcome is None
                or policy_outcome.status is not PublicationPolicyOutcomeStatus.COMPLETED
                or evaluation is None
            ):
                findings.add(ReadinessFindingCode.PUBLICATION_POLICY_BLOCKED)
            else:
                policy_evaluation_sha256 = evaluation.policy_evaluation_sha256
                publication_policy_satisfied = (
                    evaluation.decision is PublicationPolicyDecision.SATISFIED
                )
                if not publication_policy_satisfied:
                    findings.add(ReadinessFindingCode.PUBLICATION_POLICY_NOT_SATISFIED)

    ready = (
        not findings
        and candidate_sha256 is not None
        and test_report_sha256 is not None
        and test_report_passed is True
        and policy_evaluation_sha256 is not None
        and publication_policy_satisfied is True
        and official_metrics == (49, 49, 0, 0, 10_000, 10_000)
    )
    if not ready and not findings:
        findings.add(ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET)
    status = (
        PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
        if ready
        else PublicationReadinessStatus.BLOCKED
    )

    document_by_path = {item.source_file: item for item in validated_documents}
    manifest_document = document_by_path["manifest.yaml"]
    values = {
        "schema_version": "afos.publication-readiness-bundle/v0",
        "contract_version": "afos.piemonte-publication-readiness/v0",
        "pack_id": manifest.pack_id,
        "pack_version": manifest.pack_version,
        "measure_id": manifest.measure_id,
        "measure_version": manifest.measure_version,
        "manifest_source_sha256": manifest_document.source_sha256,
        "draft_artifact_source_catalog_sha256": (
            draft_artifact_source_catalog_sha256(validated_documents)
        ),
        "draft_pack_semantic_sha256": draft.report.pack_semantic_sha256,
        "candidate_sha256": candidate_sha256,
        "test_report_sha256": test_report_sha256,
        "test_report_passed": test_report_passed,
        "policy_sha256": policy.policy_sha256,
        "policy_evaluation_sha256": policy_evaluation_sha256,
        "publication_policy_satisfied": publication_policy_satisfied,
        "declared_rule_count": len(draft.compiled_rules),
        "declared_suite_count": len(suites),
        "declared_case_count": sum(len(suite.cases) for suite in suites),
        "official_completed_case_count": None if official_metrics is None else official_metrics[0],
        "official_passed_case_count": None if official_metrics is None else official_metrics[1],
        "official_failed_case_count": None if official_metrics is None else official_metrics[2],
        "official_blocked_case_count": None if official_metrics is None else official_metrics[3],
        "official_direct_coverage_basis_points": (
            None if official_metrics is None else official_metrics[4]
        ),
        "official_execution_coverage_basis_points": (
            None if official_metrics is None else official_metrics[5]
        ),
        "warning_summary": warning_summary,
        "source_reference_catalog": source_catalog,
        "interpretation_review_catalog": interpretation_catalog,
        "human_review_checklist": required_human_review_checklist(),
        "status": status,
        "findings": _findings(findings),
    }
    digest = publication_readiness_bundle_record_sha256(**values)
    bundle = PublicationReadinessBundleV0(
        **values, readiness_bundle_sha256=digest  # type: ignore[arg-type]
    )
    bundle = PublicationReadinessBundleV0.model_validate_json(bundle.model_dump_json())
    return PublicationReadinessOutcome(bundle=bundle)


def _raise_input(code: PublicationReadinessInputCode) -> NoReturn:
    raise PublicationReadinessInputError(code) from None


def _preflight_inputs(
    draft_validation: object,
    documents: object,
    test_suites: object,
) -> None:
    if type(draft_validation) is not DraftRulePackValidation:
        _raise_input(PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT)
    if type(documents) is not tuple or len(documents) != EXPECTED_DOCUMENT_COUNT:
        _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
    if type(test_suites) is not tuple or len(test_suites) != EXPECTED_SUITE_COUNT:
        _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)


def _revalidate_draft(value: DraftRulePackValidation) -> DraftRulePackValidation:
    if type(value) is not DraftRulePackValidation:
        _raise_input(PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT)
    try:
        draft = DraftRulePackValidation.model_validate_json(value.model_dump_json())
    except Exception:
        _raise_input(PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT)
    if not draft.report.is_structurally_valid or draft.manifest is None:
        _raise_input(PublicationReadinessInputCode.DRAFT_NOT_STRUCTURALLY_VALID)
    manifest = draft.manifest
    if (
        len(manifest.rule_files),
        len(manifest.test_vector_files),
        len(manifest.interpretations),
        len(draft.compiled_rules),
        len(draft.report.artifact_digests),
    ) != (12, 12, 12, 12, 25):
        _raise_input(PublicationReadinessInputCode.DRAFT_NOT_STRUCTURALLY_VALID)
    if (
        manifest.pack_id,
        manifest.pack_version,
        manifest.measure_id,
        manifest.measure_version,
    ) != (
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
    ):
        _raise_input(PublicationReadinessInputCode.PIEMONTE_SCOPE_MISMATCH)
    if (
        draft.report.pack_id != manifest.pack_id
        or draft.report.pack_version != manifest.pack_version
        or draft.report.pack_semantic_sha256 is None
    ):
        _raise_input(PublicationReadinessInputCode.DRAFT_NOT_STRUCTURALLY_VALID)
    return draft


def _validate_documents(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
) -> tuple[LoadedEditorialDocument, ...]:
    if type(documents) is not tuple or len(documents) != EXPECTED_DOCUMENT_COUNT:
        _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
    try:
        if any(type(item) is not LoadedEditorialDocument for item in documents):
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
        manifest = draft.manifest
        if manifest is None:
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
        rule_declarations = {item.path: item for item in manifest.rule_files}
        test_declarations = {item.path: item for item in manifest.test_vector_files}
        expected_paths = {"manifest.yaml", *rule_declarations, *test_declarations}
        if len(expected_paths) != EXPECTED_DOCUMENT_COUNT:
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)

        document_map = {item.source_file: item for item in documents}
        artifact_map = {item.source_file: item for item in draft.report.artifact_digests}
        if (
            len(document_map) != len(documents)
            or len(artifact_map) != len(draft.report.artifact_digests)
            or set(document_map) != expected_paths
            or set(artifact_map) != expected_paths
        ):
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
        for path in sorted(expected_paths):
            document = document_map[path]
            artifact = artifact_map[path]
            actual = hashlib.sha256(document.content).hexdigest()
            if not (
                hmac.compare_digest(actual, document.source_sha256)
                and hmac.compare_digest(actual, artifact.source_sha256)
            ):
                _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)

        manifest_document = document_map["manifest.yaml"]
        parsed_manifest = DraftRulePackManifest.model_validate(
            parse_editorial_yaml(
                manifest_document.content,
                source_file="manifest.yaml",
            )
        )
        parsed_manifest = DraftRulePackManifest.model_validate_json(
            parsed_manifest.model_dump_json()
        )
        manifest_artifact = artifact_map["manifest.yaml"]
        manifest_semantic = semantic_sha256(manifest_projection(parsed_manifest))
        if (
            parsed_manifest != manifest
            or manifest_artifact.semantic_sha256 is None
            or not hmac.compare_digest(
                manifest_semantic, manifest_artifact.semantic_sha256
            )
        ):
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)

        compiled_by_path = {item.source_file: item for item in draft.compiled_rules}
        if len(compiled_by_path) != 12 or set(compiled_by_path) != set(rule_declarations):
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
        for path, declaration in sorted(rule_declarations.items()):
            document = document_map[path]
            artifact = artifact_map[path]
            compiled = compiled_by_path[path]
            parsed_rule = EditorialRule.model_validate(
                parse_editorial_yaml(document.content, source_file=path)
            )
            parsed_rule = EditorialRule.model_validate_json(parsed_rule.model_dump_json())
            recalculated_semantic = semantic_sha256(
                editorial_rule_projection(
                    rule=compiled.rule,
                    measure_id=compiled.measure_id,
                    interpretation_id=compiled.interpretation_id,
                    interpretation_version=compiled.interpretation_version,
                )
            )
            if not (
                declaration.rule_id == parsed_rule.id == compiled.rule.id
                and declaration.rule_version
                == parsed_rule.rule_version
                == compiled.rule.rule_version
                and parsed_rule.measure_id == compiled.measure_id == manifest.measure_id
                and parsed_rule.interpretation_id == compiled.interpretation_id
                and parsed_rule.interpretation_version == compiled.interpretation_version
                and parsed_rule.to_engine() == compiled.rule
                and hmac.compare_digest(declaration.source_sha256, document.source_sha256)
                and hmac.compare_digest(compiled.source_sha256, document.source_sha256)
                and hmac.compare_digest(recalculated_semantic, compiled.semantic_sha256)
                and artifact.semantic_sha256 is not None
                and hmac.compare_digest(recalculated_semantic, artifact.semantic_sha256)
            ):
                _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)

        for path, declaration in sorted(test_declarations.items()):
            if not hmac.compare_digest(
                declaration.source_sha256, document_map[path].source_sha256
            ):
                _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
        recalculated_pack = semantic_sha256(pack_projection(manifest, draft.compiled_rules))
        if not hmac.compare_digest(recalculated_pack, draft.report.pack_semantic_sha256):
            _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)
        return tuple(sorted(documents, key=lambda item: item.source_file))
    except PublicationReadinessInputError as error:
        _raise_input(error.code)
    except Exception:
        _raise_input(PublicationReadinessInputCode.DOCUMENT_CATALOG_INCOHERENT)


def _validate_suites(
    draft: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    supplied: tuple[EditorialRuleTestSuiteV0, ...],
) -> tuple[EditorialRuleTestSuiteV0, ...]:
    if type(supplied) is not tuple or len(supplied) != EXPECTED_SUITE_COUNT:
        _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)
    try:
        if any(type(item) is not EditorialRuleTestSuiteV0 for item in supplied):
            _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)
        validated_supplied = tuple(
            EditorialRuleTestSuiteV0.model_validate_json(item.model_dump_json())
            for item in supplied
        )
        manifest = draft.manifest
        if manifest is None:
            _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)
        document_map = {item.source_file: item.content for item in documents}
        parsed: list[EditorialRuleTestSuiteV0] = []
        for declaration in draft.manifest.test_vector_files:
            raw = parse_editorial_yaml(
                document_map[declaration.path], source_file=declaration.path
            )
            parsed.append(EditorialRuleTestSuiteV0.model_validate(raw))
        supplied_by_id = {item.suite_id: item for item in validated_supplied}
        parsed_by_id = {item.suite_id: item for item in parsed}
        if (
            len(supplied_by_id) != len(validated_supplied)
            or len(parsed_by_id) != len(parsed)
            or supplied_by_id != parsed_by_id
        ):
            _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)
        rule_keys = {
            (item.rule.id, item.rule.rule_version) for item in draft.compiled_rules
        }
        targets: list[tuple[str, str]] = []
        for suite in parsed:
            case_targets = {(case.rule_id, case.rule_version) for case in suite.cases}
            if len(case_targets) != 1 or not case_targets.issubset(rule_keys):
                _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)
            targets.extend(case_targets)
        if (
            len(draft.compiled_rules),
            len(parsed),
            sum(len(item.cases) for item in parsed),
        ) != (EXPECTED_RULE_COUNT, EXPECTED_SUITE_COUNT, EXPECTED_CASE_COUNT) or set(
            targets
        ) != rule_keys:
            _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)
        return tuple(sorted(parsed, key=lambda item: item.suite_id))
    except PublicationReadinessInputError as error:
        _raise_input(error.code)
    except Exception:
        _raise_input(PublicationReadinessInputCode.TEST_SUITE_CATALOG_INCOHERENT)


def _revalidate_candidate_outcome(
    value: object,
) -> CandidatePreparationOutcome | None:
    if type(value) is not CandidatePreparationOutcome:
        return None
    try:
        return CandidatePreparationOutcome.model_validate_json(value.model_dump_json())
    except Exception:
        return None


def _revalidate_test_run_outcome(value: object) -> TestRunOutcome | None:
    if type(value) is not TestRunOutcome:
        return None
    try:
        return TestRunOutcome.model_validate_json(value.model_dump_json())
    except Exception:
        return None


def _revalidate_policy_outcome(value: object) -> PublicationPolicyOutcome | None:
    if type(value) is not PublicationPolicyOutcome:
        return None
    try:
        return PublicationPolicyOutcome.model_validate_json(value.model_dump_json())
    except Exception:
        return None


def _warning_summary(
    draft: DraftRulePackValidation,
) -> tuple[DraftWarningSummary, ...]:
    try:
        counts = Counter(
            item.issue_code.value
            for item in draft.report.issues
            if item.severity is IssueSeverity.WARNING
        )
        result = tuple(
            DraftWarningSummary(warning_code=ReadinessWarningCode(code), count=count)
            for code, count in sorted(counts.items())
        )
    except Exception:
        _raise_input(PublicationReadinessInputCode.WARNING_CATALOG_UNSUPPORTED)
    if sum(item.count for item in result) != draft.report.warning_count:
        _raise_input(PublicationReadinessInputCode.WARNING_CATALOG_UNSUPPORTED)
    return result


def _source_catalog(
    draft: DraftRulePackValidation,
) -> tuple[SourceReferenceCatalogEntry, ...]:
    if draft.manifest is None:
        _raise_input(PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT)
    locators: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
    for interpretation in draft.manifest.interpretations:
        for reference in interpretation.source_refs:
            locators[(reference.source_id, reference.source_version)].add(reference.locator)
    return tuple(
        SourceReferenceCatalogEntry(
            source_id=source.source_id,
            source_version=source.source_version,
            content_sha256=source.content_sha256,
            locators=tuple(sorted(locators[(source.source_id, source.source_version)])),
        )
        for source in sorted(
            draft.manifest.normative_sources,
            key=lambda item: (item.source_id, item.source_version),
        )
    )


def _interpretation_catalog(
    draft: DraftRulePackValidation,
) -> tuple[InterpretationReviewCatalogEntry, ...]:
    if draft.manifest is None:
        _raise_input(PublicationReadinessInputCode.INPUT_DRAFT_INCOHERENT)
    return tuple(
        InterpretationReviewCatalogEntry(
            interpretation_id=item.interpretation_id,
            interpretation_version=item.interpretation_version,
            lifecycle_status=item.status,
            authored_by=item.authored_by,
            reviewed_by=item.reviewed_by,
            decision_record_id=item.decision_record_id,
        )
        for item in sorted(
            draft.manifest.interpretations,
            key=lambda value: (value.interpretation_id, value.interpretation_version),
        )
    )


def _findings(
    codes: set[ReadinessFindingCode],
) -> tuple[PublicationReadinessFinding, ...]:
    return tuple(
        PublicationReadinessFinding(reason_code=code, message=FINDING_MESSAGES[code])
        for code in sorted(codes, key=lambda item: item.value)
    )
