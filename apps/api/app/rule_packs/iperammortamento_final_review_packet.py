from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import Literal, NoReturn

from pydantic import Field, ValidationError, model_validator

from app.models.approval_governance import (
    ActorKind,
    AssuranceLevel,
    GovernanceModel,
    GovernanceProfile,
    GovernanceRole,
)
from app.models.publication_readiness import PublicationReadinessStatus
from app.models.rule_pack_test import validate_utc_timestamp
from app.rule_packs.candidate_hashes import domain_sha256
from app.rule_packs.iperammortamento_candidate_snapshot import (
    EXPECTED_MEASURE_ID,
    EXPECTED_MEASURE_VERSION,
    EXPECTED_PACK_ID,
    EXPECTED_PACK_VERSION,
)
from app.rule_packs.iperammortamento_publication_readiness import (
    IperammortamentoPublicationReadinessError,
    IperammortamentoPublicationReadinessOutcome,
    validate_iperammortamento_publication_readiness_outcome,
)

PACKET_SCHEMA_VERSION = "afos.iperammortamento-final-review-packet/v0"
PACKET_CONTRACT_VERSION = "afos.iperammortamento-final-review/v0"
PACKET_ARTIFACT_TYPE = "iperammortamento-final-review-packet"
EXPECTED_ACCOUNTABLE_PUBLISHER_ID = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
EXPECTED_AUTOMATED_REVIEWER_ID = "YEPA_RESEARCH_LLM_REVIEWER"
EXPECTED_CANDIDATE_SHA256 = "f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232"
EXPECTED_ARTIFACT_SET_SHA256 = "1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d"
EXPECTED_TEST_REPORT_SHA256 = "8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7"
EXPECTED_EXECUTION_VECTOR_SHA256 = (
    "5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904"
)
EXPECTED_POLICY_SHA256 = "cdce8988e76b00b55555fbbe98057db22d5c0e7a68e509d9ff3b50a396ad30df"
EXPECTED_EVALUATION_SHA256 = "dfc6d9d5f8f697c131782edf341352e9fc7702b93fcdc68b9f6f350370d600e1"
EXPECTED_READINESS_SHA256 = "95601bef009d9852c68661985effcde24e3c099c1a7aa2e7fcfb73cbbeee0326"
EXPECTED_PACKET_SHA256 = "551cf91c952f33524e80bd7e46e39b17b90c3cab17f236bcd51e991c5134d9b4"

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _compare_digest_guarded(
    *,
    phase: str,
    guard: str,
    actual: str,
    expected: str,
) -> bool:
    del phase, guard
    return hmac.compare_digest(actual, expected)


def _compare_public_packet_digest_guarded(
    *,
    phase: str,
    guard: str,
    digest_kind: str,
    actual: str,
    expected: str,
    reason_code: object,
) -> bool:
    del phase, guard, digest_kind, reason_code
    return hmac.compare_digest(actual, expected)


class IperammortamentoFinalReviewReasonCode(StrEnum):
    INPUT_OUTCOME_INCOHERENT = "INPUT_OUTCOME_INCOHERENT"
    EXPECTED_FINGERPRINT_INVALID = "EXPECTED_FINGERPRINT_INVALID"
    CANDIDATE_FINGERPRINT_MISMATCH = "CANDIDATE_FINGERPRINT_MISMATCH"
    ARTIFACT_SET_FINGERPRINT_MISMATCH = "ARTIFACT_SET_FINGERPRINT_MISMATCH"
    REPORT_FINGERPRINT_MISMATCH = "REPORT_FINGERPRINT_MISMATCH"
    EXECUTION_VECTOR_FINGERPRINT_MISMATCH = "EXECUTION_VECTOR_FINGERPRINT_MISMATCH"
    POLICY_FINGERPRINT_MISMATCH = "POLICY_FINGERPRINT_MISMATCH"
    EVALUATION_FINGERPRINT_MISMATCH = "EVALUATION_FINGERPRINT_MISMATCH"
    READINESS_FINGERPRINT_MISMATCH = "READINESS_FINGERPRINT_MISMATCH"
    PACKET_METADATA_INVALID = "PACKET_METADATA_INVALID"
    GOVERNANCE_BINDING_MISMATCH = "GOVERNANCE_BINDING_MISMATCH"
    PACKET_BUILD_FAILED = "PACKET_BUILD_FAILED"
    PACKET_FINGERPRINT_MISMATCH = "PACKET_FINGERPRINT_MISMATCH"


class IperammortamentoFinalReviewPacketError(ValueError):
    def __init__(self, code: IperammortamentoFinalReviewReasonCode) -> None:
        self.code = code
        self.safe_message = code.value.lower().replace("_", " ")
        super().__init__(self.safe_message)


class IperammortamentoFinalReviewPacketV0(GovernanceModel):
    schema_version: Literal[PACKET_SCHEMA_VERSION] = PACKET_SCHEMA_VERSION
    contract_version: Literal[PACKET_CONTRACT_VERSION] = PACKET_CONTRACT_VERSION
    packet_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
    prepared_at: str
    prepared_by: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
    pack_id: Literal[EXPECTED_PACK_ID]
    pack_version: Literal[EXPECTED_PACK_VERSION]
    measure_id: Literal[EXPECTED_MEASURE_ID]
    measure_version: Literal[EXPECTED_MEASURE_VERSION]
    governance_profile: GovernanceProfile
    required_assurance: AssuranceLevel
    accountable_publisher_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
    accountable_publisher_actor_kind: ActorKind
    accountable_publisher_role: GovernanceRole
    automated_reviewer_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
    automated_reviewer_actor_kind: ActorKind
    candidate_sha256: Literal[EXPECTED_CANDIDATE_SHA256]
    artifact_set_sha256: Literal[EXPECTED_ARTIFACT_SET_SHA256]
    test_report_sha256: Literal[EXPECTED_TEST_REPORT_SHA256]
    execution_vector_sha256: Literal[EXPECTED_EXECUTION_VECTOR_SHA256]
    policy_sha256: Literal[EXPECTED_POLICY_SHA256]
    policy_evaluation_sha256: Literal[EXPECTED_EVALUATION_SHA256]
    readiness_sha256: Literal[EXPECTED_READINESS_SHA256]
    readiness_outcome: IperammortamentoPublicationReadinessOutcome
    packet_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_packet(self) -> IperammortamentoFinalReviewPacketV0:
        validate_utc_timestamp(self.prepared_at)
        if (
            self.governance_profile,
            self.required_assurance,
            self.accountable_publisher_id,
            self.accountable_publisher_actor_kind,
            self.accountable_publisher_role,
            self.automated_reviewer_id,
            self.automated_reviewer_actor_kind,
        ) != (
            GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
            AssuranceLevel.HUMAN_CONFIRMED,
            EXPECTED_ACCOUNTABLE_PUBLISHER_ID,
            ActorKind.HUMAN,
            GovernanceRole.ACCOUNTABLE_PUBLISHER,
            EXPECTED_AUTOMATED_REVIEWER_ID,
            ActorKind.AUTOMATED_SYSTEM,
        ):
            raise ValueError("governance binding mismatch")
        if self.readiness_outcome.evaluated_at > self.prepared_at:
            raise ValueError("packet preparation predates readiness evaluation")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_candidate_binding",
            actual=self.candidate_sha256,
            expected=self.readiness_outcome.candidate_sha256,
        ):
            raise ValueError("packet candidate binding mismatch")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_artifact_set_binding",
            actual=self.artifact_set_sha256,
            expected=self.readiness_outcome.artifact_set_sha256,
        ):
            raise ValueError("packet artifact set binding mismatch")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_report_binding",
            actual=self.test_report_sha256,
            expected=self.readiness_outcome.test_report_sha256,
        ):
            raise ValueError("packet report binding mismatch")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_execution_vector_binding",
            actual=self.execution_vector_sha256,
            expected=self.readiness_outcome.execution_vector_sha256,
        ):
            raise ValueError("packet execution vector binding mismatch")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_policy_binding",
            actual=self.policy_sha256,
            expected=self.readiness_outcome.policy_sha256,
        ):
            raise ValueError("packet policy binding mismatch")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_evaluation_binding",
            actual=self.policy_evaluation_sha256,
            expected=self.readiness_outcome.policy_evaluation_sha256,
        ):
            raise ValueError("packet evaluation binding mismatch")
        if not _compare_digest_guarded(
            phase="packet_outcome_binding",
            guard="packet_readiness_binding",
            actual=self.readiness_sha256,
            expected=self.readiness_outcome.readiness_sha256,
        ):
            raise ValueError("packet readiness binding mismatch")
        if (
            self.readiness_outcome.status is not PublicationReadinessStatus.READY_FOR_HUMAN_REVIEW
            or (
                self.pack_id,
                self.pack_version,
                self.measure_id,
                self.measure_version,
            )
            != (
                self.readiness_outcome.pack_id,
                self.readiness_outcome.pack_version,
                self.readiness_outcome.measure_id,
                self.readiness_outcome.measure_version,
            )
        ):
            raise ValueError("packet scope binding mismatch")
        if not hmac.compare_digest(packet_sha256(self), self.packet_sha256):
            raise ValueError("packet hash mismatch")
        return self


def packet_record_projection(**values: object) -> dict[str, object]:
    return {
        key: values[key]
        for key in (
            "schema_version",
            "contract_version",
            "packet_id",
            "prepared_at",
            "prepared_by",
            "pack_id",
            "pack_version",
            "measure_id",
            "measure_version",
            "governance_profile",
            "required_assurance",
            "accountable_publisher_id",
            "accountable_publisher_actor_kind",
            "accountable_publisher_role",
            "automated_reviewer_id",
            "automated_reviewer_actor_kind",
            "candidate_sha256",
            "artifact_set_sha256",
            "test_report_sha256",
            "execution_vector_sha256",
            "policy_sha256",
            "policy_evaluation_sha256",
            "readiness_sha256",
            "readiness_outcome",
        )
    }


def packet_record_sha256(**values: object) -> str:
    return domain_sha256(
        artifact_type=PACKET_ARTIFACT_TYPE,
        schema_version=PACKET_SCHEMA_VERSION,
        payload=packet_record_projection(**values),
    )


def packet_sha256(packet: IperammortamentoFinalReviewPacketV0) -> str:
    return packet_record_sha256(**packet.model_dump(mode="python", exclude={"packet_sha256"}))


def validate_iperammortamento_final_review_packet(
    value: object,
) -> IperammortamentoFinalReviewPacketV0:
    """Strictly revalidate the exact governed PR45 packet without replaying upstream."""
    if type(value) is not IperammortamentoFinalReviewPacketV0:
        _raise(IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT)
    try:
        packet = IperammortamentoFinalReviewPacketV0.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except Exception:
        _raise(IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT)
    try:
        validate_iperammortamento_publication_readiness_outcome(packet.readiness_outcome)
    except Exception:
        _raise(IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="candidate_sha256_golden",
        digest_kind="candidate",
        actual=packet.candidate_sha256,
        expected=EXPECTED_CANDIDATE_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="artifact_set_sha256_golden",
        digest_kind="artifact_set",
        actual=packet.artifact_set_sha256,
        expected=EXPECTED_ARTIFACT_SET_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="test_report_sha256_golden",
        digest_kind="test_report",
        actual=packet.test_report_sha256,
        expected=EXPECTED_TEST_REPORT_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="execution_vector_sha256_golden",
        digest_kind="execution_vector",
        actual=packet.execution_vector_sha256,
        expected=EXPECTED_EXECUTION_VECTOR_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="policy_sha256_golden",
        digest_kind="policy",
        actual=packet.policy_sha256,
        expected=EXPECTED_POLICY_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="policy_evaluation_sha256_golden",
        digest_kind="policy_evaluation",
        actual=packet.policy_evaluation_sha256,
        expected=EXPECTED_EVALUATION_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="readiness_sha256_golden",
        digest_kind="readiness",
        actual=packet.readiness_sha256,
        expected=EXPECTED_READINESS_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    if not _compare_public_packet_digest_guarded(
        phase="public_packet_golden",
        guard="packet_sha256_golden",
        digest_kind="packet",
        actual=packet.packet_sha256,
        expected=EXPECTED_PACKET_SHA256,
        reason_code=IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_FINGERPRINT_MISMATCH)
    return packet


def build_iperammortamento_final_review_packet(
    outcome: IperammortamentoPublicationReadinessOutcome,
    *,
    expected_candidate_sha256: str,
    expected_artifact_set_sha256: str,
    expected_test_report_sha256: str,
    expected_execution_vector_sha256: str,
    expected_policy_sha256: str,
    expected_evaluation_sha256: str,
    expected_readiness_sha256: str,
    packet_id: str,
    prepared_at: str,
    prepared_by: str,
    accountable_publisher_id: str,
    automated_reviewer_id: str,
) -> IperammortamentoFinalReviewPacketV0:
    """Prepare an immutable PR44-only review packet; never review or approve."""
    _validate_expected_fingerprints(
        expected_candidate_sha256,
        expected_artifact_set_sha256,
        expected_test_report_sha256,
        expected_execution_vector_sha256,
        expected_policy_sha256,
        expected_evaluation_sha256,
        expected_readiness_sha256,
    )
    try:
        validated = validate_iperammortamento_publication_readiness_outcome(outcome)
    except IperammortamentoPublicationReadinessError:
        _raise(IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT)

    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_candidate_golden",
        actual=expected_candidate_sha256,
        expected=EXPECTED_CANDIDATE_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.CANDIDATE_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_candidate_expected",
        actual=validated.candidate_sha256,
        expected=expected_candidate_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.CANDIDATE_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_artifact_set_golden",
        actual=expected_artifact_set_sha256,
        expected=EXPECTED_ARTIFACT_SET_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_artifact_set_expected",
        actual=validated.artifact_set_sha256,
        expected=expected_artifact_set_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_report_golden",
        actual=expected_test_report_sha256,
        expected=EXPECTED_TEST_REPORT_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.REPORT_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_report_expected",
        actual=validated.test_report_sha256,
        expected=expected_test_report_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.REPORT_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_execution_vector_golden",
        actual=expected_execution_vector_sha256,
        expected=EXPECTED_EXECUTION_VECTOR_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_execution_vector_expected",
        actual=validated.execution_vector_sha256,
        expected=expected_execution_vector_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_policy_golden",
        actual=expected_policy_sha256,
        expected=EXPECTED_POLICY_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.POLICY_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_policy_expected",
        actual=validated.policy_sha256,
        expected=expected_policy_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.POLICY_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_evaluation_golden",
        actual=expected_evaluation_sha256,
        expected=EXPECTED_EVALUATION_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.EVALUATION_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_evaluation_expected",
        actual=validated.policy_evaluation_sha256,
        expected=expected_evaluation_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.EVALUATION_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="expected_golden",
        guard="expected_readiness_golden",
        actual=expected_readiness_sha256,
        expected=EXPECTED_READINESS_SHA256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.READINESS_FINGERPRINT_MISMATCH)
    if not _compare_digest_guarded(
        phase="outcome_expected",
        guard="outcome_readiness_expected",
        actual=validated.readiness_sha256,
        expected=expected_readiness_sha256,
    ):
        _raise(IperammortamentoFinalReviewReasonCode.READINESS_FINGERPRINT_MISMATCH)
    _validate_packet_metadata(packet_id, prepared_at, prepared_by)
    if validated.evaluated_at > prepared_at:
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_METADATA_INVALID)
    if (
        accountable_publisher_id != EXPECTED_ACCOUNTABLE_PUBLISHER_ID
        or automated_reviewer_id != EXPECTED_AUTOMATED_REVIEWER_ID
    ):
        _raise(IperammortamentoFinalReviewReasonCode.GOVERNANCE_BINDING_MISMATCH)

    values = {
        "schema_version": PACKET_SCHEMA_VERSION,
        "contract_version": PACKET_CONTRACT_VERSION,
        "packet_id": packet_id,
        "prepared_at": prepared_at,
        "prepared_by": prepared_by,
        "pack_id": EXPECTED_PACK_ID,
        "pack_version": EXPECTED_PACK_VERSION,
        "measure_id": EXPECTED_MEASURE_ID,
        "measure_version": EXPECTED_MEASURE_VERSION,
        "governance_profile": GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        "required_assurance": AssuranceLevel.HUMAN_CONFIRMED,
        "accountable_publisher_id": accountable_publisher_id,
        "accountable_publisher_actor_kind": ActorKind.HUMAN,
        "accountable_publisher_role": GovernanceRole.ACCOUNTABLE_PUBLISHER,
        "automated_reviewer_id": automated_reviewer_id,
        "automated_reviewer_actor_kind": ActorKind.AUTOMATED_SYSTEM,
        "candidate_sha256": validated.candidate_sha256,
        "artifact_set_sha256": validated.artifact_set_sha256,
        "test_report_sha256": validated.test_report_sha256,
        "execution_vector_sha256": validated.execution_vector_sha256,
        "policy_sha256": validated.policy_sha256,
        "policy_evaluation_sha256": validated.policy_evaluation_sha256,
        "readiness_sha256": validated.readiness_sha256,
        "readiness_outcome": validated,
    }
    try:
        packet = IperammortamentoFinalReviewPacketV0(
            **values, packet_sha256=packet_record_sha256(**values)
        )
        rebuilt = IperammortamentoFinalReviewPacketV0.model_validate_json(
            packet.model_dump_json(warnings="error")
        )
        if rebuilt != packet:
            _raise(IperammortamentoFinalReviewReasonCode.PACKET_BUILD_FAILED)
        if not hmac.compare_digest(packet_sha256(rebuilt), rebuilt.packet_sha256):
            _raise(IperammortamentoFinalReviewReasonCode.PACKET_BUILD_FAILED)
        return rebuilt
    except IperammortamentoFinalReviewPacketError:
        raise
    except (TypeError, ValueError, ValidationError):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_BUILD_FAILED)


def _validate_expected_fingerprints(*values: object) -> None:
    if any(type(value) is not str or SHA256_RE.fullmatch(value) is None for value in values):
        _raise(IperammortamentoFinalReviewReasonCode.EXPECTED_FINGERPRINT_INVALID)


def _validate_packet_metadata(*values: object) -> None:
    packet_id, prepared_at, prepared_by = values
    if any(
        type(value) is not str or IDENTIFIER_RE.fullmatch(value) is None
        for value in (packet_id, prepared_by)
    ):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_METADATA_INVALID)
    try:
        validate_utc_timestamp(prepared_at)
    except (TypeError, ValueError):
        _raise(IperammortamentoFinalReviewReasonCode.PACKET_METADATA_INVALID)


def _raise(code: IperammortamentoFinalReviewReasonCode) -> NoReturn:
    raise IperammortamentoFinalReviewPacketError(code) from None
