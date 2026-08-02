from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from afos_api.rule_packs import (
    load_declared_candidate_documents,
    parse_editorial_yaml,
    validate_draft_rule_pack,
)
from afos_api.rule_packs.piemonte_publication_readiness import (
    build_piemonte_publication_readiness,
)
from afos_api.rule_packs.publication_readiness_hashes import (
    publication_readiness_bundle_record_sha256,
)
from afos_api.rule_packs.publication_readiness_models import (
    FINDING_MESSAGES,
    PublicationReadinessBundleV0,
    PublicationReadinessFinding,
    PublicationReadinessStatus,
    ReadinessFindingCode,
    required_human_review_checklist,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0

PACK_ROOT = (
    Path(__file__).resolve().parents[3]
    / "rule-packs"
    / "it"
    / "piemonte"
    / "voucher-digitalizzazione-pmi-2026"
)


def real_bundle() -> PublicationReadinessBundleV0:
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    by_path = {item.source_file: item.content for item in documents}
    assert draft.manifest is not None
    suites = tuple(
        EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(by_path[item.path], source_file=item.path)
        )
        for item in draft.manifest.test_vector_files
    )
    return build_piemonte_publication_readiness(
        draft,
        documents,
        suites,
        candidate_id="PIEMONTE.VDPMI2026.CANDIDATE.001",
        candidate_created_at="2026-08-02T10:00:00Z",
        candidate_created_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        run_id="PIEMONTE.VDPMI2026.RUN.001",
        executed_at="2026-08-02T10:05:00Z",
        executed_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        evaluation_id="PIEMONTE.VDPMI2026.POLICY-EVALUATION.001",
        evaluated_at="2026-08-02T10:10:00Z",
        evaluated_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    ).bundle


def reviewed_bundle(tmp_path: Path) -> PublicationReadinessBundleV0:
    root = tmp_path / "reviewed-piemonte-pack"
    shutil.copytree(PACK_ROOT, root)
    manifest_path = root / "manifest.yaml"
    manifest = parse_editorial_yaml(manifest_path.read_bytes(), source_file="manifest.yaml")
    assert isinstance(manifest, dict)
    for index, interpretation in enumerate(manifest["interpretations"], start=1):
        interpretation["status"] = "APPROVED"
        interpretation["reviewed_by"] = "SYNTHETIC.INDEPENDENT.REVIEWER"
        interpretation["decision_record_id"] = f"SYNTHETIC.INTERPRETATION.{index:03d}"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    draft = validate_draft_rule_pack(root)
    documents = load_declared_candidate_documents(root, draft)
    by_path = {item.source_file: item.content for item in documents}
    assert draft.manifest is not None
    suites = tuple(
        EditorialRuleTestSuiteV0.model_validate(
            parse_editorial_yaml(by_path[item.path], source_file=item.path)
        )
        for item in draft.manifest.test_vector_files
    )
    return build_piemonte_publication_readiness(
        draft,
        documents,
        suites,
        candidate_id="PIEMONTE.VDPMI2026.CANDIDATE.001",
        candidate_created_at="2026-08-02T10:00:00Z",
        candidate_created_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        run_id="PIEMONTE.VDPMI2026.RUN.001",
        executed_at="2026-08-02T10:05:00Z",
        executed_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
        evaluation_id="PIEMONTE.VDPMI2026.POLICY-EVALUATION.001",
        evaluated_at="2026-08-02T10:10:00Z",
        evaluated_by="YEPA_RESEARCH_GIANLUCA_LAMMINO",
    ).bundle


def test_real_blocked_bundle_invariants_and_round_trip() -> None:
    bundle = real_bundle()
    assert bundle.status is PublicationReadinessStatus.BLOCKED
    assert bundle.human_review_checklist == required_human_review_checklist()
    assert tuple(item.reason_code for item in bundle.findings) == (
        ReadinessFindingCode.CANDIDATE_PREPARATION_BLOCKED,
        ReadinessFindingCode.INTERPRETATION_APPROVAL_REQUIRED,
    )
    assert PublicationReadinessBundleV0.model_validate_json(bundle.model_dump_json()) == bundle


def test_models_are_strict_frozen_and_extra_forbid() -> None:
    bundle = real_bundle()
    with pytest.raises(ValidationError):
        bundle.pack_id = "CHANGED"  # type: ignore[misc]
    payload = json.loads(bundle.model_dump_json())
    payload["unexpected"] = True
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)
    payload = bundle.model_dump(mode="python")
    payload["warning_summary"] = list(payload["warning_summary"])
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)


def test_rehashed_catalog_tampering_is_rejected_by_invariants() -> None:
    payload = real_bundle().model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    payload["declared_rule_count"] = 11
    payload["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **payload
    )
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)


def test_rehashed_review_catalog_tampering_is_rejected_by_invariants() -> None:
    payload = real_bundle().model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    payload["interpretation_review_catalog"] = payload["interpretation_review_catalog"][:-1]
    payload["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **payload
    )
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)


def test_partial_official_metrics_and_downstream_digests_are_rejected() -> None:
    payload = real_bundle().model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    payload["official_completed_case_count"] = 48
    payload["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **payload
    )
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)


def test_dynamic_or_sensitive_finding_message_is_rejected() -> None:
    payload = real_bundle().model_dump(mode="python")
    payload["findings"][0]["message"] = "upstream exception leaked here"
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)


def test_rehashed_readiness_finding_on_real_candidate_blocked_bundle_is_rejected() -> None:
    payload = real_bundle().model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    readiness_finding = PublicationReadinessFinding(
        reason_code=ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET,
        message=FINDING_MESSAGES[ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET],
    )
    payload["findings"] = (*payload["findings"], readiness_finding)
    payload["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **payload
    )
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)


def test_rehashed_missing_readiness_finding_for_final_metrics_gap_is_rejected(
    tmp_path: Path,
) -> None:
    payload = reviewed_bundle(tmp_path).model_dump(
        mode="python", exclude={"readiness_bundle_sha256"}
    )
    readiness_finding = PublicationReadinessFinding(
        reason_code=ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET,
        message=FINDING_MESSAGES[ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET],
    )
    payload["official_direct_coverage_basis_points"] = 9_999
    payload["status"] = PublicationReadinessStatus.BLOCKED
    payload["findings"] = (readiness_finding,)
    payload["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **payload
    )
    gap_bundle = PublicationReadinessBundleV0.model_validate(payload)

    missing = gap_bundle.model_dump(mode="python", exclude={"readiness_bundle_sha256"})
    missing["findings"] = ()
    missing["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **missing
    )
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(missing)


@pytest.mark.parametrize(
    "transition",
    [
        "candidate_absent",
        "ready_to_blocked",
        "runner_blocked_missing",
        "report_decision_mismatch",
        "report_not_passed_missing",
        "policy_blocked_missing",
        "policy_not_satisfied_missing",
    ],
)
def test_hash_coherent_state_machine_tampering_is_rejected(
    transition: str,
    tmp_path: Path,
) -> None:
    payload = reviewed_bundle(tmp_path).model_dump(
        mode="python", exclude={"readiness_bundle_sha256"}
    )
    fallback = PublicationReadinessFinding(
        reason_code=ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET,
        message=FINDING_MESSAGES[ReadinessFindingCode.READINESS_REQUIREMENTS_NOT_MET],
    )
    payload["status"] = PublicationReadinessStatus.BLOCKED
    payload["findings"] = (fallback,)
    if transition == "candidate_absent":
        payload["candidate_sha256"] = None
    elif transition == "ready_to_blocked":
        pass
    elif transition == "runner_blocked_missing":
        payload["test_report_sha256"] = None
        payload["test_report_passed"] = None
        payload["policy_evaluation_sha256"] = None
        payload["publication_policy_satisfied"] = None
        for field in (
            "official_completed_case_count",
            "official_passed_case_count",
            "official_failed_case_count",
            "official_blocked_case_count",
            "official_direct_coverage_basis_points",
            "official_execution_coverage_basis_points",
        ):
            payload[field] = None
    elif transition == "report_not_passed_missing":
        payload["official_passed_case_count"] = 47
        payload["official_failed_case_count"] = 1
        payload["test_report_passed"] = False
    elif transition == "report_decision_mismatch":
        payload["test_report_passed"] = False
        report_finding = PublicationReadinessFinding(
            reason_code=ReadinessFindingCode.TEST_REPORT_NOT_PASSED,
            message=FINDING_MESSAGES[ReadinessFindingCode.TEST_REPORT_NOT_PASSED],
        )
        payload["findings"] = (report_finding,)
    elif transition == "policy_blocked_missing":
        payload["policy_evaluation_sha256"] = None
        payload["publication_policy_satisfied"] = None
    else:
        payload["publication_policy_satisfied"] = False
    payload["readiness_bundle_sha256"] = publication_readiness_bundle_record_sha256(
        **payload
    )
    with pytest.raises(ValidationError):
        PublicationReadinessBundleV0.model_validate(payload)
