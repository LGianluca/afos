import hashlib

from rule_pack_builders import (
    completed_governed_approval_record,
    completed_governed_publication_release,
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    valid_automated_review_evidence,
    valid_human_approval_attestation,
    valid_publication_policy,
)
from test_pre_eligibility_governance import governed_inputs
from test_release_registry_governance import registry, request

from afos_api.rule_packs.approval_governance_models import AssuranceLevel
from afos_api.rule_packs.pre_eligibility_governance import (
    build_pre_eligibility_dossier_v1,
    evaluate_pre_eligibility_case_v1,
    render_pre_eligibility_dossier_markdown_v1,
)
from afos_api.rule_packs.release_registry_governance import resolve_executable_rule_pack_v1
from afos_api.rule_packs.runtime_evaluation_governance import evaluate_executable_rule_pack_v1


def test_governed_v1_chain_golden_hashes(tmp_path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    policy_evaluation = completed_policy_evaluation(candidate, report, policy)
    human = valid_human_approval_attestation(candidate, report, policy, policy_evaluation)
    automated = valid_automated_review_evidence(candidate, report, policy, policy_evaluation)
    approval = completed_governed_approval_record(candidate, report, policy, policy_evaluation)
    release, pack = completed_governed_publication_release(
        candidate, report, policy, policy_evaluation, approval
    )
    assert (
        human.attestation_sha256
        == "adbac1d2885af615aef60bf22b4f1680f4486060949d02c4d09ffd661b180b3d"
    )
    assert (
        automated.evidence_sha256
        == "c4d7277e6c5ac4e33fbb142d8eeb9f134dc0a2ef7d8df0868ed4f9db55938d71"
    )
    assert (
        approval.approval_record_sha256
        == "88cc2a6645c3dea31439e424e4e8e4aa9a11ae4bb793f42e750be5841c283c60"
    )
    assert (
        release.release_sha256 == "033c74744c8388a78f46b9c3fa874f185799079c54173e5c2eb0ac58a51600c6"
    )
    assert (
        pack.executable_rule_pack_sha256
        == "c228857ee0763323ba0bb3a775863e547c8072f784a5785611670df341d64d21"
    )

    registry_root = tmp_path / "registry"
    registry_root.mkdir()
    governed_registry = registry(registry_root)
    resolution = resolve_executable_rule_pack_v1(
        governed_registry,
        request(governed_registry.entries[0].executable_rule_pack, AssuranceLevel.HUMAN_CONFIRMED),
    )
    assert (
        governed_registry.entries[0].registry_entry_sha256
        == "6b8beba8f83304914688e1d9e2ab3b10bafcdb66bf2ec782ec5cc711908d7060"
    )
    assert (
        governed_registry.registry_sha256
        == "fae9c8edd1d07b66ab551b62555d140ea3f2cac0c949ba4fe7325531b835c0d7"
    )
    assert resolution.resolution_record is not None
    assert (
        resolution.resolution_record.resolution_sha256
        == "2d354d50e7f7cfe6d62e8ddf7b8c8386749453880c56a38278d55d83d80e5a30"
    )

    case_root = tmp_path / "case"
    case_root.mkdir()
    case, governed_pack = governed_inputs(case_root)
    runtime = evaluate_executable_rule_pack_v1(governed_pack, case.facts, case.evaluation_context)
    evaluation = evaluate_pre_eligibility_case_v1(case, governed_pack)
    dossier = build_pre_eligibility_dossier_v1(case, governed_pack, evaluation)
    assert (
        runtime.report is not None
        and evaluation.evaluation is not None
        and dossier.dossier is not None
    )
    markdown = render_pre_eligibility_dossier_markdown_v1(dossier.dossier)
    assert (
        runtime.report.runtime_evaluation_report_sha256
        == "2efb8d486cb0513aa8ae156bc2df43a324bc473a1ca38266179815511103d1d9"
    )
    assert (
        evaluation.evaluation.pre_eligibility_evaluation_sha256
        == "810d0cf3a543a10f2d9628391438b95cfddf1bcccab63a8f722460a8cf9104ff"
    )
    assert (
        dossier.dossier.pre_eligibility_dossier_sha256
        == "2dc18570de62dd9b45a7618432073dae3695623d6c53f0b2b27962cf7e83a499"
    )
    assert (
        hashlib.sha256(markdown.encode()).hexdigest()
        == "065c74f5de4f9bb030335187b5e0b945dd1ae942814444b04eb4b147c5f7f694"
    )
