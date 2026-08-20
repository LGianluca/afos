from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from app.models.approval_governance import GovernanceModel
from app.models.governed_evaluation import (
    GovernedEvaluationOutcomeV1,
    GovernedEvaluationSnapshotV1,
    GovernedEvaluationStatus,
    GovernedEvidenceSnapshotV1,
    GovernedResolutionProofV1,
)
from app.models.release import SHA256_PATTERN
from app.rule_packs.governed_evaluation import evaluate_governed_resolved_pack
from app.rule_packs.iperammortamento_governed_registry_runtime import (
    EXPECTED_ACTIVATION_RECORD_ID,
    EXPECTED_MEASURE_ID,
    EXPECTED_MEASURE_VERSION,
    EXPECTED_RESULT_REGISTRY_ID,
    IperammortamentoAuthorizedResolutionOutcomeV1,
)
from app.rule_packs.release_registry_resolution_v2 import (
    RulePackReleaseResolutionRecordV2,
    RulePackReleaseResolutionStatusV2,
)

EXPECTED_ACTIVATED_ENTRY_SHA256 = "2a11e73c3aaae4ed21d83ebd164b85c8d87b19c534a2d4b61c8e6e108773021c"
EXPECTED_ACTIVATED_REGISTRY_SHA256 = (
    "7fcc1316adb0f79fe302734e26f0c64af64ccfb3cf3ea8f044026ef7879fdefe"
)
EXPECTED_ACTIVATION_RECORD_SHA256 = (
    "99d12fe1e5cd0de6807c9639d38c5d92640915ac1dba47cc94a6aa8b16d28425"
)
EXPECTED_RESOLUTION_RECORD_SHA256 = (
    "7030a4c18fc62c33dcf3c25232f5cb995aa1eb2abe134bd9a8aae13b83e96214"
)
EXPECTED_RELEASE_SHA256 = "15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369"
EXPECTED_EXECUTABLE_CATALOG_SHA256 = (
    "547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158"
)
EXPECTED_EXECUTABLE_RULE_PACK_SHA256 = (
    "049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf"
)
SHA256_RE = re.compile(SHA256_PATTERN)


class IperammortamentoGovernedEvaluationReasonCode(StrEnum):
    INPUT_WRAPPER_INCOHERENT = "INPUT_WRAPPER_INCOHERENT"
    PRESENTED_ANCHOR_INVALID = "PRESENTED_ANCHOR_INVALID"
    RESOLUTION_NOT_RESOLVED = "RESOLUTION_NOT_RESOLVED"
    RESOLUTION_NOT_AUTHORIZED = "RESOLUTION_NOT_AUTHORIZED"
    CORE_EXECUTION_FAILED = "CORE_EXECUTION_FAILED"
    CORE_OUTCOME_BLOCKED = "CORE_OUTCOME_BLOCKED"
    CORE_OUTCOME_INCOHERENT = "CORE_OUTCOME_INCOHERENT"


BOUNDARY_MESSAGES = {
    IperammortamentoGovernedEvaluationReasonCode.INPUT_WRAPPER_INCOHERENT: (
        "governed evaluation input wrapper is not coherent"
    ),
    IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID: (
        "a presented governed evaluation anchor is invalid"
    ),
    IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_RESOLVED: (
        "authorized resolution outcome is not resolved"
    ),
    IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED: (
        "resolved executable pack is not authorized for Iperammortamento"
    ),
    IperammortamentoGovernedEvaluationReasonCode.CORE_EXECUTION_FAILED: (
        "governed evaluation core did not complete"
    ),
    IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_BLOCKED: (
        "governed evaluation core returned a blocked outcome"
    ),
    IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT: (
        "governed evaluation core outcome is not coherent"
    ),
}


class IperammortamentoGovernedEvaluationInputV1(GovernanceModel):
    authorized_resolution_outcome: IperammortamentoAuthorizedResolutionOutcomeV1
    evidence_snapshot: GovernedEvidenceSnapshotV1

    @model_validator(mode="after")
    def validate_exact_inputs(self) -> IperammortamentoGovernedEvaluationInputV1:
        if (
            type(self.authorized_resolution_outcome)
            is not IperammortamentoAuthorizedResolutionOutcomeV1
            or type(self.evidence_snapshot) is not GovernedEvidenceSnapshotV1
        ):
            raise ValueError("governed evaluation wrapper requires exact inputs")
        return self


class IperammortamentoGovernedEvaluationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class IperammortamentoGovernedEvaluationOutcomeV1(GovernanceModel):
    schema_version: Literal["afos.iperammortamento-governed-evaluation-outcome/v1"] = (
        "afos.iperammortamento-governed-evaluation-outcome/v1"
    )
    status: IperammortamentoGovernedEvaluationStatus
    snapshot: GovernedEvaluationSnapshotV1 | None
    blocking_reason: IperammortamentoGovernedEvaluationReasonCode | None
    message: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def validate_outcome(self) -> IperammortamentoGovernedEvaluationOutcomeV1:
        if self.status is IperammortamentoGovernedEvaluationStatus.COMPLETED:
            if (
                type(self.snapshot) is not GovernedEvaluationSnapshotV1
                or self.blocking_reason is not None
                or self.message is not None
            ):
                raise ValueError("completed boundary outcome requires only a snapshot")
        elif (
            self.snapshot is not None
            or self.blocking_reason is None
            or self.message != BOUNDARY_MESSAGES[self.blocking_reason]
        ):
            raise ValueError("blocked boundary outcome requires one static reason")
        return self


def evaluate_iperammortamento_governed_snapshot(
    value: IperammortamentoGovernedEvaluationInputV1,
    *,
    expected_activation_record_sha256: str,
    expected_activated_registry_sha256: str,
    expected_activated_registry_entry_sha256: str,
    expected_resolution_record_sha256: str,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
) -> IperammortamentoGovernedEvaluationOutcomeV1:
    try:
        if type(value) is not IperammortamentoGovernedEvaluationInputV1:
            raise TypeError
        wrapper = IperammortamentoGovernedEvaluationInputV1.model_validate_json(
            value.model_dump_json(warnings="error"), strict=True
        )
        if wrapper != value:
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.INPUT_WRAPPER_INCOHERENT)

    anchors = (
        expected_activation_record_sha256,
        expected_activated_registry_sha256,
        expected_activated_registry_entry_sha256,
        expected_resolution_record_sha256,
        expected_release_sha256,
        expected_executable_catalog_sha256,
        expected_executable_rule_pack_sha256,
    )
    if any(type(item) is not str or SHA256_RE.fullmatch(item) is None for item in anchors):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(
        expected_activation_record_sha256, EXPECTED_ACTIVATION_RECORD_SHA256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(
        expected_activated_registry_sha256, EXPECTED_ACTIVATED_REGISTRY_SHA256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(
        expected_activated_registry_entry_sha256, EXPECTED_ACTIVATED_ENTRY_SHA256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(
        expected_resolution_record_sha256, EXPECTED_RESOLUTION_RECORD_SHA256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(expected_release_sha256, EXPECTED_RELEASE_SHA256):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(
        expected_executable_catalog_sha256, EXPECTED_EXECUTABLE_CATALOG_SHA256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)
    if not hmac.compare_digest(
        expected_executable_rule_pack_sha256, EXPECTED_EXECUTABLE_RULE_PACK_SHA256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID)

    resolved = wrapper.authorized_resolution_outcome
    if resolved.status is not RulePackReleaseResolutionStatusV2.RESOLVED:
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_RESOLVED)
    if (
        resolved.executable_rule_pack is None
        or type(resolved.resolution_record) is not RulePackReleaseResolutionRecordV2
        or resolved.not_found_record is not None
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    record = resolved.resolution_record
    pack = resolved.executable_rule_pack
    if not hmac.compare_digest(
        resolved.activation_record_sha256, expected_activation_record_sha256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if not hmac.compare_digest(resolved.registry_sha256, expected_activated_registry_sha256):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if not hmac.compare_digest(
        record.registry_entry_sha256, expected_activated_registry_entry_sha256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if not hmac.compare_digest(record.resolution_sha256, expected_resolution_record_sha256):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if not hmac.compare_digest(pack.release_sha256, expected_release_sha256):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if not hmac.compare_digest(pack.executable_catalog_sha256, expected_executable_catalog_sha256):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if not hmac.compare_digest(
        pack.executable_rule_pack_sha256, expected_executable_rule_pack_sha256
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)
    if (
        resolved.activation_record_id != EXPECTED_ACTIVATION_RECORD_ID
        or resolved.registry_id != EXPECTED_RESULT_REGISTRY_ID
        or record.registry_id != resolved.registry_id
        or (record.measure_id, record.measure_version)
        != (EXPECTED_MEASURE_ID, EXPECTED_MEASURE_VERSION)
        or (pack.measure_id, pack.measure_version)
        != (EXPECTED_MEASURE_ID, EXPECTED_MEASURE_VERSION)
    ):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED)

    proof = GovernedResolutionProofV1(
        activation_record_id=resolved.activation_record_id,
        activation_record_sha256=resolved.activation_record_sha256,
        registry_id=resolved.registry_id,
        registry_sha256=resolved.registry_sha256,
        registry_entry_id=record.registry_entry_id,
        registry_entry_sha256=record.registry_entry_sha256,
        resolution_record=record,
        executable_rule_pack=pack,
    )
    try:
        supplied = evaluate_governed_resolved_pack(proof, wrapper.evidence_snapshot)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.CORE_EXECUTION_FAILED)
    try:
        if type(supplied) is not GovernedEvaluationOutcomeV1:
            raise TypeError
        core_outcome = GovernedEvaluationOutcomeV1.model_validate_json(
            supplied.model_dump_json(warnings="error"), strict=True
        )
        if core_outcome != supplied:
            raise ValueError
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT)
    if core_outcome.status is not GovernedEvaluationStatus.COMPLETED:
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_BLOCKED)
    snapshot = core_outcome.snapshot
    if snapshot is None or not _snapshot_matches(snapshot, proof, wrapper.evidence_snapshot):
        return _blocked(IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT)
    return IperammortamentoGovernedEvaluationOutcomeV1(
        status=IperammortamentoGovernedEvaluationStatus.COMPLETED,
        snapshot=snapshot,
        blocking_reason=None,
        message=None,
    )


def _snapshot_matches(snapshot, proof, evidence) -> bool:
    candidate = snapshot.resolution_proof
    return (
        candidate.activation_record_id == proof.activation_record_id
        and candidate.registry_id == proof.registry_id
        and candidate.registry_entry_id == proof.registry_entry_id
        and candidate.resolution_record.registry_id == proof.resolution_record.registry_id
        and candidate.resolution_record.registry_entry_id
        == proof.resolution_record.registry_entry_id
        and (
            candidate.resolution_record.measure_id,
            candidate.resolution_record.measure_version,
        )
        == (
            proof.resolution_record.measure_id,
            proof.resolution_record.measure_version,
        )
        and snapshot.evidence_snapshot.schema_version == evidence.schema_version
        and hmac.compare_digest(
            snapshot.evidence_snapshot_sha256, evidence.evidence_snapshot_sha256
        )
        and snapshot.context.resolution_as_of == proof.resolution_record.as_of
        and hmac.compare_digest(candidate.activation_record_sha256, proof.activation_record_sha256)
        and hmac.compare_digest(candidate.registry_sha256, proof.registry_sha256)
        and hmac.compare_digest(candidate.registry_entry_sha256, proof.registry_entry_sha256)
        and hmac.compare_digest(
            candidate.resolution_record.resolution_sha256,
            proof.resolution_record.resolution_sha256,
        )
        and hmac.compare_digest(
            candidate.executable_rule_pack.release_sha256,
            proof.executable_rule_pack.release_sha256,
        )
        and hmac.compare_digest(
            candidate.executable_rule_pack.executable_catalog_sha256,
            proof.executable_rule_pack.executable_catalog_sha256,
        )
        and hmac.compare_digest(
            candidate.executable_rule_pack.executable_rule_pack_sha256,
            proof.executable_rule_pack.executable_rule_pack_sha256,
        )
    )


def _blocked(
    reason: IperammortamentoGovernedEvaluationReasonCode,
) -> IperammortamentoGovernedEvaluationOutcomeV1:
    return IperammortamentoGovernedEvaluationOutcomeV1(
        status=IperammortamentoGovernedEvaluationStatus.BLOCKED,
        snapshot=None,
        blocking_reason=reason,
        message=BOUNDARY_MESSAGES[reason],
    )
