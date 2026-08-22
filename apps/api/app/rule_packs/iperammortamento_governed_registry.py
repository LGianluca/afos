from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import NoReturn

from pydantic import model_validator

from app.models.approval_governance import (
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceModel,
    GovernanceProfile,
)
from app.models.release import PublicationReleaseOutcomeStatus
from app.models.release_governance import PublicationReleaseOutcomeV1
from app.models.release_registry import RulePackReleaseActivationStatus
from app.models.rule_pack_test import validate_utc_timestamp
from app.rule_packs.iperammortamento_publication_approval import (
    IperammortamentoPublicationApprovalOutcomeV1,
)
from app.rule_packs.iperammortamento_publication_release import (
    IperammortamentoPublicationReleaseError,
    validate_iperammortamento_publication_release_outcome,
)
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryV2,
    build_governed_registry_genesis_v2,
    parse_registry_v2_utc_timestamp,
)

EXPECTED_MEASURE_ID = "IT.NAT.IPERAMM2026"
EXPECTED_MEASURE_VERSION = "LEGAL_BASELINE_2026-07-20"
EXPECTED_PACK_ID = "IT.NAT.IPERAMM2026"
EXPECTED_PACK_VERSION = "0.3.0"
EXPECTED_RELEASE_ID = "IT.NAT.IPERAMM2026.0.3.0.RELEASE.001"
EXPECTED_REGISTRY_ENTRY_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY-ENTRY.001"
EXPECTED_REGISTRY_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY.001"
EXPECTED_REGISTERED_AT = "2026-08-18T16:40:00Z"
EXPECTED_RELEASE_SHA256 = "15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369"
EXPECTED_EXECUTABLE_CATALOG_SHA256 = (
    "547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158"
)
EXPECTED_EXECUTABLE_RULE_PACK_SHA256 = (
    "049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf"
)
IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class IperammortamentoGovernedRegistryReasonCode(StrEnum):
    INPUT_WRAPPER_INCOHERENT = "INPUT_WRAPPER_INCOHERENT"
    RELEASE_BOUNDARY_INCOHERENT = "RELEASE_BOUNDARY_INCOHERENT"
    RELEASE_BOUNDARY_EXECUTION_FAILED = "RELEASE_BOUNDARY_EXECUTION_FAILED"
    RELEASE_NOT_REGISTRABLE = "RELEASE_NOT_REGISTRABLE"
    REGISTRATION_METADATA_INVALID = "REGISTRATION_METADATA_INVALID"
    RELEASE_FINGERPRINT_MISMATCH = "RELEASE_FINGERPRINT_MISMATCH"
    EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH = "EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH"
    EXECUTABLE_PACK_FINGERPRINT_MISMATCH = "EXECUTABLE_PACK_FINGERPRINT_MISMATCH"
    REGISTRY_CORE_EXECUTION_FAILED = "REGISTRY_CORE_EXECUTION_FAILED"
    REGISTRY_OUTCOME_INCOHERENT = "REGISTRY_OUTCOME_INCOHERENT"
    UNAUTHORIZED_ACTIVATION = "UNAUTHORIZED_ACTIVATION"
    REGISTRY_ARTIFACT_BINDING_MISMATCH = "REGISTRY_ARTIFACT_BINDING_MISMATCH"


class IperammortamentoGovernedRegistryError(ValueError):
    def __init__(self, code: IperammortamentoGovernedRegistryReasonCode) -> None:
        self.code = code
        self.safe_message = code.value.lower().replace("_", " ")
        super().__init__(self.safe_message)


class IperammortamentoGovernedRegistryInputV1(GovernanceModel):
    approval_outcome: IperammortamentoPublicationApprovalOutcomeV1
    publication_release_outcome: PublicationReleaseOutcomeV1

    @model_validator(mode="after")
    def validate_exact_types(self) -> IperammortamentoGovernedRegistryInputV1:
        if (
            type(self.approval_outcome) is not IperammortamentoPublicationApprovalOutcomeV1
            or type(self.publication_release_outcome) is not PublicationReleaseOutcomeV1
        ):
            raise ValueError("governed registry input artifact types are invalid")
        return self


def _compare_digest_guarded(
    *,
    phase: str,
    guard: str,
    digest_kind: str,
    actual: str,
    expected: str,
    reason_code: IperammortamentoGovernedRegistryReasonCode,
) -> bool:
    del phase, guard, digest_kind, reason_code
    return hmac.compare_digest(actual, expected)


def build_iperammortamento_governed_registry(
    value: IperammortamentoGovernedRegistryInputV1,
    *,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
    registry_entry_id: str,
    registry_id: str,
    registered_at: str,
) -> RulePackReleaseRegistryV2:
    wrapper = _revalidate_wrapper(value)
    _validate_metadata(
        expected_release_sha256=expected_release_sha256,
        expected_executable_catalog_sha256=expected_executable_catalog_sha256,
        expected_executable_rule_pack_sha256=expected_executable_rule_pack_sha256,
        registry_entry_id=registry_entry_id,
        registry_id=registry_id,
        registered_at=registered_at,
    )
    mismatch = _anchor_mismatch_reason(
        expected_release_sha256,
        expected_executable_catalog_sha256,
        expected_executable_rule_pack_sha256,
    )
    if mismatch is not None:
        _raise(mismatch)
    registered_at_value = parse_registry_v2_utc_timestamp(registered_at)
    try:
        approval, release, pack = validate_iperammortamento_publication_release_outcome(
            wrapper.approval_outcome,
            wrapper.publication_release_outcome,
            expected_release_sha256=expected_release_sha256,
            expected_executable_catalog_sha256=expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256=expected_executable_rule_pack_sha256,
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except IperammortamentoPublicationReleaseError:
        if _is_not_registrable(wrapper):
            _raise(IperammortamentoGovernedRegistryReasonCode.RELEASE_NOT_REGISTRABLE)
        _raise(IperammortamentoGovernedRegistryReasonCode.RELEASE_BOUNDARY_INCOHERENT)
    except Exception:
        _raise(IperammortamentoGovernedRegistryReasonCode.RELEASE_BOUNDARY_EXECUTION_FAILED)
    if registered_at_value < parse_registry_v2_utc_timestamp(release.released_at):
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRATION_METADATA_INVALID)
    if (
        release.measure_id,
        release.measure_version,
        release.pack_id,
        release.pack_version,
        release.release_id,
        release.governance_profile,
        release.assurance_level,
        release.approval_status,
    ) != (
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        EXPECTED_RELEASE_ID,
        GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        AssuranceLevel.HUMAN_CONFIRMED,
        ApprovalRecordV1Status.APPROVED,
    ):
        _raise(IperammortamentoGovernedRegistryReasonCode.RELEASE_NOT_REGISTRABLE)
    try:
        supplied: object = build_governed_registry_genesis_v2(
            approval,
            release,
            pack,
            registry_entry_id=registry_entry_id,
            registry_id=registry_id,
            registered_at=registered_at_value,
        )
    except MemoryError:
        raise
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_CORE_EXECUTION_FAILED)
    registry = _revalidate_registry(supplied)
    if type(registry.entries) is not tuple or len(registry.entries) != 1:
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT)
    entry = registry.entries[0]
    if entry.activation_status is not RulePackReleaseActivationStatus.INACTIVE or (
        entry.activated_at,
        entry.active_from,
        entry.active_to,
    ) != (None, None, None):
        _raise(IperammortamentoGovernedRegistryReasonCode.UNAUTHORIZED_ACTIVATION)
    if (
        registry.registry_id,
        entry.registry_entry_id,
        entry.registered_at,
    ) != (registry_id, registry_entry_id, registered_at_value):
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT)
    ordinary_binding = (
        entry.measure_id,
        entry.measure_version,
        entry.pack_id,
        entry.pack_version,
        entry.release_id,
        entry.approval_record_id,
        entry.governance_profile,
        entry.assurance_level,
        entry.approval_status,
    )
    expected_binding = (
        pack.measure_id,
        pack.measure_version,
        pack.pack_id,
        pack.pack_version,
        pack.release_id,
        approval.approval_record_id,
        pack.governance_profile,
        pack.assurance_level,
        pack.approval_status,
    )
    digest_binding = (
        (entry.release_sha256, release.release_sha256),
        (entry.draft_pack_semantic_sha256, release.draft_pack_semantic_sha256),
        (entry.executable_rule_pack_sha256, pack.executable_rule_pack_sha256),
        (entry.approval_record_sha256, approval.approval_record_sha256),
    )
    if ordinary_binding != expected_binding or any(
        not _compare_digest_guarded(
            phase="registry_artifact_binding",
            guard=f"registry_artifact_sha256_{index}",
            digest_kind="registry_artifact",
            actual=actual,
            expected=expected,
            reason_code=(
                IperammortamentoGovernedRegistryReasonCode.REGISTRY_ARTIFACT_BINDING_MISMATCH
            ),
        )
        for index, (actual, expected) in enumerate(digest_binding)
    ):
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_ARTIFACT_BINDING_MISMATCH)
    return registry


def _revalidate_wrapper(value: object) -> IperammortamentoGovernedRegistryInputV1:
    if type(value) is not IperammortamentoGovernedRegistryInputV1:
        _raise(IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT)
    try:
        rebuilt = IperammortamentoGovernedRegistryInputV1.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT)
    if rebuilt != value:
        _raise(IperammortamentoGovernedRegistryReasonCode.INPUT_WRAPPER_INCOHERENT)
    return rebuilt


def _validate_metadata(**values: object) -> None:
    for name in (
        "expected_release_sha256",
        "expected_executable_catalog_sha256",
        "expected_executable_rule_pack_sha256",
    ):
        value = values[name]
        if type(value) is not str or SHA256_RE.fullmatch(value) is None:
            _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRATION_METADATA_INVALID)
    if (
        type(values["registry_entry_id"]) is not str
        or IDENTIFIER_RE.fullmatch(values["registry_entry_id"]) is None  # type: ignore[arg-type]
        or values["registry_entry_id"] != EXPECTED_REGISTRY_ENTRY_ID
        or type(values["registry_id"]) is not str
        or IDENTIFIER_RE.fullmatch(values["registry_id"]) is None  # type: ignore[arg-type]
        or values["registry_id"] != EXPECTED_REGISTRY_ID
        or values["registered_at"] != EXPECTED_REGISTERED_AT
    ):
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRATION_METADATA_INVALID)
    try:
        validate_utc_timestamp(values["registered_at"])
    except (TypeError, ValueError):
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRATION_METADATA_INVALID)


def _anchor_mismatch_reason(
    release_sha256: str,
    catalog_sha256: str,
    pack_sha256: str,
) -> IperammortamentoGovernedRegistryReasonCode | None:
    checks = (
        (
            release_sha256,
            EXPECTED_RELEASE_SHA256,
            IperammortamentoGovernedRegistryReasonCode.RELEASE_FINGERPRINT_MISMATCH,
        ),
        (
            catalog_sha256,
            EXPECTED_EXECUTABLE_CATALOG_SHA256,
            IperammortamentoGovernedRegistryReasonCode.EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH,
        ),
        (
            pack_sha256,
            EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
            IperammortamentoGovernedRegistryReasonCode.EXECUTABLE_PACK_FINGERPRINT_MISMATCH,
        ),
    )
    for actual, expected, reason in checks:
        if not _compare_digest_guarded(
            phase="authorized_anchor",
            guard=reason.value.lower(),
            digest_kind="authorized_pr47_artifact",
            actual=actual,
            expected=expected,
            reason_code=reason,
        ):
            return reason
    return None


def _is_not_registrable(value: IperammortamentoGovernedRegistryInputV1) -> bool:
    approval = value.approval_outcome.approval_governance_outcome
    release = value.publication_release_outcome
    return (
        approval.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or approval.approval_record is None
        or approval.approval_record.status is not ApprovalRecordV1Status.APPROVED
        or release.status is not PublicationReleaseOutcomeStatus.RELEASED
    )


def _revalidate_registry(value: object) -> RulePackReleaseRegistryV2:
    if type(value) is not RulePackReleaseRegistryV2:
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT)
    try:
        rebuilt = RulePackReleaseRegistryV2.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT)
    if rebuilt != value:
        _raise(IperammortamentoGovernedRegistryReasonCode.REGISTRY_OUTCOME_INCOHERENT)
    return rebuilt


def _raise(code: IperammortamentoGovernedRegistryReasonCode) -> NoReturn:
    raise IperammortamentoGovernedRegistryError(code) from None
