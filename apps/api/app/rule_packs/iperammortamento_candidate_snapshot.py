from __future__ import annotations

import hashlib
import hmac
import re
from collections import Counter, defaultdict
from enum import StrEnum
from typing import NoReturn

from app.models.candidate import (
    CandidateArtifactKind,
    CandidateBoundaryStatus,
    CandidatePreparationOutcome,
    CandidatePreparationStatus,
    CandidateSuiteKind,
)
from app.models.rule_packs import (
    DraftRulePackValidation,
    IssueCode,
    IssueSeverity,
    SourceVerificationStatus,
)
from app.models.rules import LifecycleStatus
from app.models.test import validate_utc_timestamp
from app.rule_packs.candidate import prepare_candidate
from app.rule_packs.loader import LoadedEditorialDocument

EXPECTED_PACK_ID = "IT.NAT.IPERAMM2026"
EXPECTED_PACK_VERSION = "0.3.0"
EXPECTED_MEASURE_ID = "IT.NAT.IPERAMM2026"
EXPECTED_MEASURE_VERSION = "LEGAL_BASELINE_2026-07-20"
EXPECTED_MANIFEST_SHA256 = (
    "3330aa449cb3cc0bb30a8ffe533d04da54407d6b59c114bb20104b1142f2dc02"
)
EXPECTED_PACK_SEMANTIC_SHA256 = (
    "c2635d29f90af0940ce78ebf910e53e6f24993e4a8d91d4102fd227b6c5d6d90"
)
EXPECTED_ARTIFACT_SET_SHA256 = (
    "1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d"
)
EXPECTED_DOCUMENT_COUNT = 36
EXPECTED_SOURCE_COUNT = 8
EXPECTED_INTERPRETATION_COUNT = 12
EXPECTED_RULE_COUNT = 17
EXPECTED_RULE_SUITE_COUNT = 17
EXPECTED_AGGREGATE_SUITE_COUNT = 1
EXPECTED_RULE_CASE_COUNT = 102
EXPECTED_AGGREGATE_CASE_COUNT = 26
EXPECTED_CASE_COUNT = 128
EXPECTED_REVIEWER = "YEPA_RESEARCH_LLM_REVIEWER"

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
QUALIFIED_EVIDENCE_PAIRS = (
    ("DOCUMENT", "HUMAN_VERIFIED"),
    ("OFFICIAL_REGISTRY", "HUMAN_VERIFIED"),
    ("OFFICIAL_REGISTRY", "REGISTRY_IMPORTED"),
)
EXPECTED_WARNINGS = Counter(
    {
        IssueCode.PUBLICATION_GATE_NOT_EVALUATED: 1,
        IssueCode.TEST_VECTOR_CONTENT_NOT_EVALUATED: 1,
    }
)
EXPECTED_INTERPRETATIONS = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": (
        "0.1.0",
        "d7c59f28ff12840b0243fae1b0c38d96a46af3d43463ca03a7db4ffd0a946958",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": (
        "0.1.1",
        "79618f1b32b3124a0608b05d25d534b24e2574bfbe1e175ff23b0a77956d2121",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": (
        "0.1.0",
        "5cf6ebab84cf9c60b6d7ab5876169aeea1ee1b8fce20477da753b335ee8fcbcb",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": (
        "0.1.0",
        "2f3ff39adec3b136fa4f6b68f6b702ac20548d308c5569a75af41b9b21ba179e",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": (
        "0.1.0",
        "42a3c4acde2f484507a3d19810bebff8f727fc45119092cbfdd1b3f6bf8af9e0",
    ),
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": (
        "0.1.1",
        "0264e7912edd4931bedb787675d4c3156a84056f2c05028ba4a2e3daafcbfd4c",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.001": (
        "0.1.0",
        "4f000e995d5ef88c9244090a851585569481224eee0a49ed689b8458364146d1",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.002": (
        "0.1.0",
        "35db2bc41a10a09d0274ea08f6c5fcbf2ae3a15b1264cc9c6bd6f06750fd1de4",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.003": (
        "0.1.0",
        "68859ac42fec0b9f95f66e16fc4218a972dc83bc6cfa46d110c87020333a3f5d",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.004": (
        "0.1.0",
        "abe995fdfbf79235bf4ab256e8d656253de27dfeea2d180f43d09865b0b8be0a",
    ),
    "IT.NAT.IPERAMM2026.INT.INV.005": (
        "0.1.0",
        "bd9dc5bdfa9a6834680ae49f6632f73dad0aa031df553d6273ba09d67b9420e0",
    ),
    "IT.NAT.IPERAMM2026.INT.TIME.001": (
        "0.1.1",
        "c1cfb2de6b2cf54f0dda4b734abc846f6de25de8ef816643aef207dbba3a11c6",
    ),
}
EXPECTED_RULE_MAPPING = {
    "IT.NAT.IPERAMM2026.INT.SUBJ.001": {"IT.NAT.IPERAMM2026.SUBJ.001"},
    "IT.NAT.IPERAMM2026.INT.SUBJ.002": {
        "IT.NAT.IPERAMM2026.SUBJ.002.STRUCTURE",
        "IT.NAT.IPERAMM2026.SUBJ.002.ITALY",
        "IT.NAT.IPERAMM2026.SUBJ.002.FER",
    },
    "IT.NAT.IPERAMM2026.INT.SUBJ.003": {
        "IT.NAT.IPERAMM2026.SUBJ.003.PROCEDURE",
        "IT.NAT.IPERAMM2026.SUBJ.003.PROCEEDING",
    },
    "IT.NAT.IPERAMM2026.INT.SUBJ.004": {"IT.NAT.IPERAMM2026.SUBJ.004"},
    "IT.NAT.IPERAMM2026.INT.SUBJ.005": {"IT.NAT.IPERAMM2026.SUBJ.005"},
    "IT.NAT.IPERAMM2026.INT.SUBJ.006": {"IT.NAT.IPERAMM2026.SUBJ.006"},
    "IT.NAT.IPERAMM2026.INT.INV.001": {"IT.NAT.IPERAMM2026.INV.001"},
    "IT.NAT.IPERAMM2026.INT.INV.002": {"IT.NAT.IPERAMM2026.INV.002"},
    "IT.NAT.IPERAMM2026.INT.INV.003": {"IT.NAT.IPERAMM2026.INV.003"},
    "IT.NAT.IPERAMM2026.INT.INV.004": {"IT.NAT.IPERAMM2026.INV.004"},
    "IT.NAT.IPERAMM2026.INT.INV.005": set(),
    "IT.NAT.IPERAMM2026.INT.TIME.001": {
        "IT.NAT.IPERAMM2026.TIME.001.TUIR",
        "IT.NAT.IPERAMM2026.TIME.001.FER",
        "IT.NAT.IPERAMM2026.TIME.001.START",
        "IT.NAT.IPERAMM2026.TIME.001.END",
    },
}


class CandidateSnapshotInputCode(StrEnum):
    INPUT_INCOHERENT = "INPUT_INCOHERENT"
    METADATA_INVALID = "METADATA_INVALID"
    DRAFT_INVALID = "DRAFT_INVALID"
    SCOPE_MISMATCH = "SCOPE_MISMATCH"
    GOLDEN_INVARIANT_MISMATCH = "GOLDEN_INVARIANT_MISMATCH"
    DOCUMENT_CATALOG_INCOHERENT = "DOCUMENT_CATALOG_INCOHERENT"
    CANDIDATE_PREPARATION_BLOCKED = "CANDIDATE_PREPARATION_BLOCKED"
    CANDIDATE_OUTCOME_INCOHERENT = "CANDIDATE_OUTCOME_INCOHERENT"


class IperammortamentoCandidateSnapshotError(ValueError):
    def __init__(self, code: CandidateSnapshotInputCode) -> None:
        self.code = code
        super().__init__(code.value.lower().replace("_", " "))


def build_iperammortamento_candidate_snapshot(
    draft_validation: DraftRulePackValidation,
    documents: tuple[LoadedEditorialDocument, ...],
    *,
    candidate_id: str,
    created_at: str,
    created_by: str,
) -> CandidatePreparationOutcome:
    """Build the governed candidate-only snapshot for IT.NAT.IPERAMM2026@0.3.0."""
    _validate_metadata(candidate_id, created_at, created_by)
    draft = _revalidate_draft(draft_validation)
    validated_documents = _validate_golden_inputs(draft, documents)

    try:
        supplied: object = prepare_candidate(
            draft,
            validated_documents,
            candidate_id=candidate_id,
            created_at=created_at,
            created_by=created_by,
        )
    except Exception:
        _raise(CandidateSnapshotInputCode.CANDIDATE_PREPARATION_BLOCKED)
    outcome = validate_iperammortamento_candidate_snapshot_outcome(supplied)
    candidate = outcome.candidate
    if candidate is None or (
        candidate.candidate_id,
        candidate.created_at,
        candidate.created_by,
    ) != (candidate_id, created_at, created_by):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    return outcome


def validate_iperammortamento_candidate_snapshot_outcome(
    value: object,
) -> CandidatePreparationOutcome:
    """Revalidate an already-built governed Iperammortamento candidate outcome."""
    outcome = _revalidate_outcome(value)
    _validate_candidate(outcome)
    return outcome


def _raise(code: CandidateSnapshotInputCode) -> NoReturn:
    raise IperammortamentoCandidateSnapshotError(code) from None


def _validate_metadata(candidate_id: object, created_at: object, created_by: object) -> None:
    if (
        type(candidate_id) is not str
        or IDENTIFIER_RE.fullmatch(candidate_id) is None
        or type(created_by) is not str
        or IDENTIFIER_RE.fullmatch(created_by) is None
    ):
        _raise(CandidateSnapshotInputCode.METADATA_INVALID)
    try:
        validate_utc_timestamp(created_at)
    except (TypeError, ValueError):
        _raise(CandidateSnapshotInputCode.METADATA_INVALID)


def _revalidate_draft(value: object) -> DraftRulePackValidation:
    if type(value) is not DraftRulePackValidation:
        _raise(CandidateSnapshotInputCode.INPUT_INCOHERENT)
    try:
        rebuilt = DraftRulePackValidation.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(CandidateSnapshotInputCode.INPUT_INCOHERENT)
    if rebuilt != value:
        _raise(CandidateSnapshotInputCode.INPUT_INCOHERENT)
    return rebuilt


def _validate_golden_inputs(
    draft: DraftRulePackValidation,
    documents: object,
) -> tuple[LoadedEditorialDocument, ...]:
    manifest = draft.manifest
    report = draft.report
    if manifest is None or not report.is_structurally_valid or report.error_count != 0:
        _raise(CandidateSnapshotInputCode.DRAFT_INVALID)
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
        _raise(CandidateSnapshotInputCode.SCOPE_MISMATCH)
    if (
        report.pack_id != manifest.pack_id
        or report.pack_version != manifest.pack_version
    ):
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)

    warnings = Counter(
        item.issue_code
        for item in report.issues
        if item.severity is IssueSeverity.WARNING
    )
    if warnings != EXPECTED_WARNINGS or report.warning_count != 2:
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
    if not hmac.compare_digest(
        report.pack_semantic_sha256 or "", EXPECTED_PACK_SEMANTIC_SHA256
    ):
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
    if (
        len(manifest.normative_sources),
        len(manifest.interpretations),
        len(manifest.rule_files),
        len(manifest.test_vector_files),
        len(draft.compiled_rules),
        len(report.artifact_digests),
    ) != (8, 12, 17, 18, 17, 36):
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
    if any(
        source.verification_status is not SourceVerificationStatus.VERIFIED
        for source in manifest.normative_sources
    ):
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)

    actual_interpretations = {
        item.interpretation_id: (
            item.interpretation_version,
            item.decision_record_id,
        )
        for item in manifest.interpretations
        if item.status is LifecycleStatus.APPROVED
        and item.reviewed_by == EXPECTED_REVIEWER
    }
    if actual_interpretations != EXPECTED_INTERPRETATIONS:
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)

    mapping: defaultdict[str, set[str]] = defaultdict(set)
    for compiled in draft.compiled_rules:
        if compiled.rule.rule_version != "0.1.0":
            _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
        mapping[compiled.interpretation_id].add(compiled.rule.id)
        policy = compiled.rule.requirement_evidence_policy
        if policy is None or tuple(item.key for item in policy.allowed_qualifications) != (
            QUALIFIED_EVIDENCE_PAIRS
        ):
            _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
        applicability_policy = compiled.rule.applicability_evidence_policy
        if compiled.rule.applicability.mode == "predicate":
            if applicability_policy is None or tuple(
                item.key for item in applicability_policy.allowed_qualifications
            ) != QUALIFIED_EVIDENCE_PAIRS:
                _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
        elif applicability_policy is not None:
            _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
    actual_mapping = {
        key: mapping.get(key, set()) for key in EXPECTED_INTERPRETATIONS
    }
    if actual_mapping != EXPECTED_RULE_MAPPING:
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)

    if type(documents) is not tuple or len(documents) != EXPECTED_DOCUMENT_COUNT:
        _raise(CandidateSnapshotInputCode.DOCUMENT_CATALOG_INCOHERENT)
    if any(type(item) is not LoadedEditorialDocument for item in documents):
        _raise(CandidateSnapshotInputCode.DOCUMENT_CATALOG_INCOHERENT)
    expected_paths = {
        "manifest.yaml",
        *(item.path for item in manifest.rule_files),
        *(item.path for item in manifest.test_vector_files),
    }
    document_map = {item.source_file: item for item in documents}
    artifact_map = {item.source_file: item for item in report.artifact_digests}
    if (
        len(document_map) != EXPECTED_DOCUMENT_COUNT
        or set(document_map) != expected_paths
        or set(artifact_map) != expected_paths
    ):
        _raise(CandidateSnapshotInputCode.DOCUMENT_CATALOG_INCOHERENT)
    for path in sorted(expected_paths):
        document = document_map[path]
        actual = hashlib.sha256(document.content).hexdigest()
        if not (
            hmac.compare_digest(actual, document.source_sha256)
            and hmac.compare_digest(actual, artifact_map[path].source_sha256)
        ):
            _raise(CandidateSnapshotInputCode.DOCUMENT_CATALOG_INCOHERENT)
    if not hmac.compare_digest(
        document_map["manifest.yaml"].source_sha256, EXPECTED_MANIFEST_SHA256
    ):
        _raise(CandidateSnapshotInputCode.GOLDEN_INVARIANT_MISMATCH)
    return tuple(sorted(documents, key=lambda item: item.source_file))


def _revalidate_outcome(value: object) -> CandidatePreparationOutcome:
    if type(value) is not CandidatePreparationOutcome:
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    try:
        rebuilt = CandidatePreparationOutcome.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    if rebuilt != value:
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    return rebuilt


def _validate_candidate(
    outcome: CandidatePreparationOutcome,
) -> None:
    candidate = outcome.candidate
    if (
        outcome.report.status is not CandidatePreparationStatus.READY
        or candidate is None
        or candidate.status is not CandidateBoundaryStatus.READY_FOR_TEST
    ):
        _raise(CandidateSnapshotInputCode.CANDIDATE_PREPARATION_BLOCKED)
    if (
        outcome.report.pack_id != candidate.pack_id
        or outcome.report.pack_version != candidate.pack_version
    ):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    if (
        candidate.pack_id,
        candidate.pack_version,
        candidate.measure_id,
        candidate.measure_version,
        candidate.draft_pack_semantic_sha256,
    ) != (
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
        EXPECTED_PACK_SEMANTIC_SHA256,
    ):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    if not hmac.compare_digest(
        candidate.artifact_set_sha256, EXPECTED_ARTIFACT_SET_SHA256
    ):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    artifact_counts = Counter(item.artifact_kind for item in candidate.artifacts)
    suite_counts = Counter(item.kind for item in candidate.test_suites)
    rule_cases = sum(
        len(item.test_cases)
        for item in candidate.test_suites
        if item.kind is CandidateSuiteKind.RULE
    )
    aggregate_cases = sum(
        len(item.test_cases)
        for item in candidate.test_suites
        if item.kind is CandidateSuiteKind.AGGREGATE
    )
    if (
        len(candidate.artifacts),
        len(candidate.rules),
        len(candidate.test_suites),
        rule_cases,
        aggregate_cases,
    ) != (36, 17, 18, 102, 26):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    if artifact_counts != Counter(
        {
            CandidateArtifactKind.MANIFEST: 1,
            CandidateArtifactKind.RULE: 17,
            CandidateArtifactKind.RULE_TEST_SUITE: 17,
            CandidateArtifactKind.AGGREGATE_TEST_SUITE: 1,
        }
    ) or suite_counts != Counter(
        {CandidateSuiteKind.RULE: 17, CandidateSuiteKind.AGGREGATE: 1}
    ):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
    manifest_artifact = next(
        item
        for item in candidate.artifacts
        if item.artifact_kind is CandidateArtifactKind.MANIFEST
    )
    if not hmac.compare_digest(
        manifest_artifact.source_sha256, EXPECTED_MANIFEST_SHA256
    ):
        _raise(CandidateSnapshotInputCode.CANDIDATE_OUTCOME_INCOHERENT)
