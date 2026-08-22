from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import ClassVar, Literal, NoReturn

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.models.publication_policy import (
    CANDIDATE_CONTRACT_VERSION,
    RULE_ENGINE_CONTRACT_VERSION,
    RUNNER_CONTRACT_VERSION,
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyEvidenceSnapshot,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyRuleEvidence,
    PublicationPolicyV0,
)
from app.models.publication_readiness import PublicationReadinessStatus
from app.models.rule_pack_test import validate_utc_timestamp
from app.models.rules import AggregateReasonCode, AggregateState, ReasonCode, RuleState
from app.models.runner import TestRunReport, TestRunReportStatus
from app.rule_packs.candidate_hashes import domain_sha256
from app.rule_packs.iperammortamento_runner import (
    EXPECTED_ARTIFACT_SET_SHA256,
    EXPECTED_CANDIDATE_ID,
    EXPECTED_CANDIDATE_SHA256,
    EXPECTED_EXECUTION_VECTOR_SHA256,
    EXPECTED_MEASURE_ID,
    EXPECTED_MEASURE_VERSION,
    EXPECTED_PACK_ID,
    EXPECTED_PACK_VERSION,
    IperammortamentoRunnerEnvelope,
    IperammortamentoRunnerError,
    IperammortamentoRunnerReasonCode,
    execution_vector_sha256,
    validate_iperammortamento_runner_envelope,
)
from app.rule_packs.publication_policy import evaluate_publication_policy
from app.rule_packs.publication_policy_hashes import (
    publication_policy_projection,
    publication_policy_record_sha256,
)

EXPECTED_RUN_ID = "IT.NAT.IPERAMM2026.RUN.001"
EXPECTED_TEST_REPORT_SHA256 = "8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7"
READINESS_SCHEMA_VERSION = "afos.iperammortamento-publication-readiness/v0"
READINESS_ARTIFACT_TYPE = "iperammortamento-publication-readiness"
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

_BASE_DIRECT_STATES = ("CONFLICT", "FAIL", "PASS", "UNKNOWN")
_BASE_DIRECT_REASONS = (
    "EVIDENCE_CONFLICT",
    "EVIDENCE_NOT_QUALIFIED",
    "MISSING_FACT",
    "PREDICATE_NOT_SATISFIED",
    "PREDICATE_SATISFIED",
)
_APPLICABILITY_DIRECT_STATES = (
    "CONFLICT",
    "FAIL",
    "NOT_APPLICABLE",
    "PASS",
    "UNKNOWN",
)
_APPLICABILITY_DIRECT_REASONS = (
    "APPLICABILITY_NOT_MET",
    "APPLICABILITY_UNDETERMINED",
    *_BASE_DIRECT_REASONS,
)
_TYPE_AWARE_DIRECT_REASONS = (*_BASE_DIRECT_REASONS, "TYPE_MISMATCH")
_APPLICABILITY_TYPE_AWARE_DIRECT_REASONS = (
    *_APPLICABILITY_DIRECT_REASONS,
    "TYPE_MISMATCH",
)

# Independent, immutable PR43 evidence oracle.  It deliberately contains no
# input-derived values: coherent re-hashing cannot turn different evidence into
# the approved golden coverage corpus.
EXPECTED_POLICY_EVIDENCE_STRUCTURE = (
    EXPECTED_CANDIDATE_ID,
    EXPECTED_RUN_ID,
    EXPECTED_PACK_ID,
    EXPECTED_PACK_VERSION,
    EXPECTED_MEASURE_ID,
    EXPECTED_MEASURE_VERSION,
    "PASSED",
    10_000,
    10_000,
    26,
    (
        ("IT.NAT.IPERAMM2026.INV.001", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        ("IT.NAT.IPERAMM2026.INV.002", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        ("IT.NAT.IPERAMM2026.INV.003", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        ("IT.NAT.IPERAMM2026.INV.004", "0.1.0", 6, _BASE_DIRECT_STATES, _TYPE_AWARE_DIRECT_REASONS),
        ("IT.NAT.IPERAMM2026.SUBJ.001", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        (
            "IT.NAT.IPERAMM2026.SUBJ.002.FER",
            "0.1.0",
            9,
            _APPLICABILITY_DIRECT_STATES,
            _APPLICABILITY_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.SUBJ.002.ITALY",
            "0.1.0",
            5,
            _BASE_DIRECT_STATES,
            _BASE_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.SUBJ.002.STRUCTURE",
            "0.1.0",
            5,
            _BASE_DIRECT_STATES,
            _BASE_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.SUBJ.003.PROCEDURE",
            "0.1.0",
            5,
            _BASE_DIRECT_STATES,
            _BASE_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.SUBJ.003.PROCEEDING",
            "0.1.0",
            5,
            _BASE_DIRECT_STATES,
            _BASE_DIRECT_REASONS,
        ),
        ("IT.NAT.IPERAMM2026.SUBJ.004", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        ("IT.NAT.IPERAMM2026.SUBJ.005", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        ("IT.NAT.IPERAMM2026.SUBJ.006", "0.1.0", 5, _BASE_DIRECT_STATES, _BASE_DIRECT_REASONS),
        (
            "IT.NAT.IPERAMM2026.TIME.001.END",
            "0.1.0",
            6,
            _BASE_DIRECT_STATES,
            _TYPE_AWARE_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.TIME.001.FER",
            "0.1.0",
            10,
            _APPLICABILITY_DIRECT_STATES,
            _APPLICABILITY_TYPE_AWARE_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.TIME.001.START",
            "0.1.0",
            6,
            _BASE_DIRECT_STATES,
            _TYPE_AWARE_DIRECT_REASONS,
        ),
        (
            "IT.NAT.IPERAMM2026.TIME.001.TUIR",
            "0.1.0",
            10,
            _APPLICABILITY_DIRECT_STATES,
            _APPLICABILITY_TYPE_AWARE_DIRECT_REASONS,
        ),
    ),
    ("ELIGIBLE", "NOT_DETERMINABLE", "NOT_ELIGIBLE"),
    (
        "ALL_APPLICABLE_RULES_PASSED",
        "HARD_FAIL_PRESENT",
        "UNRESOLVED_RULE_RESULTS",
    ),
)


class IperammortamentoReadinessReasonCode(StrEnum):
    INPUT_ENVELOPE_INCOHERENT = "INPUT_ENVELOPE_INCOHERENT"
    CANDIDATE_FINGERPRINT_MISMATCH = "CANDIDATE_FINGERPRINT_MISMATCH"
    ARTIFACT_SET_FINGERPRINT_MISMATCH = "ARTIFACT_SET_FINGERPRINT_MISMATCH"
    TEST_REPORT_FINGERPRINT_MISMATCH = "TEST_REPORT_FINGERPRINT_MISMATCH"
    EXECUTION_VECTOR_FINGERPRINT_MISMATCH = "EXECUTION_VECTOR_FINGERPRINT_MISMATCH"
    UPSTREAM_NOT_READY = "UPSTREAM_NOT_READY"
    EXPECTED_CANDIDATE_ID_INVALID = "EXPECTED_CANDIDATE_ID_INVALID"
    EXPECTED_CANDIDATE_SHA256_INVALID = "EXPECTED_CANDIDATE_SHA256_INVALID"
    EXPECTED_RUN_ID_INVALID = "EXPECTED_RUN_ID_INVALID"
    EXPECTED_TEST_REPORT_SHA256_INVALID = "EXPECTED_TEST_REPORT_SHA256_INVALID"
    EXPECTED_RUN_METADATA_INVALID = "EXPECTED_RUN_METADATA_INVALID"
    CANDIDATE_ID_MISMATCH = "CANDIDATE_ID_MISMATCH"
    CANDIDATE_SHA256_MISMATCH = "CANDIDATE_SHA256_MISMATCH"
    RUN_ID_MISMATCH = "RUN_ID_MISMATCH"
    TEST_REPORT_SHA256_MISMATCH = "TEST_REPORT_SHA256_MISMATCH"
    RUN_METADATA_MISMATCH = "RUN_METADATA_MISMATCH"
    EVALUATION_METADATA_INVALID = "EVALUATION_METADATA_INVALID"
    MEASURE_INVARIANT_MISMATCH = "MEASURE_INVARIANT_MISMATCH"
    PUBLICATION_POLICY_EXECUTION_FAILED = "PUBLICATION_POLICY_EXECUTION_FAILED"
    PUBLICATION_POLICY_OUTCOME_INCOHERENT = "PUBLICATION_POLICY_OUTCOME_INCOHERENT"
    PUBLICATION_POLICY_BLOCKED = "PUBLICATION_POLICY_BLOCKED"
    PUBLICATION_POLICY_NOT_SATISFIED = "PUBLICATION_POLICY_NOT_SATISFIED"
    PUBLICATION_POLICY_BINDING_MISMATCH = "PUBLICATION_POLICY_BINDING_MISMATCH"
    POLICY_EVIDENCE_BINDING_MISMATCH = "POLICY_EVIDENCE_BINDING_MISMATCH"
    READINESS_OUTCOME_INCOHERENT = "READINESS_OUTCOME_INCOHERENT"


class IperammortamentoPublicationReadinessError(ValueError):
    def __init__(self, code: IperammortamentoReadinessReasonCode) -> None:
        self.code = code
        self.safe_message = code.value.lower().replace("_", " ")
        super().__init__(self.safe_message)


class IperammortamentoPublicationReadinessOutcome(BaseModel):
    __test__: ClassVar[bool] = False
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )

    schema_version: Literal[READINESS_SCHEMA_VERSION] = READINESS_SCHEMA_VERSION
    status: Literal[PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW]
    pack_id: Literal[EXPECTED_PACK_ID]
    pack_version: Literal[EXPECTED_PACK_VERSION]
    measure_id: Literal[EXPECTED_MEASURE_ID]
    measure_version: Literal[EXPECTED_MEASURE_VERSION]
    candidate_id: Literal[EXPECTED_CANDIDATE_ID]
    candidate_sha256: Literal[EXPECTED_CANDIDATE_SHA256]
    artifact_set_sha256: Literal[EXPECTED_ARTIFACT_SET_SHA256]
    run_id: Literal[EXPECTED_RUN_ID]
    test_report_sha256: Literal[EXPECTED_TEST_REPORT_SHA256]
    execution_vector_sha256: Literal[EXPECTED_EXECUTION_VECTOR_SHA256]
    evaluation_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
    evaluated_at: str
    evaluated_by: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
    policy_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    policy_evaluation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    publication_policy_outcome: PublicationPolicyOutcome
    readiness_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_outcome(self) -> IperammortamentoPublicationReadinessOutcome:
        validate_utc_timestamp(self.evaluated_at)
        generic = self.publication_policy_outcome
        evaluation = generic.evaluation
        if (
            generic.status is not PublicationPolicyOutcomeStatus.COMPLETED
            or evaluation is None
            or generic.blocking_findings
            or evaluation.decision is not PublicationPolicyDecision.SATISFIED
            or evaluation.violations
            or evaluation.evaluation_id != self.evaluation_id
            or evaluation.evaluated_at != self.evaluated_at
            or evaluation.evaluated_by != self.evaluated_by
            or not hmac.compare_digest(evaluation.candidate_sha256, self.candidate_sha256)
            or not hmac.compare_digest(
                evaluation.test_report_sha256,
                self.test_report_sha256,
            )
            or not hmac.compare_digest(evaluation.policy_sha256, self.policy_sha256)
            or not hmac.compare_digest(
                evaluation.policy_evaluation_sha256,
                self.policy_evaluation_sha256,
            )
        ):
            raise ValueError("readiness and publication policy outcome are inconsistent")
        if not hmac.compare_digest(readiness_sha256(self), self.readiness_sha256):
            raise ValueError("readiness hash mismatch")
        return self


def build_iperammortamento_publication_policy() -> PublicationPolicyV0:
    values = {
        "schema_version": "afos.publication-policy/v0",
        "policy_id": "IT.NAT.IPERAMM2026.PUBLICATION.READINESS",
        "policy_version": "0.1.0",
        "candidate_contract_version": CANDIDATE_CONTRACT_VERSION,
        "runner_contract_version": RUNNER_CONTRACT_VERSION,
        "rule_engine_contract_version": RULE_ENGINE_CONTRACT_VERSION,
        "require_test_report_passed": True,
        "minimum_direct_coverage_basis_points": 10_000,
        "minimum_execution_coverage_basis_points": 10_000,
        "minimum_direct_cases_per_rule": 5,
        "minimum_aggregate_case_count": 26,
        "required_direct_rule_states_per_rule": (
            RuleState.CONFLICT,
            RuleState.FAIL,
            RuleState.PASS,
            RuleState.UNKNOWN,
        ),
        "required_direct_reason_codes_per_rule": (
            ReasonCode.EVIDENCE_CONFLICT,
            ReasonCode.EVIDENCE_NOT_QUALIFIED,
            ReasonCode.MISSING_FACT,
            ReasonCode.PREDICATE_NOT_SATISFIED,
            ReasonCode.PREDICATE_SATISFIED,
        ),
        "required_aggregate_states": (
            AggregateState.ELIGIBLE,
            AggregateState.NOT_DETERMINABLE,
            AggregateState.NOT_ELIGIBLE,
        ),
        "required_aggregate_reason_codes": (
            AggregateReasonCode.ALL_APPLICABLE_RULES_PASSED,
            AggregateReasonCode.HARD_FAIL_PRESENT,
            AggregateReasonCode.UNRESOLVED_RULE_RESULTS,
        ),
        "target_pack_id": EXPECTED_PACK_ID,
        "target_pack_version": EXPECTED_PACK_VERSION,
        "target_measure_id": EXPECTED_MEASURE_ID,
        "target_measure_version": EXPECTED_MEASURE_VERSION,
    }
    digest = publication_policy_record_sha256(**values)
    return PublicationPolicyV0(**values, policy_sha256=digest)  # type: ignore[arg-type]


_EXPECTED_PUBLICATION_POLICY = build_iperammortamento_publication_policy()


def build_iperammortamento_publication_readiness(
    envelope: IperammortamentoRunnerEnvelope,
    *,
    expected_candidate_id: str,
    expected_candidate_sha256: str,
    expected_run_id: str,
    expected_test_report_sha256: str,
    expected_executed_at: str,
    expected_executed_by: str,
    evaluation_id: str,
    evaluated_at: str,
    evaluated_by: str,
) -> IperammortamentoPublicationReadinessOutcome:
    """Evaluate one serialized PR43 envelope; never read, run, publish, or persist."""
    validated = _round_trip_envelope(envelope)
    try:
        validated = validate_iperammortamento_runner_envelope(
            validated,
            expected_run_id=expected_run_id,
            expected_executed_at=expected_executed_at,
            expected_executed_by=expected_executed_by,
        )
    except IperammortamentoRunnerError as error:
        _raise(_map_runner_error(error.code))
    _validate_external_anchors(
        validated,
        expected_candidate_id=expected_candidate_id,
        expected_candidate_sha256=expected_candidate_sha256,
        expected_run_id=expected_run_id,
        expected_test_report_sha256=expected_test_report_sha256,
        expected_executed_at=expected_executed_at,
        expected_executed_by=expected_executed_by,
        evaluation_id=evaluation_id,
        evaluated_at=evaluated_at,
        evaluated_by=evaluated_by,
    )
    _validate_measure_invariants(validated)
    policy = build_iperammortamento_publication_policy()
    try:
        supplied: object = evaluate_publication_policy(
            validated.candidate,
            validated.test_report,
            policy,
            evaluation_id=evaluation_id,
            evaluated_at=evaluated_at,
            evaluated_by=evaluated_by,
        )
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_EXECUTION_FAILED)
    generic = _round_trip_policy_outcome(supplied)
    evaluation = _validate_policy_outcome(
        generic,
        validated,
        policy,
        evaluation_id=evaluation_id,
        evaluated_at=evaluated_at,
        evaluated_by=evaluated_by,
    )
    values = {
        "status": PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW,
        "pack_id": EXPECTED_PACK_ID,
        "pack_version": EXPECTED_PACK_VERSION,
        "measure_id": EXPECTED_MEASURE_ID,
        "measure_version": EXPECTED_MEASURE_VERSION,
        "candidate_id": EXPECTED_CANDIDATE_ID,
        "candidate_sha256": EXPECTED_CANDIDATE_SHA256,
        "artifact_set_sha256": EXPECTED_ARTIFACT_SET_SHA256,
        "run_id": EXPECTED_RUN_ID,
        "test_report_sha256": EXPECTED_TEST_REPORT_SHA256,
        "execution_vector_sha256": EXPECTED_EXECUTION_VECTOR_SHA256,
        "evaluation_id": evaluation_id,
        "evaluated_at": evaluated_at,
        "evaluated_by": evaluated_by,
        "policy_sha256": policy.policy_sha256,
        "policy_evaluation_sha256": evaluation.policy_evaluation_sha256,
        "publication_policy_outcome": generic,
    }
    try:
        digest = readiness_record_sha256(**values)
        outcome = IperammortamentoPublicationReadinessOutcome(
            **values,
            readiness_sha256=digest,  # type: ignore[arg-type]
        )
    except (TypeError, ValueError, ValidationError):
        _raise(IperammortamentoReadinessReasonCode.READINESS_OUTCOME_INCOHERENT)
    return _validate_publication_readiness_outcome(outcome)


def readiness_record_projection(**values: object) -> dict[str, object]:
    return {
        "schema_version": values.get("schema_version", READINESS_SCHEMA_VERSION),
        "status": values["status"],
        "pack_id": values["pack_id"],
        "pack_version": values["pack_version"],
        "measure_id": values["measure_id"],
        "measure_version": values["measure_version"],
        "candidate_id": values["candidate_id"],
        "candidate_sha256": values["candidate_sha256"],
        "artifact_set_sha256": values["artifact_set_sha256"],
        "run_id": values["run_id"],
        "test_report_sha256": values["test_report_sha256"],
        "execution_vector_sha256": values["execution_vector_sha256"],
        "evaluation_id": values["evaluation_id"],
        "evaluated_at": values["evaluated_at"],
        "evaluated_by": values["evaluated_by"],
        "policy_sha256": values["policy_sha256"],
        "policy_evaluation_sha256": values["policy_evaluation_sha256"],
    }


def readiness_record_sha256(**values: object) -> str:
    return domain_sha256(
        artifact_type=READINESS_ARTIFACT_TYPE,
        schema_version=READINESS_SCHEMA_VERSION,
        payload=readiness_record_projection(**values),
    )


def readiness_sha256(outcome: IperammortamentoPublicationReadinessOutcome) -> str:
    return readiness_record_sha256(
        **outcome.model_dump(
            mode="python",
            exclude={"readiness_sha256", "publication_policy_outcome"},
        )
    )


def _compare_digest_guarded(
    *,
    phase: str,
    guard: str,
    actual: str,
    expected: str,
) -> bool:
    del phase, guard
    return hmac.compare_digest(actual, expected)


def validate_iperammortamento_publication_readiness_outcome(
    value: object,
) -> IperammortamentoPublicationReadinessOutcome:
    """Strictly revalidate one serialized PR44 outcome without replaying upstream."""
    return _validate_publication_readiness_outcome(value)


def _validate_publication_readiness_outcome(
    value: object,
) -> IperammortamentoPublicationReadinessOutcome:
    """Apply the same complete fail-closed validation to all callers."""
    if type(value) is not IperammortamentoPublicationReadinessOutcome:
        _raise(IperammortamentoReadinessReasonCode.READINESS_OUTCOME_INCOHERENT)
    try:
        outcome = IperammortamentoPublicationReadinessOutcome.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(IperammortamentoReadinessReasonCode.READINESS_OUTCOME_INCOHERENT)
    if outcome != value:
        _raise(IperammortamentoReadinessReasonCode.READINESS_OUTCOME_INCOHERENT)
    generic = outcome.publication_policy_outcome
    evaluation = generic.evaluation
    if (
        outcome.status is not PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
        or generic.status is not PublicationPolicyOutcomeStatus.COMPLETED
        or evaluation is None
    ):
        _raise(IperammortamentoReadinessReasonCode.UPSTREAM_NOT_READY)
    if evaluation.decision is not PublicationPolicyDecision.SATISFIED or evaluation.violations:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_NOT_SATISFIED)

    expected_policy = _EXPECTED_PUBLICATION_POLICY
    ordinary_identity = (
        EXPECTED_CANDIDATE_ID,
        EXPECTED_RUN_ID,
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
    )
    evidence = evaluation.evidence
    if (
        (
            outcome.candidate_id,
            outcome.run_id,
            outcome.pack_id,
            outcome.pack_version,
            outcome.measure_id,
            outcome.measure_version,
        )
        != ordinary_identity
        or (
            evaluation.candidate_id,
            evaluation.test_run_id,
            evaluation.pack_id,
            evaluation.pack_version,
            evaluation.measure_id,
            evaluation.measure_version,
        )
        != ordinary_identity
        or (
            evidence.candidate_id,
            evidence.test_run_id,
            evidence.pack_id,
            evidence.pack_version,
            evidence.measure_id,
            evidence.measure_version,
        )
        != ordinary_identity
        or publication_policy_projection(evaluation.policy)
        != publication_policy_projection(expected_policy)
        or (
            evaluation.evaluation_id,
            evaluation.evaluated_at,
            evaluation.evaluated_by,
        )
        != (outcome.evaluation_id, outcome.evaluated_at, outcome.evaluated_by)
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if _policy_evidence_structure(evidence) != EXPECTED_POLICY_EVIDENCE_STRUCTURE:
        _raise(IperammortamentoReadinessReasonCode.POLICY_EVIDENCE_BINDING_MISMATCH)

    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_candidate_golden",
        actual=outcome.candidate_sha256,
        expected=EXPECTED_CANDIDATE_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.CANDIDATE_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_artifact_set_golden",
        actual=outcome.artifact_set_sha256,
        expected=EXPECTED_ARTIFACT_SET_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_report_golden",
        actual=outcome.test_report_sha256,
        expected=EXPECTED_TEST_REPORT_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.TEST_REPORT_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_execution_vector_golden",
        actual=outcome.execution_vector_sha256,
        expected=EXPECTED_EXECUTION_VECTOR_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_policy_expected",
        actual=outcome.policy_sha256,
        expected=expected_policy.policy_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_evaluation_candidate_binding",
        actual=evaluation.candidate_sha256,
        expected=outcome.candidate_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_evidence_candidate_binding",
        actual=evidence.candidate_sha256,
        expected=outcome.candidate_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_evaluation_report_binding",
        actual=evaluation.test_report_sha256,
        expected=outcome.test_report_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_evidence_report_binding",
        actual=evidence.test_report_sha256,
        expected=outcome.test_report_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_evaluation_policy_binding",
        actual=evaluation.policy_sha256,
        expected=outcome.policy_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="full_validator",
        guard="full_evaluation_sha_binding",
        actual=evaluation.policy_evaluation_sha256,
        expected=outcome.policy_evaluation_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    return outcome


def _round_trip_envelope(value: object) -> IperammortamentoRunnerEnvelope:
    if type(value) is not IperammortamentoRunnerEnvelope:
        _raise(IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT)
    try:
        rebuilt = IperammortamentoRunnerEnvelope.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT)
    # Schema/serialization stability only; this is not a digest security check.
    # Every authoritative digest comparison is performed separately below with
    # hmac.compare_digest.
    if rebuilt != value:
        _raise(IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT)
    return rebuilt


def _validate_external_anchors(
    envelope: IperammortamentoRunnerEnvelope,
    **values: object,
) -> None:
    identifier_fields = {
        "expected_candidate_id": IperammortamentoReadinessReasonCode.EXPECTED_CANDIDATE_ID_INVALID,
        "expected_run_id": IperammortamentoReadinessReasonCode.EXPECTED_RUN_ID_INVALID,
        "expected_executed_by": (IperammortamentoReadinessReasonCode.EXPECTED_RUN_METADATA_INVALID),
        "evaluation_id": IperammortamentoReadinessReasonCode.EVALUATION_METADATA_INVALID,
        "evaluated_by": IperammortamentoReadinessReasonCode.EVALUATION_METADATA_INVALID,
    }
    fingerprint_format_fields = {
        "expected_candidate_sha256": (
            IperammortamentoReadinessReasonCode.EXPECTED_CANDIDATE_SHA256_INVALID
        ),
        "expected_test_report_sha256": (
            IperammortamentoReadinessReasonCode.EXPECTED_TEST_REPORT_SHA256_INVALID
        ),
    }
    for name, code in identifier_fields.items():
        value = values[name]
        if type(value) is not str or IDENTIFIER_RE.fullmatch(value) is None:
            _raise(code)
    for name, code in fingerprint_format_fields.items():
        value = values[name]
        if type(value) is not str or SHA256_RE.fullmatch(value) is None:
            _raise(code)
    try:
        validate_utc_timestamp(values["evaluated_at"])
        validate_utc_timestamp(values["expected_executed_at"])
    except (TypeError, ValueError):
        _raise(IperammortamentoReadinessReasonCode.EVALUATION_METADATA_INVALID)
    if envelope.candidate.candidate_id != values["expected_candidate_id"]:
        _raise(IperammortamentoReadinessReasonCode.CANDIDATE_ID_MISMATCH)
    if not _compare_digest_guarded(
        phase="pre_policy_anchor",
        guard="expected_candidate_sha",
        actual=envelope.candidate.candidate_sha256,
        expected=values["expected_candidate_sha256"],  # type: ignore[arg-type]
    ):
        _raise(IperammortamentoReadinessReasonCode.CANDIDATE_SHA256_MISMATCH)
    if envelope.test_report.run_id != values["expected_run_id"]:
        _raise(IperammortamentoReadinessReasonCode.RUN_ID_MISMATCH)
    if not _compare_digest_guarded(
        phase="pre_policy_anchor",
        guard="expected_report_sha",
        actual=envelope.test_report.test_report_sha256,
        expected=values["expected_test_report_sha256"],  # type: ignore[arg-type]
    ):
        _raise(IperammortamentoReadinessReasonCode.TEST_REPORT_SHA256_MISMATCH)
    if envelope.test_report.executed_at != values["expected_executed_at"]:
        _raise(IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH)
    if envelope.test_report.executed_by != values["expected_executed_by"]:
        _raise(IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH)


def _validate_measure_invariants(envelope: IperammortamentoRunnerEnvelope) -> None:
    candidate = envelope.candidate
    report = envelope.test_report
    if not _compare_digest_guarded(
        phase="pre_policy_golden",
        guard="golden_candidate_sha",
        actual=candidate.candidate_sha256,
        expected=EXPECTED_CANDIDATE_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.CANDIDATE_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="pre_policy_golden",
        guard="golden_artifact_set_sha",
        actual=candidate.artifact_set_sha256,
        expected=EXPECTED_ARTIFACT_SET_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="pre_policy_golden",
        guard="golden_report_sha",
        actual=report.test_report_sha256,
        expected=EXPECTED_TEST_REPORT_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.TEST_REPORT_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="pre_policy_golden",
        guard="golden_execution_vector_sha",
        actual=execution_vector_sha256(report),
        expected=EXPECTED_EXECUTION_VECTOR_SHA256,
    ):
        _raise(IperammortamentoReadinessReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH)
    if (
        candidate.candidate_id != EXPECTED_CANDIDATE_ID
        or report.run_id != EXPECTED_RUN_ID
        or report.status is not TestRunReportStatus.PASSED
    ):
        _raise(IperammortamentoReadinessReasonCode.MEASURE_INVARIANT_MISMATCH)


def _round_trip_policy_outcome(value: object) -> PublicationPolicyOutcome:
    if type(value) is not PublicationPolicyOutcome:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_OUTCOME_INCOHERENT)
    try:
        rebuilt = PublicationPolicyOutcome.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_OUTCOME_INCOHERENT)
    # Schema/serialization stability only. The shared full validator performs the
    # authoritative cross-artifact digest guards once for both public entry paths.
    if rebuilt != value:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_OUTCOME_INCOHERENT)
    return rebuilt


def _validate_policy_outcome(
    outcome: PublicationPolicyOutcome,
    envelope: IperammortamentoRunnerEnvelope,
    policy: PublicationPolicyV0,
    *,
    evaluation_id: str,
    evaluated_at: str,
    evaluated_by: str,
) -> PublicationPolicyEvaluation:
    if outcome.status is not PublicationPolicyOutcomeStatus.COMPLETED:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BLOCKED)
    evaluation = outcome.evaluation
    if evaluation is None:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_OUTCOME_INCOHERENT)
    if evaluation.decision is not PublicationPolicyDecision.SATISFIED or evaluation.violations:
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_NOT_SATISFIED)
    report = envelope.test_report
    evidence = evaluation.evidence
    ordinary_identity = (
        envelope.candidate.candidate_id,
        report.run_id,
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
    )
    if (
        (
            evaluation.candidate_id,
            evaluation.test_run_id,
            evaluation.pack_id,
            evaluation.pack_version,
            evaluation.measure_id,
            evaluation.measure_version,
        )
        != ordinary_identity
        or (
            evidence.candidate_id,
            evidence.test_run_id,
            evidence.pack_id,
            evidence.pack_version,
            evidence.measure_id,
            evidence.measure_version,
        )
        != ordinary_identity
        or (evaluation.evaluation_id, evaluation.evaluated_at, evaluation.evaluated_by)
        != (evaluation_id, evaluated_at, evaluated_by)
        or publication_policy_projection(evaluation.policy) != publication_policy_projection(policy)
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="post_policy_binding",
        guard="evaluation_candidate_binding",
        actual=evaluation.candidate_sha256,
        expected=envelope.candidate.candidate_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="post_policy_binding",
        guard="evidence_candidate_binding",
        actual=evidence.candidate_sha256,
        expected=envelope.candidate.candidate_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="post_policy_binding",
        guard="evaluation_report_binding",
        actual=evaluation.test_report_sha256,
        expected=report.test_report_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _compare_digest_guarded(
        phase="post_policy_binding",
        guard="evidence_report_binding",
        actual=evidence.test_report_sha256,
        expected=report.test_report_sha256,
    ):
        _raise(IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH)
    if not _policy_evidence_bound(evidence, report):
        _raise(IperammortamentoReadinessReasonCode.POLICY_EVIDENCE_BINDING_MISMATCH)
    return evaluation


def _expected_policy_evidence(report: TestRunReport) -> PublicationPolicyEvidenceSnapshot:
    """Derive the complete measure-specific policy evidence from the validated report."""
    per_rule: list[PublicationPolicyRuleEvidence] = []
    for identity in report.candidate_rules:
        direct = tuple(
            item
            for item in report.rule_case_results
            if (item.rule_id, item.rule_version) == (identity.rule_id, identity.rule_version)
        )
        per_rule.append(
            PublicationPolicyRuleEvidence(
                rule_id=identity.rule_id,
                rule_version=identity.rule_version,
                direct_case_count=len(direct),
                direct_rule_states=tuple(
                    sorted(
                        {item.actual_result.state for item in direct},
                        key=lambda item: item.value,
                    )
                ),
                direct_reason_codes=tuple(
                    sorted(
                        {item.actual_result.reason_code for item in direct},
                        key=lambda item: item.value,
                    )
                ),
            )
        )
    summary = report.coverage.summary
    return PublicationPolicyEvidenceSnapshot(
        candidate_id=report.candidate_id,
        candidate_sha256=report.candidate_sha256,
        test_run_id=report.run_id,
        test_report_sha256=report.test_report_sha256,
        pack_id=report.pack_id,
        pack_version=report.pack_version,
        measure_id=report.measure_id,
        measure_version=report.measure_version,
        test_report_status=report.status,
        direct_coverage_basis_points=summary.direct_coverage_basis_points,
        execution_coverage_basis_points=summary.execution_coverage_basis_points,
        aggregate_case_count=len(report.aggregate_case_results),
        per_rule=tuple(per_rule),
        aggregate_states=tuple(
            sorted(
                {item.actual_result.aggregate_state for item in report.aggregate_case_results},
                key=lambda item: item.value,
            )
        ),
        aggregate_reason_codes=tuple(
            sorted(
                {
                    item.actual_result.aggregate_reason_code
                    for item in report.aggregate_case_results
                },
                key=lambda item: item.value,
            )
        ),
    )


def _policy_evidence_bound(
    supplied: PublicationPolicyEvidenceSnapshot,
    report: TestRunReport,
) -> bool:
    expected = _expected_policy_evidence(report)
    supplied_rules = {
        (item.rule_id, item.rule_version): (
            item.direct_case_count,
            frozenset(item.direct_rule_states),
            frozenset(item.direct_reason_codes),
        )
        for item in supplied.per_rule
    }
    expected_rules = {
        (item.rule_id, item.rule_version): (
            item.direct_case_count,
            frozenset(item.direct_rule_states),
            frozenset(item.direct_reason_codes),
        )
        for item in expected.per_rule
    }
    return (
        len(supplied_rules) == len(supplied.per_rule)
        and supplied_rules == expected_rules
        and (
            supplied.candidate_id,
            supplied.test_run_id,
            supplied.pack_id,
            supplied.pack_version,
            supplied.measure_id,
            supplied.measure_version,
            supplied.test_report_status,
            supplied.direct_coverage_basis_points,
            supplied.execution_coverage_basis_points,
            supplied.aggregate_case_count,
        )
        == (
            expected.candidate_id,
            expected.test_run_id,
            expected.pack_id,
            expected.pack_version,
            expected.measure_id,
            expected.measure_version,
            expected.test_report_status,
            expected.direct_coverage_basis_points,
            expected.execution_coverage_basis_points,
            expected.aggregate_case_count,
        )
        and frozenset(supplied.aggregate_states) == frozenset(expected.aggregate_states)
        and frozenset(supplied.aggregate_reason_codes) == frozenset(expected.aggregate_reason_codes)
    )


def _policy_evidence_structure(
    evidence: PublicationPolicyEvidenceSnapshot,
) -> tuple[object, ...]:
    return (
        evidence.candidate_id,
        evidence.test_run_id,
        evidence.pack_id,
        evidence.pack_version,
        evidence.measure_id,
        evidence.measure_version,
        evidence.test_report_status.value,
        evidence.direct_coverage_basis_points,
        evidence.execution_coverage_basis_points,
        evidence.aggregate_case_count,
        tuple(
            (
                item.rule_id,
                item.rule_version,
                item.direct_case_count,
                tuple(state.value for state in item.direct_rule_states),
                tuple(reason.value for reason in item.direct_reason_codes),
            )
            for item in evidence.per_rule
        ),
        tuple(state.value for state in evidence.aggregate_states),
        tuple(reason.value for reason in evidence.aggregate_reason_codes),
    )


def _map_runner_error(
    code: IperammortamentoRunnerReasonCode,
) -> IperammortamentoReadinessReasonCode:
    return {
        IperammortamentoRunnerReasonCode.CANDIDATE_GOLDEN_MISMATCH: (
            IperammortamentoReadinessReasonCode.CANDIDATE_FINGERPRINT_MISMATCH
        ),
        IperammortamentoRunnerReasonCode.ARTIFACT_SET_MISMATCH: (
            IperammortamentoReadinessReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH
        ),
        IperammortamentoRunnerReasonCode.TEST_REPORT_SHA256_MISMATCH: (
            IperammortamentoReadinessReasonCode.TEST_REPORT_FINGERPRINT_MISMATCH
        ),
        IperammortamentoRunnerReasonCode.EXECUTION_VECTOR_MISMATCH: (
            IperammortamentoReadinessReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH
        ),
        IperammortamentoRunnerReasonCode.REPORT_NOT_PASSED: (
            IperammortamentoReadinessReasonCode.UPSTREAM_NOT_READY
        ),
        IperammortamentoRunnerReasonCode.RUN_METADATA_INVALID: (
            IperammortamentoReadinessReasonCode.EXPECTED_RUN_METADATA_INVALID
        ),
        IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH: (
            IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH
        ),
    }.get(code, IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT)


def _raise(code: IperammortamentoReadinessReasonCode) -> NoReturn:
    raise IperammortamentoPublicationReadinessError(code) from None
