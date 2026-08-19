from __future__ import annotations

import hmac
import re
from datetime import datetime
from enum import StrEnum
from typing import NoReturn

from pydantic import BaseModel, Field, model_validator

from app.models.approval_governance import (
    AssuranceLevel,
    GovernanceModel,
    GovernanceProfile,
)
from app.models.release import IDENTIFIER_PATTERN, SHA256_PATTERN
from app.models.release_governance import ExecutableRulePackV1
from app.models.release_registry import RulePackReleaseActivationStatus
from app.rule_packs.release_registry_activation_v2 import (
    RegistryActivationStatusV1,
    RulePackReleaseActivationOutcomeV1,
    RulePackReleaseActivationRecordV1,
    activate_governed_registry_entry_v2,
    activation_record_v1_sha256,
)
from app.rule_packs.release_registry_governance import (
    RulePackReleaseRegistryV2,
    parse_registry_v2_utc_timestamp,
)
from app.rule_packs.release_registry_loader_v2 import preflight_governed_registry_v2
from app.rule_packs.release_registry_resolution_v2 import (
    RulePackReleaseNotFoundReasonV2,
    RulePackReleaseNotFoundRecordV2,
    RulePackReleaseResolutionOutcomeV2,
    RulePackReleaseResolutionRecordV2,
    RulePackReleaseResolutionStatusV2,
    not_found_record_v2_sha256,
    resolution_record_v2_sha256,
    resolve_executable_rule_pack_v2,
)

EXPECTED_MEASURE_ID = "IT.NAT.IPERAMM2026"
EXPECTED_MEASURE_VERSION = "LEGAL_BASELINE_2026-07-20"
EXPECTED_PACK_ID = "IT.NAT.IPERAMM2026"
EXPECTED_PACK_VERSION = "0.3.0"
EXPECTED_SOURCE_REGISTRY_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY.001"
EXPECTED_SOURCE_REGISTRY_SHA256 = "9191912392bb231b0d25c92bfe62714231fa119db2c12572eb0a90ad67e1e5e6"
EXPECTED_REGISTRY_ENTRY_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY-ENTRY.001"
EXPECTED_RESULT_REGISTRY_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY.002"
EXPECTED_ACTIVATION_RECORD_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY-ACTIVATION.001"
EXPECTED_ACTIVATION_DECISION_RECORD_ID = "IT.NAT.IPERAMM2026.0.3.0.REGISTRY-ACTIVATION-DECISION.001"
EXPECTED_ACTIVATED_BY = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
EXPECTED_ACTIVATED_AT = "2026-08-19T09:00:00Z"
EXPECTED_ACTIVE_FROM = "2026-08-20T00:00:00Z"
EXPECTED_RELEASE_SHA256 = "15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369"
EXPECTED_EXECUTABLE_CATALOG_SHA256 = (
    "547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158"
)
EXPECTED_EXECUTABLE_RULE_PACK_SHA256 = (
    "049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf"
)

# Filled from an independent oracle once the production contracts are fixed.
EXPECTED_ACTIVATED_REGISTRY_SHA256 = (
    "7fcc1316adb0f79fe302734e26f0c64af64ccfb3cf3ea8f044026ef7879fdefe"
)
EXPECTED_ACTIVATION_RECORD_SHA256 = (
    "99d12fe1e5cd0de6807c9639d38c5d92640915ac1dba47cc94a6aa8b16d28425"
)

IDENTIFIER_RE = re.compile(IDENTIFIER_PATTERN)
SHA256_RE = re.compile(SHA256_PATTERN)


class IperammortamentoRegistryRuntimeReasonCode(StrEnum):
    INPUT_WRAPPER_INCOHERENT = "INPUT_WRAPPER_INCOHERENT"
    ACTIVATION_REQUEST_METADATA_INVALID = "ACTIVATION_REQUEST_METADATA_INVALID"
    RESOLUTION_REQUEST_METADATA_INVALID = "RESOLUTION_REQUEST_METADATA_INVALID"
    PRESENTED_ANCHOR_INVALID = "PRESENTED_ANCHOR_INVALID"
    RELEASE_FINGERPRINT_MISMATCH = "RELEASE_FINGERPRINT_MISMATCH"
    EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH = "EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH"
    EXECUTABLE_PACK_FINGERPRINT_MISMATCH = "EXECUTABLE_PACK_FINGERPRINT_MISMATCH"
    ACTIVATION_RECORD_FINGERPRINT_MISMATCH = "ACTIVATION_RECORD_FINGERPRINT_MISMATCH"
    ACTIVATED_REGISTRY_FINGERPRINT_MISMATCH = "ACTIVATED_REGISTRY_FINGERPRINT_MISMATCH"
    REGISTRY_NOT_AUTHORIZED = "REGISTRY_NOT_AUTHORIZED"
    ACTIVATION_CORE_EXECUTION_FAILED = "ACTIVATION_CORE_EXECUTION_FAILED"
    ACTIVATION_OUTCOME_INCOHERENT = "ACTIVATION_OUTCOME_INCOHERENT"
    RESOLVER_CORE_EXECUTION_FAILED = "RESOLVER_CORE_EXECUTION_FAILED"
    RESOLUTION_OUTCOME_INCOHERENT = "RESOLUTION_OUTCOME_INCOHERENT"


class IperammortamentoRegistryRuntimeError(ValueError):
    def __init__(self, code: IperammortamentoRegistryRuntimeReasonCode) -> None:
        self.code = code
        super().__init__(code.value.lower().replace("_", " "))


class IperammortamentoRegistryActivationInputV1(GovernanceModel):
    schema_version: str = Field(
        default="afos.iperammortamento-registry-activation-input/v1",
        pattern=r"^afos\.iperammortamento-registry-activation-input/v1$",
    )
    registry: RulePackReleaseRegistryV2

    @model_validator(mode="after")
    def validate_exact_type(self) -> IperammortamentoRegistryActivationInputV1:
        if type(self.registry) is not RulePackReleaseRegistryV2:
            raise ValueError("activation input requires exact registry")
        return self


class IperammortamentoRegistryResolutionInputV1(GovernanceModel):
    schema_version: str = Field(
        default="afos.iperammortamento-registry-resolution-input/v1",
        pattern=r"^afos\.iperammortamento-registry-resolution-input/v1$",
    )
    activation_outcome: RulePackReleaseActivationOutcomeV1

    @model_validator(mode="after")
    def validate_exact_type(self) -> IperammortamentoRegistryResolutionInputV1:
        if type(self.activation_outcome) is not RulePackReleaseActivationOutcomeV1:
            raise ValueError("resolution input requires exact activation outcome")
        return self


class IperammortamentoAuthorizedResolutionOutcomeV1(GovernanceModel):
    schema_version: str = Field(
        default="afos.iperammortamento-authorized-resolution-outcome/v1",
        pattern=r"^afos\.iperammortamento-authorized-resolution-outcome/v1$",
    )
    status: RulePackReleaseResolutionStatusV2
    activation_record_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    activation_record_sha256: str = Field(pattern=SHA256_PATTERN)
    registry_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    registry_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack: ExecutableRulePackV1 | None
    resolution_record: RulePackReleaseResolutionRecordV2 | None
    not_found_record: RulePackReleaseNotFoundRecordV2 | None

    @model_validator(mode="after")
    def validate_outcome(self) -> IperammortamentoAuthorizedResolutionOutcomeV1:
        if self.status is RulePackReleaseResolutionStatusV2.RESOLVED:
            if (
                type(self.executable_rule_pack) is not ExecutableRulePackV1
                or type(self.resolution_record) is not RulePackReleaseResolutionRecordV2
                or self.not_found_record is not None
            ):
                raise ValueError("authorized resolved outcome is incomplete")
            record = self.resolution_record
        elif self.status is RulePackReleaseResolutionStatusV2.NOT_FOUND:
            if (
                self.executable_rule_pack is not None
                or self.resolution_record is not None
                or type(self.not_found_record) is not RulePackReleaseNotFoundRecordV2
            ):
                raise ValueError("authorized not-found outcome is incomplete")
            record = self.not_found_record
        else:
            raise ValueError("authorized outcome cannot be blocked")
        if record.registry_id != self.registry_id or not hmac.compare_digest(
            record.registry_sha256, self.registry_sha256
        ):
            raise ValueError("authorized outcome registry binding mismatch")
        return self


def activate_iperammortamento_governed_registry(
    value: IperammortamentoRegistryActivationInputV1,
    *,
    expected_source_registry_sha256: str,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
    registry_entry_id: str,
    result_registry_id: str,
    activation_record_id: str,
    activation_decision_record_id: str,
    activated_by: str,
    activated_at: str,
    active_from: str,
    active_to: str | None,
) -> RulePackReleaseActivationOutcomeV1:
    wrapper = _revalidate_activation_wrapper(value)
    anchors = (
        expected_source_registry_sha256,
        expected_release_sha256,
        expected_executable_catalog_sha256,
        expected_executable_rule_pack_sha256,
    )
    metadata = (
        registry_entry_id,
        result_registry_id,
        activation_record_id,
        activation_decision_record_id,
        activated_by,
        activated_at,
        active_from,
        active_to,
    )
    if not all(_digest(value) for value in anchors):
        _raise(IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID)
    if not _activation_metadata_valid(metadata):
        _raise(IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_REQUEST_METADATA_INVALID)
    _authorized_digest(expected_release_sha256, EXPECTED_RELEASE_SHA256, "release")
    _authorized_digest(
        expected_executable_catalog_sha256,
        EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "catalog",
    )
    _authorized_digest(
        expected_executable_rule_pack_sha256,
        EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "pack",
    )
    if not hmac.compare_digest(expected_source_registry_sha256, EXPECTED_SOURCE_REGISTRY_SHA256):
        _raise(IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID)
    try:
        preflight_governed_registry_v2(wrapper.registry)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    if not _genesis_is_authorized(wrapper.registry):
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    activated_at_value = parse_registry_v2_utc_timestamp(activated_at)
    active_from_value = parse_registry_v2_utc_timestamp(active_from)
    active_to_value = None if active_to is None else parse_registry_v2_utc_timestamp(active_to)
    source_snapshot = RulePackReleaseRegistryV2.model_validate_json(
        wrapper.registry.model_dump_json(warnings="error"), strict=True
    )
    try:
        supplied: object = activate_governed_registry_entry_v2(
            wrapper.registry,
            expected_source_registry_sha256=expected_source_registry_sha256,
            registry_entry_id=registry_entry_id,
            result_registry_id=result_registry_id,
            activation_record_id=activation_record_id,
            activation_decision_record_id=activation_decision_record_id,
            activated_by=activated_by,
            governance_profile=GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
            assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
            activated_at=activated_at_value,
            active_from=active_from_value,
            active_to=active_to_value,
            expected_release_sha256=expected_release_sha256,
            expected_executable_catalog_sha256=expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256=expected_executable_rule_pack_sha256,
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_CORE_EXECUTION_FAILED)
    outcome = _revalidate_activation_outcome(supplied)
    if outcome.status is not RegistryActivationStatusV1.ACTIVATED:
        _raise(IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT)
    if not _authoritative_equal(wrapper.registry, source_snapshot) or not (
        _activation_delta_is_authorized(source_snapshot, outcome)
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT)
    return outcome


def resolve_iperammortamento_governed_registry(
    value: IperammortamentoRegistryResolutionInputV1,
    *,
    expected_activated_registry_sha256: str,
    expected_activation_record_sha256: str,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
    measure_id: str,
    measure_version: str,
    as_of: str,
) -> IperammortamentoAuthorizedResolutionOutcomeV1:
    wrapper = _revalidate_resolution_wrapper(value)
    if not all(
        _digest(item)
        for item in (
            expected_activated_registry_sha256,
            expected_activation_record_sha256,
            expected_release_sha256,
            expected_executable_catalog_sha256,
            expected_executable_rule_pack_sha256,
        )
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.PRESENTED_ANCHOR_INVALID)
    if measure_id != EXPECTED_MEASURE_ID or measure_version != EXPECTED_MEASURE_VERSION:
        _raise(IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_REQUEST_METADATA_INVALID)
    try:
        as_of_value = parse_registry_v2_utc_timestamp(as_of)
    except (TypeError, ValueError):
        _raise(IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_REQUEST_METADATA_INVALID)
    _authorized_digest(expected_release_sha256, EXPECTED_RELEASE_SHA256, "release")
    _authorized_digest(
        expected_executable_catalog_sha256,
        EXPECTED_EXECUTABLE_CATALOG_SHA256,
        "catalog",
    )
    _authorized_digest(
        expected_executable_rule_pack_sha256,
        EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        "pack",
    )
    outcome = wrapper.activation_outcome
    if (
        outcome.status is not RegistryActivationStatusV1.ACTIVATED
        or type(outcome.activated_registry) is not RulePackReleaseRegistryV2
        or type(outcome.activation_record) is not RulePackReleaseActivationRecordV1
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    registry = outcome.activated_registry
    activation = outcome.activation_record
    if not hmac.compare_digest(
        expected_activated_registry_sha256, EXPECTED_ACTIVATED_REGISTRY_SHA256
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.ACTIVATED_REGISTRY_FINGERPRINT_MISMATCH)
    if not hmac.compare_digest(registry.registry_sha256, expected_activated_registry_sha256):
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    if not hmac.compare_digest(
        expected_activation_record_sha256, EXPECTED_ACTIVATION_RECORD_SHA256
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_RECORD_FINGERPRINT_MISMATCH)
    if not hmac.compare_digest(
        activation.activation_record_sha256, expected_activation_record_sha256
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    try:
        preflight_governed_registry_v2(registry)
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    if not _activation_binding_is_authorized(registry, activation):
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    entry = registry.entries[0]
    if any(
        not hmac.compare_digest(actual, expected)
        for actual, expected in (
            (entry.release_sha256, expected_release_sha256),
            (
                entry.executable_rule_pack.executable_catalog_sha256,
                expected_executable_catalog_sha256,
            ),
            (entry.executable_rule_pack_sha256, expected_executable_rule_pack_sha256),
        )
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.REGISTRY_NOT_AUTHORIZED)
    try:
        supplied: object = resolve_executable_rule_pack_v2(
            registry,
            measure_id=measure_id,
            measure_version=measure_version,
            as_of=as_of_value,
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoRegistryRuntimeReasonCode.RESOLVER_CORE_EXECUTION_FAILED)
    resolved = _revalidate_resolution_outcome(supplied)
    if resolved.status is RulePackReleaseResolutionStatusV2.BLOCKED:
        _raise(IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_OUTCOME_INCOHERENT)
    if not _resolution_binding_is_authorized(
        registry,
        activation,
        resolved,
        measure_id=measure_id,
        measure_version=measure_version,
        as_of=as_of_value,
    ):
        _raise(IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_OUTCOME_INCOHERENT)
    return IperammortamentoAuthorizedResolutionOutcomeV1(
        status=resolved.status,
        activation_record_id=activation.activation_record_id,
        activation_record_sha256=activation.activation_record_sha256,
        registry_id=registry.registry_id,
        registry_sha256=registry.registry_sha256,
        executable_rule_pack=resolved.executable_rule_pack,
        resolution_record=resolved.resolution_record,
        not_found_record=resolved.not_found_record,
    )


def _revalidate_activation_wrapper(value: object) -> IperammortamentoRegistryActivationInputV1:
    return _round_trip_exact(
        value,
        IperammortamentoRegistryActivationInputV1,
        IperammortamentoRegistryRuntimeReasonCode.INPUT_WRAPPER_INCOHERENT,
    )


def _revalidate_resolution_wrapper(value: object) -> IperammortamentoRegistryResolutionInputV1:
    return _round_trip_exact(
        value,
        IperammortamentoRegistryResolutionInputV1,
        IperammortamentoRegistryRuntimeReasonCode.INPUT_WRAPPER_INCOHERENT,
    )


def _revalidate_activation_outcome(value: object) -> RulePackReleaseActivationOutcomeV1:
    return _round_trip_exact(
        value,
        RulePackReleaseActivationOutcomeV1,
        IperammortamentoRegistryRuntimeReasonCode.ACTIVATION_OUTCOME_INCOHERENT,
    )


def _revalidate_resolution_outcome(value: object) -> RulePackReleaseResolutionOutcomeV2:
    return _round_trip_exact(
        value,
        RulePackReleaseResolutionOutcomeV2,
        IperammortamentoRegistryRuntimeReasonCode.RESOLUTION_OUTCOME_INCOHERENT,
    )


def _round_trip_exact(value: object, expected_type, code):
    if type(value) is not expected_type:
        _raise(code)
    try:
        rebuilt = expected_type.model_validate_json(
            value.model_dump_json(warnings="error"), strict=True
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(code)
    if rebuilt != value:
        _raise(code)
    return rebuilt


def _activation_metadata_valid(values: tuple[object, ...]) -> bool:
    expected = (
        EXPECTED_REGISTRY_ENTRY_ID,
        EXPECTED_RESULT_REGISTRY_ID,
        EXPECTED_ACTIVATION_RECORD_ID,
        EXPECTED_ACTIVATION_DECISION_RECORD_ID,
        EXPECTED_ACTIVATED_BY,
        EXPECTED_ACTIVATED_AT,
        EXPECTED_ACTIVE_FROM,
        None,
    )
    if values != expected:
        return False
    try:
        parse_registry_v2_utc_timestamp(values[5])  # type: ignore[arg-type]
        parse_registry_v2_utc_timestamp(values[6])  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    return True


def _genesis_is_authorized(registry: RulePackReleaseRegistryV2) -> bool:
    if (
        registry.registry_id != EXPECTED_SOURCE_REGISTRY_ID
        or not hmac.compare_digest(registry.registry_sha256, EXPECTED_SOURCE_REGISTRY_SHA256)
        or type(registry.entries) is not tuple
        or len(registry.entries) != 1
    ):
        return False
    entry = registry.entries[0]
    return (
        entry.registry_entry_id,
        entry.measure_id,
        entry.measure_version,
        entry.pack_id,
        entry.pack_version,
        entry.activation_status,
        entry.activated_at,
        entry.active_from,
        entry.active_to,
    ) == (
        EXPECTED_REGISTRY_ENTRY_ID,
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        RulePackReleaseActivationStatus.INACTIVE,
        None,
        None,
        None,
    )


def _activation_delta_is_authorized(
    source: RulePackReleaseRegistryV2,
    outcome: RulePackReleaseActivationOutcomeV1,
) -> bool:
    registry = outcome.activated_registry
    record = outcome.activation_record
    if (
        registry is None
        or record is None
        or len(registry.entries) != len(source.entries)
        or registry.registry_id != EXPECTED_RESULT_REGISTRY_ID
        or not hmac.compare_digest(registry.registry_sha256, EXPECTED_ACTIVATED_REGISTRY_SHA256)
    ):
        return False
    source_ids = tuple(entry.registry_entry_id for entry in source.entries)
    result_ids = tuple(entry.registry_entry_id for entry in registry.entries)
    if source_ids != result_ids or source_ids.count(EXPECTED_REGISTRY_ENTRY_ID) != 1:
        return False
    target_index = source_ids.index(EXPECTED_REGISTRY_ENTRY_ID)
    before = source.entries[target_index]
    after = registry.entries[target_index]
    for index, source_entry in enumerate(source.entries):
        if index != target_index and not _authoritative_equal(
            source_entry, registry.entries[index]
        ):
            return False
    allowed_delta = {
        "activation_status",
        "activated_at",
        "active_from",
        "active_to",
        "registry_entry_sha256",
    }
    if any(
        not _authoritative_equal(getattr(before, name), getattr(after, name), name)
        for name in type(before).model_fields
        if name not in allowed_delta
    ):
        return False
    if (
        after.activation_status is not RulePackReleaseActivationStatus.ACTIVE
        or after.activated_at != parse_registry_v2_utc_timestamp(EXPECTED_ACTIVATED_AT)
        or after.active_from != parse_registry_v2_utc_timestamp(EXPECTED_ACTIVE_FROM)
        or after.active_to is not None
        or hmac.compare_digest(before.registry_entry_sha256, after.registry_entry_sha256)
    ):
        return False
    record_values = record.model_dump(mode="python", exclude={"activation_record_sha256"})
    if not hmac.compare_digest(
        activation_record_v1_sha256(**record_values), record.activation_record_sha256
    ) or not hmac.compare_digest(
        record.activation_record_sha256, EXPECTED_ACTIVATION_RECORD_SHA256
    ):
        return False
    if (
        record.activation_record_id != EXPECTED_ACTIVATION_RECORD_ID
        or record.activation_decision_record_id != EXPECTED_ACTIVATION_DECISION_RECORD_ID
        or record.activated_by != EXPECTED_ACTIVATED_BY
        or record.governance_profile is not GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
        or record.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        or record.source_registry_id != source.registry_id
        or record.result_registry_id != registry.registry_id
        or record.registry_entry_id != after.registry_entry_id
        or record.activated_at != after.activated_at
        or record.active_from != after.active_from
        or record.active_to != after.active_to
    ):
        return False
    return all(
        hmac.compare_digest(actual, expected)
        for actual, expected in (
            (record.source_registry_sha256, source.registry_sha256),
            (record.result_registry_sha256, registry.registry_sha256),
            (record.before_registry_entry_sha256, before.registry_entry_sha256),
            (record.after_registry_entry_sha256, after.registry_entry_sha256),
            (record.release_sha256, before.release_sha256),
            (
                record.executable_catalog_sha256,
                before.executable_rule_pack.executable_catalog_sha256,
            ),
            (record.executable_rule_pack_sha256, before.executable_rule_pack_sha256),
        )
    )


def _activation_binding_is_authorized(
    registry: RulePackReleaseRegistryV2,
    activation: RulePackReleaseActivationRecordV1,
) -> bool:
    if len(registry.entries) != 1:
        return False
    entry = registry.entries[0]
    if (
        registry.registry_id != activation.result_registry_id
        or entry.registry_entry_id != activation.registry_entry_id
    ):
        return False
    return all(
        hmac.compare_digest(actual, expected)
        for actual, expected in (
            (registry.registry_sha256, activation.result_registry_sha256),
            (entry.registry_entry_sha256, activation.after_registry_entry_sha256),
            (entry.release_sha256, activation.release_sha256),
            (
                entry.executable_rule_pack.executable_catalog_sha256,
                activation.executable_catalog_sha256,
            ),
            (entry.executable_rule_pack_sha256, activation.executable_rule_pack_sha256),
        )
    )


def _resolution_binding_is_authorized(
    registry: RulePackReleaseRegistryV2,
    activation: RulePackReleaseActivationRecordV1,
    outcome: RulePackReleaseResolutionOutcomeV2,
    *,
    measure_id: str,
    measure_version: str,
    as_of: datetime,
) -> bool:
    record = outcome.resolution_record or outcome.not_found_record
    if (
        record is None
        or record.registry_id != registry.registry_id
        or record.measure_id != measure_id
        or record.measure_version != measure_version
        or record.as_of != as_of
        or not hmac.compare_digest(record.registry_sha256, registry.registry_sha256)
    ):
        return False
    if outcome.status is RulePackReleaseResolutionStatusV2.NOT_FOUND:
        if (
            outcome.executable_rule_pack is not None
            or outcome.resolution_record is not None
            or type(outcome.not_found_record) is not RulePackReleaseNotFoundRecordV2
            or outcome.not_found_record.reason_code
            is not RulePackReleaseNotFoundReasonV2.NO_APPLICABLE_ACTIVE_RELEASE
        ):
            return False
        values = outcome.not_found_record.model_dump(mode="python", exclude={"not_found_sha256"})
        return hmac.compare_digest(
            not_found_record_v2_sha256(**values),
            outcome.not_found_record.not_found_sha256,
        )
    if outcome.status is not RulePackReleaseResolutionStatusV2.RESOLVED:
        return False
    pack = outcome.executable_rule_pack
    resolved = outcome.resolution_record
    entry = registry.entries[0]
    if (
        pack is None
        or resolved is None
        or outcome.not_found_record is not None
        or resolved.registry_entry_id != entry.registry_entry_id
        or resolved.registry_entry_id != activation.registry_entry_id
        or not _authoritative_equal(pack, entry.executable_rule_pack)
    ):
        return False
    values = resolved.model_dump(mode="python", exclude={"resolution_sha256"})
    if not hmac.compare_digest(resolution_record_v2_sha256(**values), resolved.resolution_sha256):
        return False
    return all(
        hmac.compare_digest(actual, expected)
        for actual, expected in (
            (resolved.registry_entry_sha256, entry.registry_entry_sha256),
            (resolved.registry_entry_sha256, activation.after_registry_entry_sha256),
            (resolved.release_sha256, entry.release_sha256),
            (pack.release_sha256, entry.release_sha256),
            (
                resolved.executable_catalog_sha256,
                entry.executable_rule_pack.executable_catalog_sha256,
            ),
            (
                pack.executable_catalog_sha256,
                entry.executable_rule_pack.executable_catalog_sha256,
            ),
            (resolved.executable_rule_pack_sha256, entry.executable_rule_pack_sha256),
            (pack.executable_rule_pack_sha256, entry.executable_rule_pack_sha256),
        )
    )


def _authoritative_equal(left: object, right: object, field_name: str = "") -> bool:
    if type(left) is not type(right):
        return False
    if field_name.endswith("_sha256"):
        return type(left) is str and hmac.compare_digest(left, right)  # type: ignore[arg-type]
    if isinstance(left, BaseModel):
        return all(
            _authoritative_equal(
                getattr(left, name),
                getattr(right, name),
                name,
            )
            for name in type(left).model_fields
        )
    if type(left) is dict:
        return left.keys() == right.keys() and all(  # type: ignore[union-attr]
            _authoritative_equal(left[key], right[key], str(key))  # type: ignore[index]
            for key in left
        )
    if type(left) in (tuple, list):
        return len(left) == len(right) and all(  # type: ignore[arg-type]
            _authoritative_equal(left_item, right_item)
            for left_item, right_item in zip(left, right, strict=True)  # type: ignore[arg-type]
        )
    return left == right


def _authorized_digest(actual: str, expected: str, kind: str) -> None:
    if not _digest(actual) or not hmac.compare_digest(actual, expected):
        code = {
            "release": IperammortamentoRegistryRuntimeReasonCode.RELEASE_FINGERPRINT_MISMATCH,
            "catalog": (
                IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_CATALOG_FINGERPRINT_MISMATCH
            ),
            "pack": IperammortamentoRegistryRuntimeReasonCode.EXECUTABLE_PACK_FINGERPRINT_MISMATCH,
        }[kind]
        _raise(code)


def _digest(value: object) -> bool:
    return type(value) is str and SHA256_RE.fullmatch(value) is not None


def _raise(code: IperammortamentoRegistryRuntimeReasonCode) -> NoReturn:
    raise IperammortamentoRegistryRuntimeError(code) from None
