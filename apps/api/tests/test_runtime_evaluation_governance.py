from rule_pack_builders import (
    completed_governed_approval_record,
    completed_governed_publication_release,
    completed_policy_evaluation,
    completed_test_report,
    prepared_candidate,
    runtime_evaluation_context,
    runtime_fact_set,
    valid_publication_policy,
)

from afos_api.rule_packs.approval_governance_models import AssuranceLevel
from afos_api.rule_packs.runtime_evaluation_governance import (
    RuntimeEvaluationReportV1,
    evaluate_executable_rule_pack_v1,
)
from afos_api.rule_packs.runtime_evaluation_models import RuntimeEvaluationStatus


def test_runtime_v1_propagates_hash_relevant_assurance(tmp_path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_governed_approval_record(candidate, report, policy, evaluation)
    _, pack = completed_governed_publication_release(
        candidate, report, policy, evaluation, approval
    )
    outcome = evaluate_executable_rule_pack_v1(
        pack, runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.COMPLETED
    assert outcome.report is not None
    assert outcome.report.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert (
        RuntimeEvaluationReportV1.model_validate_json(outcome.report.model_dump_json())
        == outcome.report
    )


def test_runtime_v1_rejects_legacy_pack() -> None:
    from rule_pack_builders import executable_rule_pack

    outcome = evaluate_executable_rule_pack_v1(
        executable_rule_pack(), runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.BLOCKED
    assert outcome.report is None


def test_runtime_v1_preflight_blocks_before_rule_engine(tmp_path, monkeypatch) -> None:
    from afos_api.rule_packs import runtime_evaluation_governance as governed_runtime

    candidate = prepared_candidate(tmp_path / "pack")
    report = completed_test_report(candidate)
    policy = valid_publication_policy()
    evaluation = completed_policy_evaluation(candidate, report, policy)
    approval = completed_governed_approval_record(candidate, report, policy, evaluation)
    _, pack = completed_governed_publication_release(
        candidate, report, policy, evaluation, approval
    )
    calls = 0

    def counted(*_args):
        nonlocal calls
        calls += 1
        raise AssertionError("engine must not run")

    monkeypatch.setattr(governed_runtime, "evaluate_rule", counted)
    hostile = pack.model_copy(update={"entries": list(pack.entries)})
    outcome = evaluate_executable_rule_pack_v1(
        hostile, runtime_fact_set(), runtime_evaluation_context()
    )
    assert outcome.status is RuntimeEvaluationStatus.BLOCKED
    assert outcome.report is None
    assert calls == 0
