from __future__ import annotations

from datetime import date

import pytest
from pre_eligibility_evaluation_builders import (
    evaluation_inputs,
    rebound_first_rule,
    rebound_snapshot,
)

import afos_api.rule_packs.pre_eligibility_evaluation as coordinator
from afos_api.rule_packs import evaluate_pre_eligibility_case
from afos_api.rule_packs.case_intake_models import PreEligibilityCaseSnapshot
from afos_api.rule_packs.pre_eligibility_evaluation_models import (
    FINDING_MESSAGES,
    PreEligibilityEvaluationReasonCode,
    PreEligibilityEvaluationStatus,
)
from afos_api.rule_packs.runtime_evaluation_models import (
    BLOCKING_MESSAGES,
    EvaluatedRuleIdentity,
    RuntimeEvaluationBlockingFinding,
    RuntimeEvaluationBlockingReasonCode,
    RuntimeEvaluationOutcome,
    RuntimeEvaluationReport,
    RuntimeEvaluationStatus,
)
from afos_api.rules.models import (
    AggregateState,
    BooleanValue,
    EvaluationContext,
    Operator,
    PredicateApplicability,
    StringValue,
)


def _attrs(value):
    return {name: getattr(value, name) for name in type(value).model_fields}


def _runtime_report(snapshot, pack):
    runtime = coordinator.evaluate_executable_rule_pack(
        pack, snapshot.facts, snapshot.evaluation_context
    )
    assert runtime.report is not None
    return runtime.report


def _report_values(report):
    return {
        name: getattr(report, name)
        for name in RuntimeEvaluationReport.model_fields
        if name != "runtime_evaluation_report_sha256"
    }


def _rehashed_report(report, **changes):
    from afos_api.rule_packs.runtime_evaluation_hashes import (
        runtime_evaluation_report_record_sha256,
    )

    values = {**_report_values(report), **changes}
    return RuntimeEvaluationReport(
        **values,
        runtime_evaluation_report_sha256=runtime_evaluation_report_record_sha256(**values),
    )


def _runtime_outcome(report):
    return RuntimeEvaluationOutcome(
        status=RuntimeEvaluationStatus.COMPLETED,
        report=report,
        blocking_findings=(),
    )


def _assert_runtime_report_rejected(monkeypatch, snapshot, pack, runtime):
    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", lambda *args: runtime)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.evaluation is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH
    )


@pytest.mark.parametrize(
    ("value", "state"),
    [
        ("IT-21", AggregateState.ELIGIBLE),
        (None, AggregateState.NOT_DETERMINABLE),
        ("OTHER", AggregateState.NOT_ELIGIBLE),
    ],
)
def test_valid_cases_complete_for_every_eligibility_result(value, state):
    snapshot, pack = evaluation_inputs(value=value)
    before = (snapshot.model_dump_json(), pack.model_dump_json())
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.status is PreEligibilityEvaluationStatus.COMPLETED
    assert outcome.evaluation is not None
    assert outcome.evaluation.aggregate_state is state
    assert outcome.blocking_findings == ()
    assert (snapshot.model_dump_json(), pack.model_dump_json()) == before


@pytest.mark.parametrize("rule_count", [2, 100])
def test_multiple_and_maximum_rules_complete(rule_count):
    snapshot, pack = evaluation_inputs(rule_count=rule_count)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.evaluation is not None
    assert outcome.evaluation.total_rules == rule_count
    assert len(outcome.evaluation.evaluated_rule_ids) == rule_count


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        (
            {"pack_id": "OTHER.PACK"},
            PreEligibilityEvaluationReasonCode.CASE_PACK_IDENTITY_MISMATCH,
        ),
        (
            {"pack_version": "9.9.9"},
            PreEligibilityEvaluationReasonCode.CASE_PACK_IDENTITY_MISMATCH,
        ),
        (
            {"pack_semantic_sha256": "0" * 64},
            PreEligibilityEvaluationReasonCode.DRAFT_PROVENANCE_MISMATCH,
        ),
        (
            {"measure_id": "IT.PIE.OTHER"},
            PreEligibilityEvaluationReasonCode.CASE_MEASURE_BINDING_MISMATCH,
        ),
        (
            {"measure_version": "other-version"},
            PreEligibilityEvaluationReasonCode.CASE_MEASURE_BINDING_MISMATCH,
        ),
    ],
)
def test_identity_and_provenance_mismatches_block_without_runtime(monkeypatch, changes, code):
    snapshot, pack = evaluation_inputs()
    snapshot = rebound_snapshot(snapshot, **changes)
    calls = 0

    def forbidden(*args):
        nonlocal calls
        calls += 1
        raise AssertionError("runtime must not run")

    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", forbidden)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.status is PreEligibilityEvaluationStatus.BLOCKED
    assert outcome.evaluation is None
    assert code in {item.reason_code for item in outcome.blocking_findings}
    assert calls == 0


def test_period_mismatch_blocks_before_runtime(monkeypatch):
    snapshot, pack = evaluation_inputs()
    snapshot = rebound_snapshot(
        snapshot,
        pack_effective_from=date(2026, 1, 2),
        pack_effective_to=date(2026, 12, 31),
    )
    calls = 0

    def forbidden(*args):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", forbidden)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.TEMPORAL_BINDING_MISMATCH
    )
    assert calls == 0


def test_catalog_missing_rule_blocks():
    snapshot, _ = evaluation_inputs(rule_count=2)
    _, one_rule_pack = evaluation_inputs(rule_count=1)
    outcome = evaluate_pre_eligibility_case(snapshot, one_rule_pack)
    assert outcome.evaluation is None
    assert PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH in {
        item.reason_code for item in outcome.blocking_findings
    }


def test_catalog_added_rule_blocks():
    snapshot, _ = evaluation_inputs(rule_count=1)
    _, two_rule_pack = evaluation_inputs(rule_count=2)
    outcome = evaluate_pre_eligibility_case(snapshot, two_rule_pack)
    assert outcome.evaluation is None
    assert PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH in {
        item.reason_code for item in outcome.blocking_findings
    }


@pytest.mark.parametrize(
    "rule_changes",
    [
        {"rule_version": "2.0.0"},
        {"fact_path": "changed.requirement"},
        {"expected": BooleanValue(type="boolean", value=True)},
        {
            "applicability": PredicateApplicability(
                mode="predicate",
                fact_path="changed.applicability",
                operator=Operator.EQUALS,
                expected=StringValue(type="string", value="YES"),
            )
        },
        {
            "applicability": PredicateApplicability(
                mode="predicate",
                fact_path="operating_unit.region_code",
                operator=Operator.EQUALS,
                expected=StringValue(type="string", value="IT-21"),
            )
        },
    ],
    ids=("version", "requirement-path", "fact-type", "applicability-path", "role"),
)
def test_hash_coherent_rule_semantic_changes_break_fact_catalog_binding(rule_changes):
    snapshot, pack = evaluation_inputs()
    changed_pack = rebound_first_rule(pack, **rule_changes)
    outcome = evaluate_pre_eligibility_case(snapshot, changed_pack)
    assert outcome.evaluation is None
    assert PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH in {
        item.reason_code for item in outcome.blocking_findings
    }


def test_hash_coherent_incomplete_snapshot_catalog_is_rejected():
    snapshot, pack = evaluation_inputs(rule_count=2, value=None)
    catalog = snapshot.expected_fact_catalog[:1]
    changed = rebound_snapshot(
        snapshot,
        expected_fact_catalog=catalog,
        missing_fact_paths=tuple(sorted({item.fact_path for item in catalog})),
    )
    outcome = evaluate_pre_eligibility_case(changed, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.FACT_CATALOG_BINDING_MISMATCH
    )


def test_exists_operator_blocks_when_type_cannot_be_reconstructed():
    snapshot, pack = evaluation_inputs()
    changed_pack = rebound_first_rule(pack, operator=Operator.EXISTS, expected=None)
    outcome = evaluate_pre_eligibility_case(snapshot, changed_pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RULE_CATALOG_BINDING_MISMATCH
    )


def test_cross_rule_fact_type_conflict_blocks_catalog_reconstruction():
    snapshot, pack = evaluation_inputs(rule_count=2)
    changed_pack = rebound_first_rule(pack, expected=BooleanValue(type="boolean", value=True))
    outcome = evaluate_pre_eligibility_case(snapshot, changed_pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RULE_CATALOG_BINDING_MISMATCH
    )


def test_duplicate_rule_id_and_out_of_period_constructed_inputs_fail_closed():
    snapshot, pack = evaluation_inputs()
    duplicate = type(pack).model_construct(
        **{**_attrs(pack), "entries": (pack.entries[0], pack.entries[0])}
    )
    outside = PreEligibilityCaseSnapshot.model_construct(
        **{
            **_attrs(snapshot),
            "as_of": date(2030, 1, 1),
            "evaluation_context": EvaluationContext(
                evaluation_id=snapshot.case_id, as_of=date(2030, 1, 1)
            ),
        }
    )
    for supplied_snapshot, supplied_pack in ((snapshot, duplicate), (outside, pack)):
        outcome = evaluate_pre_eligibility_case(supplied_snapshot, supplied_pack)
        assert outcome.blocking_findings[0].reason_code is (
            PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED
        )


@pytest.mark.parametrize("target", ["snapshot", "pack"])
def test_model_construct_and_subclass_inputs_are_rejected(target):
    snapshot, pack = evaluation_inputs()
    if target == "snapshot":
        supplied = PreEligibilityCaseSnapshot.model_construct(
            **{**_attrs(snapshot), "case_snapshot_sha256": "0" * 64}
        )
        outcome = evaluate_pre_eligibility_case(supplied, pack)
    else:
        supplied = type(pack).model_construct(
            **{**_attrs(pack), "executable_rule_pack_sha256": "0" * 64}
        )
        outcome = evaluate_pre_eligibility_case(snapshot, supplied)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED
    )

    class SnapshotSubclass(PreEligibilityCaseSnapshot):
        pass

    subclass = SnapshotSubclass.model_validate_json(snapshot.model_dump_json())
    outcome = evaluate_pre_eligibility_case(subclass, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED
    )


def test_foreign_and_hostile_serialization_are_sanitized():
    _, pack = evaluation_inputs()
    marker = "C:/customer/private-secret.pdf"

    class Hostile:
        def model_dump_json(self):
            raise RuntimeError(marker)

    outcome = evaluate_pre_eligibility_case(Hostile(), pack)  # type: ignore[arg-type]
    assert outcome.evaluation is None
    assert marker not in outcome.model_dump_json()


def test_runtime_is_called_exactly_once_on_valid_path(monkeypatch):
    snapshot, pack = evaluation_inputs()
    real = coordinator.evaluate_executable_rule_pack
    calls = 0

    def counted(*args):
        nonlocal calls
        calls += 1
        return real(*args)

    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", counted)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.status is PreEligibilityEvaluationStatus.COMPLETED
    assert calls == 1


def test_runtime_blocked_produces_no_partial_artifact(monkeypatch):
    snapshot, pack = evaluation_inputs()
    blocked = RuntimeEvaluationOutcome(
        status=RuntimeEvaluationStatus.BLOCKED,
        report=None,
        blocking_findings=(
            RuntimeEvaluationBlockingFinding(
                reason_code=RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED,
                message=BLOCKING_MESSAGES[RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED],
            ),
        ),
    )
    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", lambda *args: blocked)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.status is PreEligibilityEvaluationStatus.BLOCKED
    assert outcome.evaluation is None
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_BLOCKED
    )


def test_incoherent_runtime_outcome_is_rejected(monkeypatch):
    snapshot, pack = evaluation_inputs()
    incoherent = RuntimeEvaluationOutcome.model_construct(
        status=RuntimeEvaluationStatus.COMPLETED,
        report=None,
        blocking_findings=(),
    )
    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", lambda *args: incoherent)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH
    )


def test_hash_coherent_misbound_runtime_outcome_is_rejected(monkeypatch):
    snapshot, pack = evaluation_inputs()
    report = _rehashed_report(_runtime_report(snapshot, pack), pack_id="OTHER.PACK")
    _assert_runtime_report_rejected(monkeypatch, snapshot, pack, _runtime_outcome(report))


def test_runtime_rule_sha_exact_match_is_preserved():
    snapshot, pack = evaluation_inputs(rule_count=2)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.evaluation is not None
    assert tuple(
        item.executable_rule_sha256
        for item in outcome.evaluation.runtime_evaluation_report.evaluated_rules
    ) == tuple(item.executable_rule_sha256 for item in pack.entries)


def test_runtime_rule_sha_changed_without_rehash_is_rejected(monkeypatch):
    snapshot, pack = evaluation_inputs()
    report = _runtime_report(snapshot, pack)
    identity = report.evaluated_rules[0]
    changed = EvaluatedRuleIdentity(
        rule_id=identity.rule_id,
        rule_version=identity.rule_version,
        executable_rule_sha256="0" * 64,
    )
    invalid_report = RuntimeEvaluationReport.model_construct(
        **{
            **_report_values(report),
            "evaluated_rules": (changed,),
            "runtime_evaluation_report_sha256": report.runtime_evaluation_report_sha256,
        }
    )
    invalid_runtime = RuntimeEvaluationOutcome.model_construct(
        status=RuntimeEvaluationStatus.COMPLETED,
        report=invalid_report,
        blocking_findings=(),
    )
    _assert_runtime_report_rejected(monkeypatch, snapshot, pack, invalid_runtime)


@pytest.mark.parametrize("mode", ["changed", "other-rule", "reordered"])
def test_hash_coherent_runtime_rule_catalog_mismatch_is_rejected(monkeypatch, mode):
    snapshot, pack = evaluation_inputs(rule_count=2)
    report = _runtime_report(snapshot, pack)
    identities = list(report.evaluated_rules)
    if mode == "changed":
        first = identities[0]
        identities[0] = EvaluatedRuleIdentity(
            rule_id=first.rule_id,
            rule_version=first.rule_version,
            executable_rule_sha256="0" * 64,
        )
    elif mode == "other-rule":
        first = identities[0]
        identities[0] = EvaluatedRuleIdentity(
            rule_id=first.rule_id,
            rule_version=first.rule_version,
            executable_rule_sha256=identities[1].executable_rule_sha256,
        )
    else:
        identities.reverse()
    values = {**_report_values(report), "evaluated_rules": tuple(identities)}
    from afos_api.rule_packs.runtime_evaluation_hashes import (
        runtime_evaluation_report_record_sha256,
    )

    digest = runtime_evaluation_report_record_sha256(**values)
    if mode == "reordered":
        changed_report = RuntimeEvaluationReport.model_construct(
            **values, runtime_evaluation_report_sha256=digest
        )
        runtime = RuntimeEvaluationOutcome.model_construct(
            status=RuntimeEvaluationStatus.COMPLETED,
            report=changed_report,
            blocking_findings=(),
        )
    else:
        runtime = _runtime_outcome(
            RuntimeEvaluationReport(**values, runtime_evaluation_report_sha256=digest)
        )
    _assert_runtime_report_rejected(monkeypatch, snapshot, pack, runtime)


@pytest.mark.parametrize(
    "changes",
    [
        {"measure_id": "OTHER.MEASURE"},
        {"measure_version": "other-version"},
        {"measure_id": "OTHER.MEASURE", "measure_version": "other-version"},
    ],
)
def test_hash_coherent_runtime_measure_mismatch_is_rejected(monkeypatch, changes):
    snapshot, pack = evaluation_inputs()
    report = _rehashed_report(_runtime_report(snapshot, pack), **changes)
    _assert_runtime_report_rejected(monkeypatch, snapshot, pack, _runtime_outcome(report))


def test_runtime_measure_exact_match_is_preserved():
    snapshot, pack = evaluation_inputs()
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.evaluation is not None
    report = outcome.evaluation.runtime_evaluation_report
    assert (report.measure_id, report.measure_version) == (
        pack.measure_id,
        pack.measure_version,
    )
    assert (report.measure_id, report.measure_version) == (
        snapshot.measure_id,
        snapshot.measure_version,
    )


@pytest.mark.parametrize("mode", ["added", "removed", "replaced", "reordered"])
def test_runtime_available_evidence_mismatch_is_rejected(monkeypatch, mode):
    snapshot, pack = evaluation_inputs()
    report = _runtime_report(snapshot, pack)
    if mode == "added":
        evidence = (*report.available_evidence_ids, "extra-evidence")
    elif mode == "removed":
        evidence = ()
    elif mode == "replaced":
        evidence = ("replacement-evidence",)
    else:
        evidence = ("z-evidence", "a-evidence")
    values = {**_report_values(report), "available_evidence_ids": evidence}
    from afos_api.rule_packs.runtime_evaluation_hashes import (
        runtime_evaluation_report_record_sha256,
    )

    digest = runtime_evaluation_report_record_sha256(**values)
    try:
        changed_report = RuntimeEvaluationReport(**values, runtime_evaluation_report_sha256=digest)
        runtime = _runtime_outcome(changed_report)
    except Exception:
        changed_report = RuntimeEvaluationReport.model_construct(
            **values, runtime_evaluation_report_sha256=digest
        )
        runtime = RuntimeEvaluationOutcome.model_construct(
            status=RuntimeEvaluationStatus.COMPLETED,
            report=changed_report,
            blocking_findings=(),
        )
    _assert_runtime_report_rejected(monkeypatch, snapshot, pack, runtime)


@pytest.mark.parametrize("value", ["IT-21", None])
def test_runtime_available_evidence_exact_set_is_preserved(value):
    snapshot, pack = evaluation_inputs(value=value)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.evaluation is not None
    expected = tuple(
        sorted(
            observation.evidence.evidence_id
            for fact in snapshot.facts.facts
            for observation in fact.observations
        )
    )
    assert outcome.evaluation.runtime_evaluation_report.available_evidence_ids == expected


def test_coordinator_calls_only_public_runtime_boundary(monkeypatch):
    snapshot, pack = evaluation_inputs()
    runtime = coordinator.evaluate_executable_rule_pack(
        pack, snapshot.facts, snapshot.evaluation_context
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("forbidden workflow called directly")

    import afos_api.rule_packs.approval as approval
    import afos_api.rule_packs.candidate as candidate
    import afos_api.rule_packs.publication_policy as publication_policy
    import afos_api.rule_packs.release as release
    import afos_api.rule_packs.runner as runner

    monkeypatch.setattr(candidate, "prepare_candidate", forbidden)
    monkeypatch.setattr(runner, "run_candidate_tests", forbidden)
    monkeypatch.setattr(publication_policy, "evaluate_publication_policy", forbidden)
    monkeypatch.setattr(approval, "evaluate_approval_record", forbidden)
    monkeypatch.setattr(release, "build_publication_release", forbidden)
    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", lambda *args: runtime)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.status is PreEligibilityEvaluationStatus.COMPLETED


def test_runtime_exception_and_hostile_outcome_are_sanitized(monkeypatch):
    snapshot, pack = evaluation_inputs()
    marker = "C:/customer/secret-runtime.txt"

    def fail(*args):
        raise RuntimeError(marker)

    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", fail)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert marker not in outcome.model_dump_json()
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_BLOCKED
    )

    class Hostile:
        @property
        def status(self):
            raise RuntimeError(marker)

    monkeypatch.setattr(coordinator, "evaluate_executable_rule_pack", lambda *args: Hostile())
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert marker not in outcome.model_dump_json()
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RUNTIME_EVALUATION_MISMATCH
    )


def test_result_hash_failure_is_sanitized_without_partial_artifact(monkeypatch):
    snapshot, pack = evaluation_inputs()
    marker = "C:/customer/private-result.txt"

    def fail(**values):
        raise RuntimeError(marker)

    monkeypatch.setattr(coordinator, "pre_eligibility_evaluation_record_sha256", fail)
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert outcome.evaluation is None
    assert marker not in outcome.model_dump_json()
    assert outcome.blocking_findings[0].reason_code is (
        PreEligibilityEvaluationReasonCode.RESULT_CONSTRUCTION_FAILED
    )


def test_fact_set_and_context_incoherence_fail_input_revalidation():
    snapshot, pack = evaluation_inputs()
    bad_facts = PreEligibilityCaseSnapshot.model_construct(
        **{**_attrs(snapshot), "present_fact_paths": ()}
    )
    bad_context = PreEligibilityCaseSnapshot.model_construct(
        **{
            **_attrs(snapshot),
            "evaluation_context": EvaluationContext(
                evaluation_id="other-case", as_of=snapshot.as_of
            ),
        }
    )
    for supplied in (bad_facts, bad_context):
        outcome = evaluate_pre_eligibility_case(supplied, pack)
        assert outcome.blocking_findings[0].reason_code is (
            PreEligibilityEvaluationReasonCode.INPUT_REVALIDATION_FAILED
        )


def test_findings_are_static_sanitized_and_output_has_no_documents():
    snapshot, pack = evaluation_inputs()
    snapshot = rebound_snapshot(snapshot, pack_id="OTHER")
    outcome = evaluate_pre_eligibility_case(snapshot, pack)
    assert all(
        item.message == FINDING_MESSAGES[item.reason_code] for item in outcome.blocking_findings
    )
    valid = evaluate_pre_eligibility_case(*evaluation_inputs())
    payload = valid.model_dump_json()
    for forbidden in ("document_catalog", "observations", "document_id", "content_sha256"):
        assert forbidden not in payload
