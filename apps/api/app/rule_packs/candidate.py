from __future__ import annotations

import hmac
import re
from pathlib import Path

from pydantic import ValidationError

from afos_api.rule_packs.candidate_hashes import (
    artifact_set_sha256,
    candidate_record_sha256,
    source_sha256,
    test_case_semantic_sha256,
    test_suite_semantic_sha256,
)
from afos_api.rule_packs.candidate_models import (
    FINDING_MESSAGES,
    CandidateArtifactKind,
    CandidateArtifactRef,
    CandidateBoundaryStatus,
    CandidateContractViolation,
    CandidateFindingSeverity,
    CandidatePreparationFinding,
    CandidatePreparationOutcome,
    CandidatePreparationReasonCode,
    CandidatePreparationReport,
    CandidatePreparationStatus,
    CandidateRuleSnapshot,
    CandidateSuiteKind,
    CandidateSuiteSnapshot,
    CandidateTestCaseRef,
    PublicationCandidate,
    candidate_contract_violations,
    candidate_finding_sort_key,
)
from afos_api.rule_packs.canonical import (
    editorial_rule_projection,
    manifest_projection,
    pack_projection,
    semantic_sha256,
)
from afos_api.rule_packs.loader import (
    DEFAULT_LIMITS,
    EditorialBoundaryError,
    LoadedEditorialDocument,
    LoaderLimits,
    inspect_rule_pack_root,
    load_editorial_document,
    parse_editorial_yaml,
)
from afos_api.rule_packs.models import (
    DraftRulePackValidation,
    IssueCode,
    IssueSeverity,
    SourceVerificationStatus,
    validate_safe_relative_path,
)
from afos_api.rule_packs.test_models import (
    EditorialAggregateTestSuiteV0,
    EditorialRuleTestSuiteV0,
    EditorialTestSuite,
    validate_utc_timestamp,
)
from afos_api.rules.models import BindingLevel, LifecycleStatus

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_CANDIDATE_CASES = 1_000
MAX_FINDINGS = 1_000


def _revalidate_draft(value: DraftRulePackValidation) -> DraftRulePackValidation:
    serialized = value.model_dump_json()
    return DraftRulePackValidation.model_validate_json(serialized)


def load_declared_candidate_documents(
    root: Path,
    draft_validation: DraftRulePackValidation,
    *,
    limits: LoaderLimits = DEFAULT_LIMITS,
) -> tuple[LoadedEditorialDocument, ...]:
    """Load the exact manifest, rule, and test snapshot declared by a valid draft."""
    inventory = inspect_rule_pack_root(root, limits)
    try:
        draft = _revalidate_draft(draft_validation)
    except (AttributeError, TypeError, ValueError, ValidationError) as exc:
        raise EditorialBoundaryError(
            IssueCode.SCHEMA_INVALID,
            "manifest.yaml",
            "draft validation input is not coherent",
        ) from exc
    if draft.manifest is None:
        raise EditorialBoundaryError(
            IssueCode.SCHEMA_INVALID,
            "manifest.yaml",
            "draft validation does not contain a manifest",
        )
    paths = (
        "manifest.yaml",
        *(item.path for item in draft.manifest.rule_files),
        *(item.path for item in draft.manifest.test_vector_files),
    )
    if any(path not in set(inventory.files) for path in paths):
        raise EditorialBoundaryError(
            IssueCode.FILE_MISSING,
            "manifest.yaml",
            "a declared candidate artifact is missing",
        )
    loaded = []
    for path in paths:
        if path == "manifest.yaml":
            limit = limits.manifest_bytes
        elif path.startswith("tests/"):
            limit = limits.test_vector_bytes
        else:
            limit = limits.rule_bytes
        loaded.append(load_editorial_document(inventory.root, path, limits, max_bytes=limit))
    return tuple(loaded)


def prepare_candidate(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    *,
    candidate_id: str,
    created_at: str,
    created_by: str,
    limits: LoaderLimits = DEFAULT_LIMITS,
) -> CandidatePreparationOutcome:
    findings: list[CandidatePreparationFinding] = []

    metadata_valid = True
    if not isinstance(candidate_id, str) or IDENTIFIER_RE.fullmatch(candidate_id) is None:
        _add(findings, CandidatePreparationReasonCode.INPUT_MODEL_INCOHERENT)
        metadata_valid = False
    if not isinstance(created_by, str) or IDENTIFIER_RE.fullmatch(created_by) is None:
        _add(findings, CandidatePreparationReasonCode.INPUT_MODEL_INCOHERENT)
        metadata_valid = False
    try:
        validate_utc_timestamp(created_at)
    except (TypeError, ValueError):
        _add(findings, CandidatePreparationReasonCode.CANDIDATE_TIMESTAMP_INVALID)
        metadata_valid = False

    try:
        draft = _revalidate_draft(draft_validation)
    except (AttributeError, TypeError, ValueError, ValidationError):
        _add(findings, CandidatePreparationReasonCode.INPUT_MODEL_INCOHERENT)
        return _blocked(findings, candidate_id if metadata_valid else None)

    report = draft.report
    manifest = draft.manifest
    safe_candidate_id = candidate_id if metadata_valid else None
    pack_id = report.pack_id
    pack_version = report.pack_version

    if not report.is_structurally_valid:
        _add(findings, CandidatePreparationReasonCode.DRAFT_VALIDATION_INVALID)
    if manifest is None:
        _add(findings, CandidatePreparationReasonCode.DRAFT_MANIFEST_MISSING)
        return _blocked(findings, safe_candidate_id, pack_id, pack_version)
    pack_id = manifest.pack_id
    pack_version = manifest.pack_version
    if report.pack_semantic_sha256 is None:
        _add(findings, CandidatePreparationReasonCode.DRAFT_PACK_HASH_MISSING)
    else:
        recalculated_pack_hash = semantic_sha256(pack_projection(manifest, draft.compiled_rules))
        if not hmac.compare_digest(report.pack_semantic_sha256, recalculated_pack_hash):
            _add(findings, CandidatePreparationReasonCode.DRAFT_PACK_HASH_MISMATCH)

    if not draft.compiled_rules or not manifest.rule_files:
        _add(findings, CandidatePreparationReasonCode.PACK_EMPTY)

    _validate_warnings(draft, findings)
    _validate_provenance(draft, findings)

    rule_declarations = {(item.rule_id, item.rule_version): item for item in manifest.rule_files}
    compiled_keys = tuple((item.rule.id, item.rule.rule_version) for item in draft.compiled_rules)
    if len(set(compiled_keys)) != len(compiled_keys):
        _add(findings, CandidatePreparationReasonCode.DUPLICATE_RULE_ID_VERSION)
    if len({item[0] for item in compiled_keys}) != len(compiled_keys):
        _add(findings, CandidatePreparationReasonCode.DUPLICATE_RULE_ID)
    if set(rule_declarations) != set(compiled_keys):
        _add(findings, CandidatePreparationReasonCode.RULE_DECLARATION_MISMATCH)

    for declaration in manifest.rule_files:
        if declaration.source_sha256 == "PENDING":
            _add(
                findings,
                CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_PENDING,
                declaration.rule_id,
            )
    for declaration in manifest.test_vector_files:
        if declaration.source_sha256 == "PENDING":
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_PENDING)

    document_map = _validate_documents(documents, draft, limits, findings)
    if document_map is None:
        return _blocked(findings, safe_candidate_id, pack_id, pack_version)

    draft_artifacts = {item.source_file: item for item in report.artifact_digests}
    manifest_content = document_map.get("manifest.yaml")
    if manifest_content is None:
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_MISSING)
        return _blocked(findings, safe_candidate_id, pack_id, pack_version)
    manifest_document_hash = source_sha256(manifest_content)
    manifest_artifact = draft_artifacts.get("manifest.yaml")
    if manifest_artifact is None:
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_MISSING)
    else:
        if not hmac.compare_digest(manifest_document_hash, manifest_artifact.source_sha256):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_MISMATCH)
        manifest_semantic = semantic_sha256(manifest_projection(manifest))
        if manifest_artifact.semantic_sha256 is None or not hmac.compare_digest(
            manifest_semantic, manifest_artifact.semantic_sha256
        ):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SEMANTIC_HASH_MISMATCH)

    candidate_rules: list[CandidateRuleSnapshot] = []
    for compiled in sorted(
        draft.compiled_rules, key=lambda item: (item.rule.id, item.rule.rule_version)
    ):
        rule = compiled.rule
        subject = rule.id
        declaration = rule_declarations.get((rule.id, rule.rule_version))
        if (
            declaration is None
            or compiled.source_file != declaration.path
            or compiled.measure_id != manifest.measure_id
        ):
            _add(findings, CandidatePreparationReasonCode.RULE_DECLARATION_MISMATCH, subject)
        interpretation_key = (
            compiled.interpretation_id,
            compiled.interpretation_version,
        )
        if not any(
            (item.interpretation_id, item.interpretation_version) == interpretation_key
            for item in manifest.interpretations
        ):
            _add(
                findings,
                CandidatePreparationReasonCode.PROVENANCE_CHAIN_INCOMPLETE,
                subject,
            )
        if (
            rule.lifecycle_status is not LifecycleStatus.DRAFT
            or rule.binding_level is not BindingLevel.UNVALIDATED
        ):
            _add(findings, CandidatePreparationReasonCode.RULE_STATE_INVALID, subject)
        if rule.is_executable:
            _add(findings, CandidatePreparationReasonCode.EXECUTABLE_RULE_FORBIDDEN, subject)
        artifact = draft_artifacts.get(compiled.source_file)
        content = document_map.get(compiled.source_file)
        if content is None:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_MISSING, subject)
            continue
        if artifact is None:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_MISSING, subject)
        actual_source = source_sha256(content)
        expected_hashes = [compiled.source_sha256]
        if declaration is not None:
            expected_hashes.append(declaration.source_sha256)
        if artifact is not None:
            expected_hashes.append(artifact.source_sha256)
        if any(
            value == "PENDING" or not hmac.compare_digest(actual_source, value)
            for value in expected_hashes
        ):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_MISMATCH, subject)

        actual_semantic = semantic_sha256(
            editorial_rule_projection(
                rule=rule,
                measure_id=compiled.measure_id,
                interpretation_id=compiled.interpretation_id,
                interpretation_version=compiled.interpretation_version,
            )
        )
        semantic_values = [compiled.semantic_sha256]
        if artifact is not None and artifact.semantic_sha256 is not None:
            semantic_values.append(artifact.semantic_sha256)
        if artifact is None or any(
            not hmac.compare_digest(actual_semantic, value) for value in semantic_values
        ):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SEMANTIC_HASH_MISMATCH, subject)
        try:
            candidate_rules.append(
                CandidateRuleSnapshot(
                    rule=rule,
                    measure_id=compiled.measure_id,
                    interpretation_id=compiled.interpretation_id,
                    interpretation_version=compiled.interpretation_version,
                    source_file=compiled.source_file,
                    source_sha256=actual_source,
                    semantic_sha256=actual_semantic,
                )
            )
        except ValidationError:
            _add(findings, CandidatePreparationReasonCode.INPUT_MODEL_INCOHERENT, subject)

    suites = _parse_and_validate_suites(
        manifest.test_vector_files,
        document_map,
        draft_artifacts,
        limits,
        findings,
    )
    if not any(item.kind is CandidateSuiteKind.RULE for item in suites):
        _add(findings, CandidatePreparationReasonCode.RULE_TEST_SUITE_MISSING)

    suite_ids = tuple(item.suite.suite_id for item in suites)
    case_refs = tuple(case for suite in suites for case in suite.test_cases)
    case_ids = tuple(item.test_case_id for item in case_refs)
    case_hashes = tuple(item.semantic_sha256 for item in case_refs)
    if len(set(suite_ids)) != len(suite_ids):
        _add(findings, CandidatePreparationReasonCode.DUPLICATE_SUITE_ID)
    if len(set(case_ids)) != len(case_ids):
        _add(findings, CandidatePreparationReasonCode.DUPLICATE_TEST_CASE_ID)
    if len(set(case_hashes)) != len(case_hashes):
        _add(findings, CandidatePreparationReasonCode.DUPLICATE_TEST_CASE_SEMANTICS)
    if len(case_ids) > MAX_CANDIDATE_CASES:
        _add(findings, CandidatePreparationReasonCode.CANDIDATE_CASE_LIMIT_EXCEEDED)

    violation_codes = {
        CandidateContractViolation.MEASURE_MISMATCH: (
            CandidatePreparationReasonCode.RULE_DECLARATION_MISMATCH
        ),
        CandidateContractViolation.SUITE_PACK_MISMATCH: (
            CandidatePreparationReasonCode.TEST_SCHEMA_INVALID
        ),
        CandidateContractViolation.TARGET_NOT_FOUND: (
            CandidatePreparationReasonCode.TEST_TARGET_NOT_FOUND
        ),
        CandidateContractViolation.TARGET_VERSION_MISMATCH: (
            CandidatePreparationReasonCode.TEST_TARGET_VERSION_MISMATCH
        ),
        CandidateContractViolation.EXPECTED_RESULT_INCOHERENT: (
            CandidatePreparationReasonCode.EXPECTED_RESULT_INCOHERENT
        ),
        CandidateContractViolation.EXPECTED_EVIDENCE_INCOHERENT: (
            CandidatePreparationReasonCode.EXPECTED_EVIDENCE_INCOHERENT
        ),
        CandidateContractViolation.EXPECTED_NORMATIVE_REFERENCES_INCOHERENT: (
            CandidatePreparationReasonCode.EXPECTED_NORMATIVE_REFERENCES_INCOHERENT
        ),
        CandidateContractViolation.AGGREGATE_RULE_SET_INCOHERENT: (
            CandidatePreparationReasonCode.EXPECTED_RESULT_INCOHERENT
        ),
    }
    for violation, subject in candidate_contract_violations(
        pack_id=manifest.pack_id,
        pack_version=manifest.pack_version,
        measure_id=manifest.measure_id,
        rules=tuple(candidate_rules),
        suites=tuple(suites),
    ):
        _add(findings, violation_codes[violation], subject)

    if findings:
        return _blocked(findings, safe_candidate_id, pack_id, pack_version)

    artifacts = _candidate_artifacts(
        manifest,
        manifest_document_hash,
        tuple(candidate_rules),
        tuple(suites),
    )
    artifact_hash = artifact_set_sha256(artifacts)
    candidate_values = {
        "schema_version": "afos.publication-candidate/v0",
        "candidate_contract_version": "afos.test-suite-candidate-snapshot/v0",
        "status": CandidateBoundaryStatus.READY_FOR_TEST,
        "candidate_id": candidate_id,
        "created_at": created_at,
        "created_by": created_by,
        "pack_id": manifest.pack_id,
        "pack_version": manifest.pack_version,
        "measure_id": manifest.measure_id,
        "measure_version": manifest.measure_version,
        "draft_pack_semantic_sha256": report.pack_semantic_sha256,
        "artifact_set_sha256_value": artifact_hash,
        "rules": tuple(candidate_rules),
        "test_suites": tuple(suites),
    }
    candidate_hash = candidate_record_sha256(**candidate_values)
    try:
        candidate = PublicationCandidate(
            schema_version="afos.publication-candidate/v0",
            candidate_contract_version="afos.test-suite-candidate-snapshot/v0",
            status=CandidateBoundaryStatus.READY_FOR_TEST,
            candidate_id=candidate_id,
            created_at=created_at,
            created_by=created_by,
            pack_id=manifest.pack_id,
            pack_version=manifest.pack_version,
            measure_id=manifest.measure_id,
            measure_version=manifest.measure_version,
            draft_pack_semantic_sha256=report.pack_semantic_sha256,
            artifact_set_sha256=artifact_hash,
            rules=tuple(candidate_rules),
            test_suites=tuple(suites),
            artifacts=artifacts,
            candidate_sha256=candidate_hash,
        )
        candidate = PublicationCandidate.model_validate_json(candidate.model_dump_json())
    except (TypeError, ValueError, ValidationError):
        _add(findings, CandidatePreparationReasonCode.CANDIDATE_HASH_MISMATCH)
        return _blocked(findings, safe_candidate_id, pack_id, pack_version)
    return _ready(candidate)


def _validate_documents(
    documents: tuple[LoadedEditorialDocument, ...],
    draft: DraftRulePackValidation,
    limits: LoaderLimits,
    findings: list[CandidatePreparationFinding],
) -> dict[str, bytes] | None:
    assert draft.manifest is not None
    expected = {
        "manifest.yaml",
        *(item.path for item in draft.manifest.rule_files),
        *(item.path for item in draft.manifest.test_vector_files),
    }
    rule_paths = {item.path for item in draft.manifest.rule_files}
    test_paths = {item.path for item in draft.manifest.test_vector_files}
    valid: list[tuple[str, bytes]] = []
    if not isinstance(documents, tuple):
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_MODEL_INCOHERENT)
        iterable = ()
    else:
        iterable = documents
        if len(documents) > limits.max_files:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_COUNT_LIMIT_EXCEEDED)
        total_bytes = sum(
            len(item.content)
            for item in documents
            if type(item) is LoadedEditorialDocument and type(item.content) is bytes
        )
        if total_bytes > limits.pack_bytes:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_PACK_SIZE_LIMIT_EXCEEDED)
    for document in iterable:
        if type(document) is not LoadedEditorialDocument:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_MODEL_INCOHERENT)
            continue
        path = getattr(document, "source_file", None)
        content = getattr(document, "content", None)
        claimed_hash = getattr(document, "source_sha256", None)
        if not isinstance(path, str):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_MODEL_INCOHERENT)
            continue
        try:
            validate_safe_relative_path(path, require_yaml=True)
        except (TypeError, ValueError):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_PATH_INVALID)
            continue
        if type(content) is not bytes:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_CONTENT_INVALID)
            continue
        limit = (
            limits.manifest_bytes
            if path == "manifest.yaml"
            else limits.rule_bytes
            if path in rule_paths
            else limits.test_vector_bytes
            if path in test_paths
            else max(limits.manifest_bytes, limits.rule_bytes, limits.test_vector_bytes)
        )
        if len(content) > limit:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SIZE_LIMIT_EXCEEDED)
        actual_hash = source_sha256(content)
        if (
            not isinstance(claimed_hash, str)
            or SHA256_RE.fullmatch(claimed_hash) is None
            or not hmac.compare_digest(actual_hash, claimed_hash)
        ):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_MISMATCH)
        valid.append((path, content))
    paths = tuple(path for path, _ in valid)
    if len(set(paths)) != len(paths):
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_DUPLICATE)
    folded = tuple(path.casefold() for path in paths)
    if len(set(folded)) != len(folded):
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_PATH_COLLISION)
    received = set(paths)
    if expected - received:
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_MISSING)
    if received - expected:
        _add(findings, CandidatePreparationReasonCode.ARTIFACT_UNDECLARED)
    if any(
        item.reason_code
        in {
            CandidatePreparationReasonCode.ARTIFACT_MODEL_INCOHERENT,
            CandidatePreparationReasonCode.ARTIFACT_PATH_INVALID,
            CandidatePreparationReasonCode.ARTIFACT_CONTENT_INVALID,
            CandidatePreparationReasonCode.ARTIFACT_SIZE_LIMIT_EXCEEDED,
            CandidatePreparationReasonCode.ARTIFACT_PACK_SIZE_LIMIT_EXCEEDED,
            CandidatePreparationReasonCode.ARTIFACT_COUNT_LIMIT_EXCEEDED,
            CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_MISMATCH,
            CandidatePreparationReasonCode.ARTIFACT_DUPLICATE,
            CandidatePreparationReasonCode.ARTIFACT_PATH_COLLISION,
            CandidatePreparationReasonCode.ARTIFACT_MISSING,
            CandidatePreparationReasonCode.ARTIFACT_UNDECLARED,
        }
        for item in findings
    ):
        return None
    return dict(valid)


def _validate_warnings(
    draft: DraftRulePackValidation,
    findings: list[CandidatePreparationFinding],
) -> None:
    allowed = {
        IssueCode.PUBLICATION_GATE_NOT_EVALUATED,
        IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED,
    }
    for issue in draft.report.issues:
        if issue.severity is IssueSeverity.WARNING and issue.issue_code not in allowed:
            _add(findings, CandidatePreparationReasonCode.UNRESOLVED_DRAFT_WARNING)


def _validate_provenance(
    draft: DraftRulePackValidation,
    findings: list[CandidatePreparationFinding],
) -> None:
    assert draft.manifest is not None
    manifest = draft.manifest
    sources: dict[tuple[str, str], object] = {}
    for source in manifest.normative_sources:
        key = (source.source_id, source.source_version)
        if key in sources:
            _add(findings, CandidatePreparationReasonCode.PROVENANCE_REFERENCE_AMBIGUOUS)
        sources[key] = source
        if source.verification_status is not SourceVerificationStatus.VERIFIED:
            _add(findings, CandidatePreparationReasonCode.SOURCE_NOT_VERIFIED)
        if source.official_uri in {None, "PENDING"}:
            _add(findings, CandidatePreparationReasonCode.SOURCE_URI_INCOMPLETE)
        if source.content_sha256 == "PENDING":
            _add(findings, CandidatePreparationReasonCode.SOURCE_CONTENT_HASH_INCOMPLETE)
        if source.retrieved_at is None:
            _add(findings, CandidatePreparationReasonCode.SOURCE_RETRIEVED_AT_MISSING)

    interpretations: dict[tuple[str, str], object] = {}
    for interpretation in manifest.interpretations:
        key = (interpretation.interpretation_id, interpretation.interpretation_version)
        if key in interpretations:
            _add(findings, CandidatePreparationReasonCode.PROVENANCE_REFERENCE_AMBIGUOUS)
        interpretations[key] = interpretation
        if interpretation.status is not LifecycleStatus.APPROVED:
            _add(findings, CandidatePreparationReasonCode.INTERPRETATION_NOT_APPROVED)
        if interpretation.reviewed_by is None or interpretation.decision_record_id is None:
            _add(findings, CandidatePreparationReasonCode.INTERPRETATION_REVIEW_INCOMPLETE)
        if interpretation.reviewed_by == interpretation.authored_by:
            _add(
                findings,
                CandidatePreparationReasonCode.INTERPRETATION_REVIEW_NOT_INDEPENDENT,
            )
        for reference in interpretation.source_refs:
            if (reference.source_id, reference.source_version) not in sources:
                _add(findings, CandidatePreparationReasonCode.PROVENANCE_REFERENCE_ORPHAN)

    for compiled in draft.compiled_rules:
        interpretation = interpretations.get(
            (compiled.interpretation_id, compiled.interpretation_version)
        )
        if interpretation is None:
            _add(
                findings,
                CandidatePreparationReasonCode.PROVENANCE_CHAIN_INCOMPLETE,
                compiled.rule.id,
            )
            continue
        linked = {
            (item.source_id, item.source_version, item.locator)
            for item in interpretation.source_refs
        }
        for reference in compiled.rule.normative_references:
            key = (reference.source_id, reference.source_version)
            if key not in sources or (*key, reference.locator) not in linked:
                _add(
                    findings,
                    CandidatePreparationReasonCode.PROVENANCE_CHAIN_INCOMPLETE,
                    compiled.rule.id,
                )


def _parse_and_validate_suites(
    declarations,
    documents: dict[str, bytes],
    draft_artifacts,
    limits: LoaderLimits,
    findings: list[CandidatePreparationFinding],
) -> list[CandidateSuiteSnapshot]:
    suites: list[CandidateSuiteSnapshot] = []
    for declaration in sorted(declarations, key=lambda item: item.path):
        content = documents.get(declaration.path)
        if content is None:
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_MISSING)
            continue
        actual_source = source_sha256(content)
        artifact = draft_artifacts.get(declaration.path)
        if (
            declaration.source_sha256 == "PENDING"
            or not hmac.compare_digest(actual_source, declaration.source_sha256)
            or artifact is None
            or not hmac.compare_digest(actual_source, artifact.source_sha256)
        ):
            _add(findings, CandidatePreparationReasonCode.ARTIFACT_SOURCE_HASH_MISMATCH)
            continue
        try:
            raw = parse_editorial_yaml(content, source_file=declaration.path, limits=limits)
        except EditorialBoundaryError:
            _add(findings, CandidatePreparationReasonCode.TEST_FILE_UNSAFE)
            continue
        schema = raw.get("schema_version")
        if not isinstance(schema, str):
            _add(findings, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID)
            continue
        if schema == "afos.rule-test-suite/v0":
            model_type = EditorialRuleTestSuiteV0
        elif schema == "afos.aggregate-test-suite/v0":
            model_type = EditorialAggregateTestSuiteV0
        else:
            _add(findings, CandidatePreparationReasonCode.TEST_SCHEMA_UNSUPPORTED)
            continue
        raw_cases = raw.get("cases")
        if isinstance(raw_cases, list) and not raw_cases:
            _add(findings, CandidatePreparationReasonCode.TEST_SUITE_EMPTY)
            continue
        if isinstance(raw_cases, list) and len(raw_cases) > 64:
            _add(findings, CandidatePreparationReasonCode.TEST_SUITE_CASE_LIMIT_EXCEEDED)
            continue
        try:
            suite = model_type.model_validate(raw)
            suite = _canonical_suite(suite)
        except ValidationError:
            _add(findings, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID)
            continue
        case_refs: list[CandidateTestCaseRef] = []
        kind = (
            CandidateSuiteKind.RULE
            if isinstance(suite, EditorialRuleTestSuiteV0)
            else CandidateSuiteKind.AGGREGATE
        )
        for case in suite.cases:
            case_refs.append(
                CandidateTestCaseRef(
                    test_case_id=case.test_case_id,
                    semantic_sha256=test_case_semantic_sha256(
                        case,
                        kind=kind.value,
                        pack_id=suite.pack_id,
                        pack_version=suite.pack_version,
                    ),
                )
            )
        semantic = test_suite_semantic_sha256(suite)
        try:
            suites.append(
                CandidateSuiteSnapshot(
                    kind=kind,
                    source_file=declaration.path,
                    source_sha256=actual_source,
                    semantic_sha256=semantic,
                    suite=suite,
                    test_cases=tuple(case_refs),
                )
            )
        except ValidationError:
            _add(findings, CandidatePreparationReasonCode.TEST_SCHEMA_INVALID)
    return sorted(suites, key=lambda item: (item.kind.value, item.suite.suite_id, item.source_file))


def _canonical_suite(suite: EditorialTestSuite) -> EditorialTestSuite:
    payload = suite.model_dump(mode="json")
    payload["cases"] = sorted(payload["cases"], key=lambda item: item["test_case_id"])
    for case in payload["cases"]:
        case["facts"]["facts"] = sorted(case["facts"]["facts"], key=lambda item: item["path"])
        for fact in case["facts"]["facts"]:
            fact["observations"] = sorted(
                fact["observations"],
                key=lambda item: item["evidence"]["evidence_id"],
            )
        expected = case["expected_result"]
        for field in (
            "applicability_evidence_ids",
            "used_evidence_ids",
            "conflicting_evidence_ids",
            "evaluated_rule_ids",
            "blocking_rule_ids",
            "unknown_rule_ids",
            "conflicting_rule_ids",
            "applicable_rule_ids",
        ):
            if field in expected:
                expected[field] = sorted(expected[field])
        if "normative_references" in expected:
            expected["normative_references"] = sorted(
                expected["normative_references"],
                key=lambda item: (
                    item["source_id"],
                    item["source_version"],
                    item["locator"],
                ),
            )
    return type(suite).model_validate(payload)


def _candidate_artifacts(
    manifest,
    manifest_source_hash: str,
    rules: tuple[CandidateRuleSnapshot, ...],
    suites: tuple[CandidateSuiteSnapshot, ...],
) -> tuple[CandidateArtifactRef, ...]:
    artifacts = [
        CandidateArtifactRef(
            artifact_kind=CandidateArtifactKind.MANIFEST,
            source_file="manifest.yaml",
            source_sha256=manifest_source_hash,
            semantic_sha256=semantic_sha256(manifest_projection(manifest)),
        )
    ]
    artifacts.extend(
        CandidateArtifactRef(
            artifact_kind=CandidateArtifactKind.RULE,
            source_file=item.source_file,
            source_sha256=item.source_sha256,
            semantic_sha256=item.semantic_sha256,
        )
        for item in rules
    )
    artifacts.extend(
        CandidateArtifactRef(
            artifact_kind=(
                CandidateArtifactKind.RULE_TEST_SUITE
                if item.kind is CandidateSuiteKind.RULE
                else CandidateArtifactKind.AGGREGATE_TEST_SUITE
            ),
            source_file=item.source_file,
            source_sha256=item.source_sha256,
            semantic_sha256=item.semantic_sha256,
        )
        for item in suites
    )
    return tuple(sorted(artifacts, key=lambda item: (item.artifact_kind.value, item.source_file)))


def _add(
    findings: list[CandidatePreparationFinding],
    code: CandidatePreparationReasonCode,
    subject_id: str | None = None,
) -> None:
    safe_subject = (
        subject_id if isinstance(subject_id, str) and IDENTIFIER_RE.fullmatch(subject_id) else None
    )
    finding = CandidatePreparationFinding(
        reason_code=code,
        severity=(
            CandidateFindingSeverity.INFO
            if code is CandidatePreparationReasonCode.CANDIDATE_READY
            else CandidateFindingSeverity.ERROR
        ),
        message=FINDING_MESSAGES[code],
        subject_id=safe_subject,
    )
    if finding not in findings:
        findings.append(finding)


def _bounded_findings(
    findings: list[CandidatePreparationFinding],
) -> tuple[CandidatePreparationFinding, ...]:
    ordered = sorted(findings, key=candidate_finding_sort_key)
    if len(ordered) <= MAX_FINDINGS:
        return tuple(ordered)
    limit = CandidatePreparationFinding(
        reason_code=CandidatePreparationReasonCode.FINDING_LIMIT_EXCEEDED,
        severity=CandidateFindingSeverity.ERROR,
        message=FINDING_MESSAGES[CandidatePreparationReasonCode.FINDING_LIMIT_EXCEEDED],
    )
    return tuple(sorted([*ordered[: MAX_FINDINGS - 1], limit], key=candidate_finding_sort_key))


def _blocked(
    findings: list[CandidatePreparationFinding],
    candidate_id: str | None,
    pack_id: str | None = None,
    pack_version: str | None = None,
) -> CandidatePreparationOutcome:
    if not findings:
        _add(findings, CandidatePreparationReasonCode.INPUT_MODEL_INCOHERENT)
    bounded = _bounded_findings(findings)
    report = CandidatePreparationReport(
        status=CandidatePreparationStatus.BLOCKED,
        candidate_id=candidate_id,
        pack_id=pack_id,
        pack_version=pack_version,
        error_count=len(bounded),
        info_count=0,
        findings=bounded,
    )
    return CandidatePreparationOutcome(report=report, candidate=None)


def _ready(candidate: PublicationCandidate) -> CandidatePreparationOutcome:
    finding = CandidatePreparationFinding(
        reason_code=CandidatePreparationReasonCode.CANDIDATE_READY,
        severity=CandidateFindingSeverity.INFO,
        message=FINDING_MESSAGES[CandidatePreparationReasonCode.CANDIDATE_READY],
    )
    report = CandidatePreparationReport(
        status=CandidatePreparationStatus.READY,
        candidate_id=candidate.candidate_id,
        pack_id=candidate.pack_id,
        pack_version=candidate.pack_version,
        error_count=0,
        info_count=1,
        findings=(finding,),
    )
    return CandidatePreparationOutcome(report=report, candidate=candidate)
