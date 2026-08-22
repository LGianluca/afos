from __future__ import annotations

import hmac
import re
from enum import StrEnum
from typing import NoReturn

from app.models.approval_governance import (
    ApprovalGovernanceOutcomeStatus,
    ApprovalRecordV1,
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
)
from app.models.release import (
    BLOCKING_MESSAGES,
    PublicationReleaseBlockingReasonCode,
    PublicationReleaseOutcomeStatus,
)
from app.models.release_governance import (
    ExecutableRulePackV1,
    PublicationReleaseOutcomeV1,
    RulePackReleaseV1,
)
from app.models.rule_pack_test import validate_utc_timestamp
from app.models.rules import BindingLevel, LifecycleStatus
from app.rule_packs.iperammortamento_publication_approval import (
    IperammortamentoPublicationApprovalOutcomeV1,
    approval_outcome_sha256,
)
from app.rule_packs.release_governance import build_publication_release_v1

EXPECTED_PACK_ID = "IT.NAT.IPERAMM2026"
EXPECTED_PACK_VERSION = "0.3.0"
EXPECTED_MEASURE_ID = "IT.NAT.IPERAMM2026"
EXPECTED_MEASURE_VERSION = "LEGAL_BASELINE_2026-07-20"
EXPECTED_RELEASE_ID = "IT.NAT.IPERAMM2026.0.3.0.RELEASE.001"
EXPECTED_RELEASED_BY = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
EXPECTED_DECISION_RECORD_ID = "IT.NAT.IPERAMM2026.0.3.0.PUBLICATION-RELEASE-DECISION.001"
EXPECTED_RULE_COUNT = 17
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class IperammortamentoPublicationReleaseReasonCode(StrEnum):
    INPUT_OUTCOME_INCOHERENT = "INPUT_OUTCOME_INCOHERENT"
    APPROVAL_OUTCOME_FINGERPRINT_MISMATCH = "APPROVAL_OUTCOME_FINGERPRINT_MISMATCH"
    APPROVAL_RECORD_FINGERPRINT_MISMATCH = "APPROVAL_RECORD_FINGERPRINT_MISMATCH"
    RELEASE_METADATA_INVALID = "RELEASE_METADATA_INVALID"
    RELEASE_CORE_EXECUTION_FAILED = "RELEASE_CORE_EXECUTION_FAILED"
    RELEASE_OUTCOME_INCOHERENT = "RELEASE_OUTCOME_INCOHERENT"
    UNAUTHORIZED_RELEASE = "UNAUTHORIZED_RELEASE"
    RELEASE_ARTIFACT_BINDING_MISMATCH = "RELEASE_ARTIFACT_BINDING_MISMATCH"
    RELEASE_CATALOG_MISMATCH = "RELEASE_CATALOG_MISMATCH"
    RELEASE_TRANSITION_MISMATCH = "RELEASE_TRANSITION_MISMATCH"


class IperammortamentoPublicationReleaseError(ValueError):
    def __init__(self, code: IperammortamentoPublicationReleaseReasonCode) -> None:
        self.code = code
        self.safe_message = code.value.lower().replace("_", " ")
        super().__init__(self.safe_message)


def _compare_digest_guarded(
    *,
    phase: str,
    guard: str,
    digest_kind: str,
    actual: str,
    expected: str,
    reason_code: IperammortamentoPublicationReleaseReasonCode,
) -> bool:
    del phase, guard, digest_kind, reason_code
    return hmac.compare_digest(actual, expected)


def build_iperammortamento_publication_release(
    value: IperammortamentoPublicationApprovalOutcomeV1,
    *,
    presented_approval_outcome_sha256: str,
    expected_approval_record_sha256: str,
    release_id: str,
    released_at: str,
    released_by: str,
    decision_record_id: str,
) -> PublicationReleaseOutcomeV1:
    """Release one serialized PR46 outcome without rebuilding upstream artifacts."""
    outcome = _revalidate_approval_outcome(value)
    _validate_metadata(
        presented_approval_outcome_sha256=presented_approval_outcome_sha256,
        expected_approval_record_sha256=expected_approval_record_sha256,
        release_id=release_id,
        released_at=released_at,
        released_by=released_by,
        decision_record_id=decision_record_id,
    )
    if not _compare_digest_guarded(
        phase="approval_anchor",
        guard="approval_outcome_sha256_presented",
        digest_kind="approval_outcome",
        actual=approval_outcome_sha256(outcome),
        expected=presented_approval_outcome_sha256,
        reason_code=(
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH
        ),
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.APPROVAL_OUTCOME_FINGERPRINT_MISMATCH)

    governed = outcome.approval_governance_outcome
    record = governed.approval_record
    if (
        governed.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or governed.blocking_findings
        or record is None
        or type(record) is not ApprovalRecordV1
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.INPUT_OUTCOME_INCOHERENT)
    if not _compare_digest_guarded(
        phase="approval_anchor",
        guard="approval_record_sha256_expected",
        digest_kind="approval_record",
        actual=record.approval_record_sha256,
        expected=expected_approval_record_sha256,
        reason_code=(
            IperammortamentoPublicationReleaseReasonCode.APPROVAL_RECORD_FINGERPRINT_MISMATCH
        ),
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.APPROVAL_RECORD_FINGERPRINT_MISMATCH)
    if released_at < record.recorded_at:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID)

    runner = outcome.runner_envelope
    evaluation = outcome.packet.readiness_outcome.publication_policy_outcome.evaluation
    if evaluation is None:
        _raise(IperammortamentoPublicationReleaseReasonCode.INPUT_OUTCOME_INCOHERENT)

    try:
        supplied: object = build_publication_release_v1(
            runner.candidate,
            runner.test_report,
            evaluation.policy,
            evaluation,
            record,
            release_id=release_id,
            released_at=released_at,
            released_by=released_by,
            decision_record_id=decision_record_id,
        )
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_CORE_EXECUTION_FAILED)

    released = _revalidate_release_outcome(supplied)
    approved = record.status is ApprovalRecordV1Status.APPROVED
    if not approved:
        if (
            released.status is PublicationReleaseOutcomeStatus.RELEASED
            or released.rule_pack_release is not None
            or released.executable_rule_pack is not None
        ):
            _raise(IperammortamentoPublicationReleaseReasonCode.UNAUTHORIZED_RELEASE)
        if not _is_canonical_not_approved_block(released):
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
        return released
    if released.status is not PublicationReleaseOutcomeStatus.RELEASED:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)

    release = released.rule_pack_release
    pack = released.executable_rule_pack
    if release is None or pack is None:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
    release = _revalidate_release(release)
    pack = _revalidate_pack(pack)
    _validate_release_digest_binding(
        outcome=outcome,
        record=record,
        release=release,
    )
    _validate_entry_digest_binding(outcome=outcome, pack=pack)
    _validate_release_metadata_binding(
        outcome=outcome,
        record=record,
        release=release,
        pack=pack,
        release_id=release_id,
        released_at=released_at,
        released_by=released_by,
        decision_record_id=decision_record_id,
    )
    _validate_catalog(outcome, release, pack)
    _validate_transitions(release)
    return released


def validate_iperammortamento_publication_release_outcome(
    approval_outcome: IperammortamentoPublicationApprovalOutcomeV1,
    publication_release_outcome: PublicationReleaseOutcomeV1,
    *,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
) -> tuple[ApprovalRecordV1, RulePackReleaseV1, ExecutableRulePackV1]:
    """Validate integrity without replaying PR47 or granting publication authority.

    Expected digests must come from an authorizing boundary trusted to select them.
    """
    outcome = _revalidate_approval_outcome(approval_outcome)
    for value in (
        expected_release_sha256,
        expected_executable_catalog_sha256,
        expected_executable_rule_pack_sha256,
    ):
        if type(value) is not str or SHA256_RE.fullmatch(value) is None:
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID)
    released = _revalidate_release_outcome(publication_release_outcome)
    governed = outcome.approval_governance_outcome
    record = governed.approval_record
    if (
        governed.status is not ApprovalGovernanceOutcomeStatus.COMPLETED
        or governed.blocking_findings
        or record is None
        or type(record) is not ApprovalRecordV1
        or record.status is not ApprovalRecordV1Status.APPROVED
        or released.status is not PublicationReleaseOutcomeStatus.RELEASED
        or released.release_violations
        or released.blocking_findings
        or released.rule_pack_release is None
        or released.executable_rule_pack is None
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.UNAUTHORIZED_RELEASE)
    release = _revalidate_release(released.rule_pack_release)
    pack = _revalidate_pack(released.executable_rule_pack)
    anchor_checks = (
        (
            "release_sha256_expected",
            "release",
            release.release_sha256,
            expected_release_sha256,
            IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH,
        ),
        (
            "executable_catalog_sha256_expected",
            "executable_catalog",
            pack.executable_catalog_sha256,
            expected_executable_catalog_sha256,
            IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        ),
        (
            "executable_rule_pack_sha256_expected",
            "executable_rule_pack",
            pack.executable_rule_pack_sha256,
            expected_executable_rule_pack_sha256,
            IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        ),
    )
    for guard, digest_kind, actual, expected, reason_code in anchor_checks:
        if not _compare_digest_guarded(
            phase="release_validation_anchor",
            guard=guard,
            digest_kind=digest_kind,
            actual=actual,
            expected=expected,
            reason_code=reason_code,
        ):
            _raise(reason_code)
    if release.released_at < record.recorded_at:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID)
    _validate_release_digest_binding(outcome=outcome, record=record, release=release)
    _validate_entry_digest_binding(outcome=outcome, pack=pack)
    _validate_release_metadata_binding(
        outcome=outcome,
        record=record,
        release=release,
        pack=pack,
        release_id=release.release_id,
        released_at=release.released_at,
        released_by=release.released_by,
        decision_record_id=release.decision_record_id,
    )
    _validate_catalog(outcome, release, pack)
    _validate_transitions(release)
    return record, release, pack


def _revalidate_approval_outcome(
    value: object,
) -> IperammortamentoPublicationApprovalOutcomeV1:
    if type(value) is not IperammortamentoPublicationApprovalOutcomeV1:
        _raise(IperammortamentoPublicationReleaseReasonCode.INPUT_OUTCOME_INCOHERENT)
    try:
        return IperammortamentoPublicationApprovalOutcomeV1.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoPublicationReleaseReasonCode.INPUT_OUTCOME_INCOHERENT)


def _validate_metadata(**values: object) -> None:
    for name in (
        "presented_approval_outcome_sha256",
        "expected_approval_record_sha256",
    ):
        value = values[name]
        if type(value) is not str or SHA256_RE.fullmatch(value) is None:
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID)
    if (
        type(values["release_id"]) is not str
        or values["release_id"] != EXPECTED_RELEASE_ID
        or type(values["released_by"]) is not str
        or values["released_by"] != EXPECTED_RELEASED_BY
        or type(values["decision_record_id"]) is not str
        or values["decision_record_id"] != EXPECTED_DECISION_RECORD_ID
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID)
    try:
        validate_utc_timestamp(values["released_at"])
    except (TypeError, ValueError):
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_METADATA_INVALID)


def _revalidate_release_outcome(value: object) -> PublicationReleaseOutcomeV1:
    if type(value) is not PublicationReleaseOutcomeV1:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
    try:
        rebuilt = PublicationReleaseOutcomeV1.model_validate_json(
            value.model_dump_json(warnings="error")
        )
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
    if rebuilt != value:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
    return rebuilt


def _revalidate_release(value: object) -> RulePackReleaseV1:
    if type(value) is not RulePackReleaseV1:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
    try:
        return RulePackReleaseV1.model_validate_json(value.model_dump_json(warnings="error"))
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)


def _revalidate_pack(value: object) -> ExecutableRulePackV1:
    if type(value) is not ExecutableRulePackV1:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)
    try:
        return ExecutableRulePackV1.model_validate_json(value.model_dump_json(warnings="error"))
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except Exception:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_OUTCOME_INCOHERENT)


def _is_canonical_not_approved_block(value: PublicationReleaseOutcomeV1) -> bool:
    expected_code = PublicationReleaseBlockingReasonCode.APPROVAL_RECORD_REPLAY_MISMATCH
    return (
        value.status is PublicationReleaseOutcomeStatus.BLOCKED
        and value.rule_pack_release is None
        and value.executable_rule_pack is None
        and value.release_violations == ()
        and len(value.blocking_findings) == 1
        and value.blocking_findings[0].reason_code is expected_code
        and value.blocking_findings[0].message == BLOCKING_MESSAGES[expected_code]
    )


def _validate_release_digest_binding(*, outcome, record, release) -> None:
    candidate = outcome.runner_envelope.candidate
    report = outcome.runner_envelope.test_report
    evaluation = outcome.packet.readiness_outcome.publication_policy_outcome.evaluation
    if evaluation is None:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH)
    digest_checks = (
        (
            "release_candidate_sha256",
            "candidate",
            release.candidate_sha256,
            candidate.candidate_sha256,
        ),
        (
            "release_draft_pack_semantic_sha256",
            "draft_pack_semantic",
            release.draft_pack_semantic_sha256,
            candidate.draft_pack_semantic_sha256,
        ),
        (
            "release_test_report_sha256",
            "test_report",
            release.test_report_sha256,
            report.test_report_sha256,
        ),
        (
            "release_policy_sha256",
            "publication_policy",
            release.policy_sha256,
            evaluation.policy.policy_sha256,
        ),
        (
            "release_policy_evaluation_sha256",
            "publication_policy_evaluation",
            release.policy_evaluation_sha256,
            evaluation.policy_evaluation_sha256,
        ),
        (
            "release_approval_record_sha256",
            "approval_record",
            release.approval_record_sha256,
            record.approval_record_sha256,
        ),
    )
    for guard, digest_kind, actual, expected in digest_checks:
        if not _compare_digest_guarded(
            phase="release_binding",
            guard=guard,
            digest_kind=digest_kind,
            actual=actual,
            expected=expected,
            reason_code=(
                IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH
            ),
        ):
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH)


def _validate_entry_digest_binding(*, outcome, pack) -> None:
    snapshots = outcome.runner_envelope.candidate.rules
    for snapshot, entry in zip(snapshots, pack.entries, strict=False):
        if not _compare_digest_guarded(
            phase="entry_binding",
            guard="entry_source_sha256",
            digest_kind="source",
            actual=entry.source_sha256,
            expected=snapshot.source_sha256,
            reason_code=IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        ) or not _compare_digest_guarded(
            phase="entry_binding",
            guard="entry_draft_rule_semantic_sha256",
            digest_kind="draft_rule_semantic",
            actual=entry.draft_rule_semantic_sha256,
            expected=snapshot.semantic_sha256,
            reason_code=IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH,
        ):
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH)


def _validate_release_metadata_binding(
    *, outcome, record, release, pack, release_id, released_at, released_by, decision_record_id
) -> None:
    candidate = outcome.runner_envelope.candidate
    report = outcome.runner_envelope.test_report
    evaluation = outcome.packet.readiness_outcome.publication_policy_outcome.evaluation
    if evaluation is None:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH)
    if (
        release.release_id,
        release.released_at,
        release.released_by,
        release.decision_record_id,
        release.candidate_id,
        release.test_run_id,
        release.policy_id,
        release.policy_version,
        release.policy_evaluation_id,
        release.approval_record_id,
        release.pack_id,
        release.pack_version,
        release.measure_id,
        release.measure_version,
    ) != (
        release_id,
        released_at,
        released_by,
        decision_record_id,
        candidate.candidate_id,
        report.run_id,
        evaluation.policy.policy_id,
        evaluation.policy.policy_version,
        evaluation.evaluation_id,
        record.approval_record_id,
        EXPECTED_PACK_ID,
        EXPECTED_PACK_VERSION,
        EXPECTED_MEASURE_ID,
        EXPECTED_MEASURE_VERSION,
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH)
    expected_governance = (
        GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        AssuranceLevel.HUMAN_CONFIRMED,
        ApprovalRecordV1Status.APPROVED,
    )
    if (
        release.governance_profile,
        release.assurance_level,
        release.approval_status,
    ) != expected_governance or (
        pack.governance_profile,
        pack.assurance_level,
        pack.approval_status,
    ) != expected_governance:
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_ARTIFACT_BINDING_MISMATCH)


def _validate_catalog(outcome, release, pack) -> None:
    snapshots = outcome.runner_envelope.candidate.rules
    transition_keys = tuple((item.rule_id, item.rule_version) for item in release.transitions)
    entry_keys = tuple((item.rule_id, item.rule_version) for item in pack.entries)
    candidate_keys = tuple((item.rule.id, item.rule.rule_version) for item in snapshots)
    if (
        len(snapshots) != EXPECTED_RULE_COUNT
        or len(release.transitions) != EXPECTED_RULE_COUNT
        or len(pack.entries) != EXPECTED_RULE_COUNT
        or candidate_keys != tuple(sorted(set(candidate_keys)))
        or transition_keys != candidate_keys
        or entry_keys != candidate_keys
    ):
        _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH)
    for snapshot, entry in zip(snapshots, pack.entries, strict=True):
        expected_rule = snapshot.rule.model_dump(mode="json")
        expected_rule["lifecycle_status"] = LifecycleStatus.APPROVED.value
        expected_rule["binding_level"] = BindingLevel.VALIDATED.value
        if (
            entry.rule.model_dump(mode="json") != expected_rule
            or entry.interpretation_id != snapshot.interpretation_id
            or entry.interpretation_version != snapshot.interpretation_version
            or not entry.rule.is_executable
        ):
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_CATALOG_MISMATCH)


def _validate_transitions(release) -> None:
    for item in release.transitions:
        if (
            item.from_lifecycle is not LifecycleStatus.DRAFT
            or item.to_lifecycle is not LifecycleStatus.APPROVED
            or item.from_binding is not BindingLevel.UNVALIDATED
            or item.to_binding is not BindingLevel.VALIDATED
            or item.release_id != EXPECTED_RELEASE_ID
            or item.transitioned_at != release.released_at
            or item.transitioned_by != EXPECTED_RELEASED_BY
            or item.decision_record_id != EXPECTED_DECISION_RECORD_ID
            or item.governance_profile is not GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
            or item.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        ):
            _raise(IperammortamentoPublicationReleaseReasonCode.RELEASE_TRANSITION_MISMATCH)


def _raise(code: IperammortamentoPublicationReleaseReasonCode) -> NoReturn:
    raise IperammortamentoPublicationReleaseError(code) from None
