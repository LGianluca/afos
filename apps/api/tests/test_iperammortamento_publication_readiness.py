from __future__ import annotations

import ast
import builtins
import hashlib
import inspect
import io
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

import app.api.rule_packs.iperammortamento_publication_readiness as readiness
import app.api.rule_packs.iperammortamento_publication_readiness_cli as readiness_cli
import app.api.rule_packs.iperammortamento_runner as runner_boundary
from app.models.candidate import CandidatePreparationOutcome, PublicationCandidate
from app.models.publication_policy import (
    BLOCKING_MESSAGES,
    PublicationPolicyBlockingFinding,
    PublicationPolicyBlockingReasonCode,
    PublicationPolicyDecision,
    PublicationPolicyEvaluation,
    PublicationPolicyOutcome,
    PublicationPolicyOutcomeStatus,
    PublicationPolicyV0,
    evaluate_policy_violations,
)
from app.models.runner import (
    RuleResultMismatchField,
    TestCaseStatus,
    TestRunOutcome,
    TestRunOutcomeStatus,
    TestRunReport,
    TestRunReportStatus,
    build_coverage,
)
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.candidate_hashes import artifact_set_sha256, candidate_record_sha256
from app.api.rule_packs.iperammortamento_candidate_snapshot import (
    build_iperammortamento_candidate_snapshot,
)
from app.api.rule_packs.iperammortamento_publication_readiness import (
    IperammortamentoPublicationReadinessError,
    IperammortamentoReadinessReasonCode,
    build_iperammortamento_publication_readiness,
    readiness_sha256,
)
from app.api.rule_packs.iperammortamento_runner import (
    IperammortamentoRunnerEnvelope,
    IperammortamentoRunnerError,
    IperammortamentoRunnerReasonCode,
    run_iperammortamento_candidate_snapshot,
    validate_iperammortamento_runner_envelope,
)
from app.api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_record_sha256,
    publication_policy_record_sha256,
)
from app.api.rule_packs.runner_hashes import (
    test_report_record_sha256 as report_record_sha256,
)
from app.api.rule_packs.validator import validate_draft_rule_pack

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PACK_ROOT = REPOSITORY_ROOT / "rule-packs/it/national/iperammortamento-2026-2028"
CANDIDATE_ID = "IT.NAT.IPERAMM2026.CANDIDATE.001"
CANDIDATE_SHA256 = "f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232"
ARTIFACT_SET_SHA256 = "1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d"
RUN_ID = "IT.NAT.IPERAMM2026.RUN.001"
REPORT_SHA256 = "8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7"
EXECUTION_SHA256 = "5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904"
ACTOR = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
EVALUATION_ID = "IT.NAT.IPERAMM2026.READINESS.001"
EVALUATED_AT = "2026-08-17T11:32:00Z"
POLICY_SHA256 = "cdce8988e76b00b55555fbbe98057db22d5c0e7a68e509d9ff3b50a396ad30df"
EVALUATION_SHA256 = "dfc6d9d5f8f697c131782edf341352e9fc7702b93fcdc68b9f6f350370d600e1"
READINESS_SHA256 = "95601bef009d9852c68661985effcde24e3c099c1a7aa2e7fcfb73cbbeee0326"

METADATA = {
    "expected_candidate_id": CANDIDATE_ID,
    "expected_candidate_sha256": CANDIDATE_SHA256,
    "expected_run_id": RUN_ID,
    "expected_test_report_sha256": REPORT_SHA256,
    "expected_executed_at": "2026-08-17T11:31:00Z",
    "expected_executed_by": ACTOR,
    "evaluation_id": EVALUATION_ID,
    "evaluated_at": EVALUATED_AT,
    "evaluated_by": ACTOR,
}


@pytest.fixture(scope="module")
def candidate_outcome() -> CandidatePreparationOutcome:
    draft = validate_draft_rule_pack(PACK_ROOT)
    documents = load_declared_candidate_documents(PACK_ROOT, draft)
    return build_iperammortamento_candidate_snapshot(
        draft,
        documents,
        candidate_id=CANDIDATE_ID,
        created_at="2026-08-17T11:30:00Z",
        created_by=ACTOR,
    )


@pytest.fixture(scope="module")
def successful_envelope(
    candidate_outcome: CandidatePreparationOutcome,
) -> IperammortamentoRunnerEnvelope:
    return run_iperammortamento_candidate_snapshot(
        candidate_outcome,
        expected_candidate_id=CANDIDATE_ID,
        expected_candidate_sha256=CANDIDATE_SHA256,
        run_id=RUN_ID,
        executed_at="2026-08-17T11:31:00Z",
        executed_by=ACTOR,
    )


def _build(envelope: IperammortamentoRunnerEnvelope, **changes: str):
    return build_iperammortamento_publication_readiness(
        envelope, **{**METADATA, **changes}
    )


def _assert_code(
    raised: pytest.ExceptionInfo[IperammortamentoPublicationReadinessError],
    code: IperammortamentoReadinessReasonCode,
) -> None:
    assert raised.value.code is code
    assert str(raised.value) == code.value.lower().replace("_", " ")


def _rehash_report(report: TestRunReport, **changes: object) -> TestRunReport:
    values = report.model_dump(mode="python", exclude={"test_report_sha256"})
    values.update(changes)
    return TestRunReport(
        **values,
        test_report_sha256=report_record_sha256(**values),
    )


def _rehash_candidate(candidate: PublicationCandidate, **changes: object) -> PublicationCandidate:
    values = {
        name: getattr(candidate, name)
        for name in type(candidate).model_fields
        if name != "candidate_sha256"
    }
    values.update(changes)
    digest = candidate_record_sha256(
        schema_version=values["schema_version"],
        candidate_contract_version=values["candidate_contract_version"],
        status=values["status"],
        candidate_id=values["candidate_id"],
        created_at=values["created_at"],
        created_by=values["created_by"],
        pack_id=values["pack_id"],
        pack_version=values["pack_version"],
        measure_id=values["measure_id"],
        measure_version=values["measure_version"],
        draft_pack_semantic_sha256=values["draft_pack_semantic_sha256"],
        artifact_set_sha256_value=values["artifact_set_sha256"],
        rules=values["rules"],
        test_suites=values["test_suites"],
    )
    return PublicationCandidate(**values, candidate_sha256=digest)


def _rehash_policy(policy: PublicationPolicyV0, **changes: object) -> PublicationPolicyV0:
    values = policy.model_dump(mode="python", exclude={"policy_sha256"})
    values.update(changes)
    return PublicationPolicyV0(
        **values,
        policy_sha256=publication_policy_record_sha256(**values),
    )


def _rehash_evaluation(
    evaluation: PublicationPolicyEvaluation,
    **changes: object,
) -> PublicationPolicyEvaluation:
    values = evaluation.model_dump(mode="python", exclude={"policy_evaluation_sha256"})
    values.update(changes)
    return PublicationPolicyEvaluation(
        **values,
        policy_evaluation_sha256=publication_policy_evaluation_record_sha256(**values),
    )


def _completed(evaluation: PublicationPolicyEvaluation) -> PublicationPolicyOutcome:
    return PublicationPolicyOutcome(
        status=PublicationPolicyOutcomeStatus.COMPLETED,
        evaluation=evaluation,
        blocking_findings=(),
    )


def _complete_run(report: TestRunReport) -> TestRunOutcome:
    return TestRunOutcome(
        status=TestRunOutcomeStatus.COMPLETED,
        test_report=report,
        blocking_findings=(),
    )


def _file_inventory(root: Path) -> dict[str, str]:
    """Hash every file in the controlled subprocess tree, including ignored files."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    }


def _cli_args(**changes: str) -> tuple[str, ...]:
    values = {**METADATA, **changes}
    return (
        "--expected-candidate-id",
        values["expected_candidate_id"],
        "--expected-candidate-sha256",
        values["expected_candidate_sha256"],
        "--expected-run-id",
        values["expected_run_id"],
        "--expected-test-report-sha256",
        values["expected_test_report_sha256"],
        "--expected-executed-at",
        values["expected_executed_at"],
        "--expected-executed-by",
        values["expected_executed_by"],
        "--evaluation-id",
        values["evaluation_id"],
        "--evaluated-at",
        values["evaluated_at"],
        "--evaluated-by",
        values["evaluated_by"],
    )


def _stdin(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> None:
    monkeypatch.setattr(
        readiness_cli.sys,
        "stdin",
        io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8"),
    )


def test_nominal_golden_and_independent_oracles(
    successful_envelope: IperammortamentoRunnerEnvelope,
) -> None:
    outcome = _build(successful_envelope)
    assert outcome.status.value == "READY_FOR_HUMAN_REVIEW"
    assert outcome.candidate_sha256 == CANDIDATE_SHA256
    assert outcome.artifact_set_sha256 == ARTIFACT_SET_SHA256
    assert outcome.test_report_sha256 == REPORT_SHA256
    assert outcome.execution_vector_sha256 == EXECUTION_SHA256
    assert outcome.policy_sha256 == POLICY_SHA256
    assert outcome.policy_evaluation_sha256 == EVALUATION_SHA256
    assert outcome.readiness_sha256 == READINESS_SHA256
    assert readiness_sha256(outcome) == READINESS_SHA256
    assert "approval" not in outcome.model_dump_json().lower()
    assert "release" not in outcome.model_dump_json().lower()


def test_determinism_metadata_sensitivity_and_single_policy_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = readiness.evaluate_publication_policy
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(readiness, "evaluate_publication_policy", counted)
    first = _build(successful_envelope)
    second = _build(successful_envelope)
    assert first.model_dump_json() == second.model_dump_json()
    assert calls == 2
    for change in (
        {"evaluation_id": EVALUATION_ID + ".ALT"},
        {"evaluated_at": "2026-08-17T11:32:01Z"},
        {"evaluated_by": "AFOS_RELEASE_MANAGER"},
    ):
        alternate = _build(successful_envelope, **change)
        assert alternate.readiness_sha256 != first.readiness_sha256
        assert alternate.policy_evaluation_sha256 != first.policy_evaluation_sha256
    assert calls == 5


def test_sensitive_digests_use_constant_time_comparisons(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = readiness.hmac.compare_digest
    real_guard = readiness._compare_digest_guarded
    compared: list[tuple[str, str]] = []
    guarded: list[tuple[str, str, str, str]] = []

    def tracked(left: str, right: str) -> bool:
        compared.append((left, right))
        return real(left, right)

    def tracked_guard(*, phase: str, guard: str, actual: str, expected: str) -> bool:
        guarded.append((phase, guard, actual, expected))
        return real_guard(phase=phase, guard=guard, actual=actual, expected=expected)

    monkeypatch.setattr(readiness.hmac, "compare_digest", tracked)
    monkeypatch.setattr(readiness, "_compare_digest_guarded", tracked_guard)
    outcome = _build(successful_envelope)
    assert outcome.readiness_sha256 == READINESS_SHA256
    governed = {
        CANDIDATE_SHA256,
        ARTIFACT_SET_SHA256,
        REPORT_SHA256,
        EXECUTION_SHA256,
        POLICY_SHA256,
        EVALUATION_SHA256,
        READINESS_SHA256,
    }
    actual = Counter(
        pair for pair in compared if pair[0] in governed or pair[1] in governed
    )
    expected = Counter(
        {
            # Candidate/report include their historical pre-policy evaluation and
            # evidence bindings plus the autonomous full-outcome bindings.
            (CANDIDATE_SHA256, CANDIDATE_SHA256): 16,
            # Artifact/execution each have a pre-policy golden gate and an
            # independent full-outcome golden gate.
            (ARTIFACT_SET_SHA256, ARTIFACT_SET_SHA256): 6,
            (REPORT_SHA256, REPORT_SHA256): 13,
            (EXECUTION_SHA256, EXECUTION_SHA256): 3,
            # Policy includes the full-outcome declared-policy golden binding;
            # model validators independently recompute policy digests.
            (POLICY_SHA256, POLICY_SHA256): 12,
            (EVALUATION_SHA256, EVALUATION_SHA256): 9,
            (READINESS_SHA256, READINESS_SHA256): 2,
        }
    )
    assert actual == expected

    guard_values = {
        ("pre_policy_anchor", "expected_candidate_sha"): CANDIDATE_SHA256,
        ("pre_policy_anchor", "expected_report_sha"): REPORT_SHA256,
        ("pre_policy_golden", "golden_candidate_sha"): CANDIDATE_SHA256,
        ("pre_policy_golden", "golden_artifact_set_sha"): ARTIFACT_SET_SHA256,
        ("pre_policy_golden", "golden_report_sha"): REPORT_SHA256,
        ("pre_policy_golden", "golden_execution_vector_sha"): EXECUTION_SHA256,
        ("post_policy_binding", "evaluation_candidate_binding"): CANDIDATE_SHA256,
        ("post_policy_binding", "evidence_candidate_binding"): CANDIDATE_SHA256,
        ("post_policy_binding", "evaluation_report_binding"): REPORT_SHA256,
        ("post_policy_binding", "evidence_report_binding"): REPORT_SHA256,
        ("full_validator", "full_candidate_golden"): CANDIDATE_SHA256,
        ("full_validator", "full_artifact_set_golden"): ARTIFACT_SET_SHA256,
        ("full_validator", "full_report_golden"): REPORT_SHA256,
        ("full_validator", "full_execution_vector_golden"): EXECUTION_SHA256,
        ("full_validator", "full_policy_expected"): POLICY_SHA256,
        ("full_validator", "full_evaluation_candidate_binding"): CANDIDATE_SHA256,
        ("full_validator", "full_evidence_candidate_binding"): CANDIDATE_SHA256,
        ("full_validator", "full_evaluation_report_binding"): REPORT_SHA256,
        ("full_validator", "full_evidence_report_binding"): REPORT_SHA256,
        ("full_validator", "full_evaluation_policy_binding"): POLICY_SHA256,
        ("full_validator", "full_evaluation_sha_binding"): EVALUATION_SHA256,
    }
    assert Counter((phase, guard) for phase, guard, _, _ in guarded) == Counter(
        {key: 1 for key in guard_values}
    )
    assert {
        (phase, guard): (actual_value, expected_value)
        for phase, guard, actual_value, expected_value in guarded
    } == {key: (value, value) for key, value in guard_values.items()}


def test_pr44_digest_guard_map_is_exact_and_reason_aware() -> None:
    expected = {
        ("pre_policy_anchor", "expected_candidate_sha"): (
            "candidate",
            "envelope.candidate.candidate_sha256",
            "values['expected_candidate_sha256']",
            "CANDIDATE_SHA256_MISMATCH",
        ),
        ("pre_policy_anchor", "expected_report_sha"): (
            "test-report",
            "envelope.test_report.test_report_sha256",
            "values['expected_test_report_sha256']",
            "TEST_REPORT_SHA256_MISMATCH",
        ),
        ("pre_policy_golden", "golden_candidate_sha"): (
            "candidate",
            "candidate.candidate_sha256",
            "EXPECTED_CANDIDATE_SHA256",
            "CANDIDATE_FINGERPRINT_MISMATCH",
        ),
        ("pre_policy_golden", "golden_artifact_set_sha"): (
            "artifact-set",
            "candidate.artifact_set_sha256",
            "EXPECTED_ARTIFACT_SET_SHA256",
            "ARTIFACT_SET_FINGERPRINT_MISMATCH",
        ),
        ("pre_policy_golden", "golden_report_sha"): (
            "test-report",
            "report.test_report_sha256",
            "EXPECTED_TEST_REPORT_SHA256",
            "TEST_REPORT_FINGERPRINT_MISMATCH",
        ),
        ("pre_policy_golden", "golden_execution_vector_sha"): (
            "execution-vector",
            "execution_vector_sha256(report)",
            "EXPECTED_EXECUTION_VECTOR_SHA256",
            "EXECUTION_VECTOR_FINGERPRINT_MISMATCH",
        ),
        ("post_policy_binding", "evaluation_candidate_binding"): (
            "candidate",
            "evaluation.candidate_sha256",
            "envelope.candidate.candidate_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("post_policy_binding", "evidence_candidate_binding"): (
            "candidate",
            "evidence.candidate_sha256",
            "envelope.candidate.candidate_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("post_policy_binding", "evaluation_report_binding"): (
            "test-report",
            "evaluation.test_report_sha256",
            "report.test_report_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("post_policy_binding", "evidence_report_binding"): (
            "test-report",
            "evidence.test_report_sha256",
            "report.test_report_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_candidate_golden"): (
            "candidate",
            "outcome.candidate_sha256",
            "EXPECTED_CANDIDATE_SHA256",
            "CANDIDATE_FINGERPRINT_MISMATCH",
        ),
        ("full_validator", "full_artifact_set_golden"): (
            "artifact-set",
            "outcome.artifact_set_sha256",
            "EXPECTED_ARTIFACT_SET_SHA256",
            "ARTIFACT_SET_FINGERPRINT_MISMATCH",
        ),
        ("full_validator", "full_report_golden"): (
            "test-report",
            "outcome.test_report_sha256",
            "EXPECTED_TEST_REPORT_SHA256",
            "TEST_REPORT_FINGERPRINT_MISMATCH",
        ),
        ("full_validator", "full_execution_vector_golden"): (
            "execution-vector",
            "outcome.execution_vector_sha256",
            "EXPECTED_EXECUTION_VECTOR_SHA256",
            "EXECUTION_VECTOR_FINGERPRINT_MISMATCH",
        ),
        ("full_validator", "full_policy_expected"): (
            "policy",
            "outcome.policy_sha256",
            "expected_policy.policy_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_evaluation_candidate_binding"): (
            "candidate",
            "evaluation.candidate_sha256",
            "outcome.candidate_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_evidence_candidate_binding"): (
            "candidate",
            "evidence.candidate_sha256",
            "outcome.candidate_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_evaluation_report_binding"): (
            "test-report",
            "evaluation.test_report_sha256",
            "outcome.test_report_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_evidence_report_binding"): (
            "test-report",
            "evidence.test_report_sha256",
            "outcome.test_report_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_evaluation_policy_binding"): (
            "policy",
            "evaluation.policy_sha256",
            "outcome.policy_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
        ("full_validator", "full_evaluation_sha_binding"): (
            "evaluation",
            "evaluation.policy_evaluation_sha256",
            "outcome.policy_evaluation_sha256",
            "PUBLICATION_POLICY_BINDING_MISMATCH",
        ),
    }
    tree = ast.parse(inspect.getsource(readiness))
    actual: dict[tuple[str, str], tuple[str, str, str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.UnaryOp):
            continue
        call = node.test.operand
        if not isinstance(call, ast.Call) or ast.unparse(call.func) != "_compare_digest_guarded":
            continue
        keywords = {item.arg: item.value for item in call.keywords if item.arg is not None}
        phase = ast.literal_eval(keywords["phase"])
        guard = ast.literal_eval(keywords["guard"])
        reason = ast.unparse(node.body[0]).rsplit(".", 1)[-1].rstrip(")")
        actual[(phase, guard)] = (
            ast.unparse(keywords["actual"]),
            ast.unparse(keywords["expected"]),
            reason,
        )
    assert len(actual) == len(expected)
    assert actual == {
        key: (actual_expression, expected_expression, reason)
        for key, (_, actual_expression, expected_expression, reason) in expected.items()
    }
    assert Counter(kind for kind, *_ in expected.values()) == Counter(
        {
            "candidate": 7,
            "artifact-set": 2,
            "test-report": 7,
            "execution-vector": 2,
            "policy": 2,
            "evaluation": 1,
        }
    )
    parameters = inspect.signature(readiness._compare_digest_guarded).parameters
    assert tuple(parameters) == ("phase", "guard", "actual", "expected")
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in parameters.values()
    )
    assert all(parameter.default is inspect.Parameter.empty for parameter in parameters.values())
    helper_tree = ast.parse(inspect.getsource(readiness._compare_digest_guarded))
    assert [
        ast.unparse(node.func)
        for node in ast.walk(helper_tree)
        if isinstance(node, ast.Call)
    ] == ["hmac.compare_digest"]


@pytest.mark.parametrize(
    ("change", "code"),
    (
        (
            {"expected_candidate_id": "FOREIGN.CANDIDATE"},
            IperammortamentoReadinessReasonCode.CANDIDATE_ID_MISMATCH,
        ),
        (
            {"expected_candidate_sha256": "0" * 64},
            IperammortamentoReadinessReasonCode.CANDIDATE_SHA256_MISMATCH,
        ),
        (
            {"expected_run_id": "FOREIGN.RUN"},
            IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH,
        ),
        (
            {"expected_test_report_sha256": "0" * 64},
            IperammortamentoReadinessReasonCode.TEST_REPORT_SHA256_MISMATCH,
        ),
        (
            {"evaluation_id": "bad id"},
            IperammortamentoReadinessReasonCode.EVALUATION_METADATA_INVALID,
        ),
        (
            {"evaluated_at": "now"},
            IperammortamentoReadinessReasonCode.EVALUATION_METADATA_INVALID,
        ),
        (
            {"evaluated_by": "bad actor"},
            IperammortamentoReadinessReasonCode.EVALUATION_METADATA_INVALID,
        ),
        (
            {"expected_executed_at": "2026-08-17T11:31:01Z"},
            IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH,
        ),
        (
            {"expected_executed_by": "AFOS_FOREIGN_RUNNER"},
            IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH,
        ),
    ),
)
def test_anchor_and_metadata_blocks_before_policy(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, str],
    code: IperammortamentoReadinessReasonCode,
) -> None:
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("policy must not run")

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope, **change)
    _assert_code(raised, code)
    assert calls == 0


def test_governed_report_fingerprint_change_is_pre_policy(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed_report = _rehash_report(
        successful_envelope.test_report,
        executed_at="2026-08-17T11:31:01Z",
    )
    changed = IperammortamentoRunnerEnvelope(
        candidate=successful_envelope.candidate,
        test_report=changed_report,
    )
    monkeypatch.setattr(
        readiness,
        "evaluate_publication_policy",
        lambda *args, **kwargs: pytest.fail("policy called"),
    )
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(
            changed,
            expected_test_report_sha256=changed_report.test_report_sha256,
            expected_executed_at="2026-08-17T11:31:01Z",
        )
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.TEST_REPORT_FINGERPRINT_MISMATCH,
    )


@pytest.mark.parametrize(
    "change",
    (
        {"executed_at": "2026-08-17T11:31:01Z"},
        {"executed_by": "AFOS_FOREIGN_RUNNER"},
    ),
)
def test_public_validator_and_pr44_reject_rehashed_run_metadata_before_policy(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, str],
) -> None:
    changed_report = _rehash_report(successful_envelope.test_report, **change)
    changed = IperammortamentoRunnerEnvelope(
        candidate=successful_envelope.candidate,
        test_report=changed_report,
    )
    with pytest.raises(IperammortamentoRunnerError) as direct:
        validate_iperammortamento_runner_envelope(
            changed,
            expected_run_id=RUN_ID,
            expected_executed_at="2026-08-17T11:31:00Z",
            expected_executed_by=ACTOR,
        )
    assert direct.value.code is IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH

    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(
            changed,
            expected_test_report_sha256=changed_report.test_report_sha256,
        )
    _assert_code(raised, IperammortamentoReadinessReasonCode.RUN_METADATA_MISMATCH)
    assert calls == 0


def test_public_validator_independently_rejects_rehashed_foreign_run_id(
    successful_envelope: IperammortamentoRunnerEnvelope,
) -> None:
    changed_report = _rehash_report(
        successful_envelope.test_report,
        run_id="IT.NAT.IPERAMM2026.RUN.FOREIGN",
    )
    changed = IperammortamentoRunnerEnvelope(
        candidate=successful_envelope.candidate,
        test_report=changed_report,
    )
    assert IperammortamentoRunnerEnvelope.model_validate_json(
        changed.model_dump_json(warnings="error")
    ) == changed

    with pytest.raises(IperammortamentoRunnerError) as raised:
        validate_iperammortamento_runner_envelope(
            changed,
            expected_run_id=RUN_ID,
            expected_executed_at="2026-08-17T11:31:00Z",
            expected_executed_by=ACTOR,
        )
    assert (
        raised.value.code
        is IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH
    )


def test_pr43_rejects_rehashed_foreign_run_id_after_exactly_one_runner_call(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changed_report = _rehash_report(
        successful_envelope.test_report,
        run_id="IT.NAT.IPERAMM2026.RUN.FOREIGN",
    )
    assert TestRunReport.model_validate_json(
        changed_report.model_dump_json(warnings="error")
    ) == changed_report
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _complete_run(changed_report)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(
            candidate_outcome,
            expected_candidate_id=CANDIDATE_ID,
            expected_candidate_sha256=CANDIDATE_SHA256,
            run_id=RUN_ID,
            executed_at="2026-08-17T11:31:00Z",
            executed_by=ACTOR,
        )
    assert (
        raised.value.code
        is IperammortamentoRunnerReasonCode.RUN_METADATA_BINDING_MISMATCH
    )
    assert calls == 1


def test_pr43_rejects_rehashed_report_candidate_sha_after_one_runner_call(
    candidate_outcome: CandidatePreparationOutcome,
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    foreign_candidate_sha256 = "0" * 64
    changed_report = _rehash_report(
        successful_envelope.test_report,
        candidate_sha256=foreign_candidate_sha256,
    )
    assert changed_report.candidate_sha256 == foreign_candidate_sha256
    assert changed_report.test_report_sha256 != REPORT_SHA256
    assert TestRunReport.model_validate_json(
        changed_report.model_dump_json(warnings="error")
    ) == changed_report
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return _complete_run(changed_report)

    monkeypatch.setattr(runner_boundary, "run_candidate_tests", substituted)
    with pytest.raises(IperammortamentoRunnerError) as raised:
        run_iperammortamento_candidate_snapshot(
            candidate_outcome,
            expected_candidate_id=CANDIDATE_ID,
            expected_candidate_sha256=CANDIDATE_SHA256,
            run_id=RUN_ID,
            executed_at="2026-08-17T11:31:00Z",
            executed_by=ACTOR,
        )
    assert (
        raised.value.code
        is IperammortamentoRunnerReasonCode.CANDIDATE_REPORT_BINDING_MISMATCH
    )
    assert calls == 1


@pytest.mark.parametrize(
    ("mutation", "code"),
    (
        (
            "candidate",
            IperammortamentoReadinessReasonCode.CANDIDATE_FINGERPRINT_MISMATCH,
        ),
        (
            "artifact",
            IperammortamentoReadinessReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH,
        ),
        (
            "execution",
            IperammortamentoReadinessReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH,
        ),
    ),
)
def test_coherent_fingerprint_substitutions_have_specific_pre_policy_reasons(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
    code: IperammortamentoReadinessReasonCode,
) -> None:
    candidate = successful_envelope.candidate
    report = successful_envelope.test_report
    expected_changes: dict[str, str] = {}
    if mutation == "candidate":
        candidate = _rehash_candidate(
            candidate,
            created_at="2026-08-17T11:30:01Z",
        )
        expected_changes["expected_candidate_sha256"] = candidate.candidate_sha256
    elif mutation == "artifact":
        artifacts = tuple(
            item.model_copy(update={"source_sha256": "0" * 64})
            if item.source_file == "manifest.yaml"
            else item
            for item in candidate.artifacts
        )
        artifact_digest = artifact_set_sha256(artifacts)
        candidate = _rehash_candidate(
            candidate,
            artifacts=artifacts,
            artifact_set_sha256=artifact_digest,
        )
        expected_changes["expected_candidate_sha256"] = candidate.candidate_sha256
    else:
        original_case = report.aggregate_case_results[0]
        original_nested = original_case.rule_results[0]
        changed_nested = original_nested.model_copy(
            update={"message": original_nested.message + " Changed."}
        )
        changed_case = type(original_case)(
            **{
                **original_case.model_dump(mode="python"),
                "rule_results": (changed_nested, *original_case.rule_results[1:]),
            }
        )
        report = _rehash_report(
            report,
            aggregate_case_results=(changed_case, *report.aggregate_case_results[1:]),
        )
        expected_changes["expected_test_report_sha256"] = report.test_report_sha256
    if mutation in {"candidate", "artifact"}:
        report = _rehash_report(
            report,
            candidate_sha256=candidate.candidate_sha256,
        )
        expected_changes["expected_test_report_sha256"] = report.test_report_sha256
    changed_envelope = IperammortamentoRunnerEnvelope(
        candidate=candidate,
        test_report=report,
    )
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("policy called")

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(changed_envelope, **expected_changes)
    _assert_code(raised, code)
    assert calls == 0


@pytest.mark.parametrize("mutation", ("candidate", "artifact", "report", "execution"))
def test_incoherent_fingerprint_tampering_is_explicitly_a_round_trip_failure(
    successful_envelope: IperammortamentoRunnerEnvelope,
    mutation: str,
) -> None:
    candidate = successful_envelope.candidate
    report = successful_envelope.test_report
    if mutation == "candidate":
        candidate = candidate.model_copy(update={"candidate_sha256": "0" * 64})
    elif mutation == "artifact":
        candidate = candidate.model_copy(update={"artifact_set_sha256": "0" * 64})
    elif mutation == "report":
        report = report.model_copy(update={"test_report_sha256": "0" * 64})
    else:
        first = report.rule_case_results[0]
        changed_actual = first.actual_result.model_copy(
            update={"message": first.actual_result.message + " Changed."}
        )
        changed = first.model_copy(update={"actual_result": changed_actual})
        report = report.model_copy(
            update={"rule_case_results": (changed, *report.rule_case_results[1:])}
        )
    with pytest.raises(ValidationError):
        IperammortamentoRunnerEnvelope(
            candidate=candidate,
            test_report=report,
        )


@pytest.mark.parametrize(
    ("mutation", "code"),
    (
        ("status", IperammortamentoReadinessReasonCode.UPSTREAM_NOT_READY),
        ("catalog", IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT),
        ("rule_version", IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT),
        ("counts", IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT),
        ("coverage", IperammortamentoReadinessReasonCode.INPUT_ENVELOPE_INCOHERENT),
    ),
)
def test_rehashed_pre_policy_invariant_mutations_hit_guard_or_strict_round_trip(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
    code: IperammortamentoReadinessReasonCode,
) -> None:
    report = successful_envelope.test_report
    if mutation == "status":
        first = report.rule_case_results[0]
        changed_actual = type(first.actual_result)(
            **{
                **first.actual_result.model_dump(mode="python"),
                "message": first.actual_result.message + " Changed.",
            }
        )
        changed_case = type(first)(
            **{
                **first.model_dump(mode="python"),
                "actual_result": changed_actual,
                "status": TestCaseStatus.FAILED,
                "mismatch_fields": (RuleResultMismatchField.MESSAGE,),
            }
        )
        rule_results = (changed_case, *report.rule_case_results[1:])
        report = _rehash_report(
            report,
            status=TestRunReportStatus.FAILED,
            passed_case_count=127,
            failed_case_count=1,
            rule_case_results=rule_results,
            coverage=build_coverage(
                report.candidate_rules,
                rule_results,
                report.aggregate_case_results,
            ),
        )
    elif mutation == "catalog":
        target = report.candidate_suites[0]
        changed_hash = hashlib.sha256(b"changed-suite").hexdigest()
        changed_suite = target.model_copy(
            update={"suite_semantic_sha256": changed_hash}
        )
        rule_results = tuple(
            item.model_copy(update={"suite_semantic_sha256": changed_hash})
            if item.suite_id == target.suite_id
            else item
            for item in report.rule_case_results
        )
        aggregate_results = tuple(
            item.model_copy(update={"suite_semantic_sha256": changed_hash})
            if item.suite_id == target.suite_id
            else item
            for item in report.aggregate_case_results
        )
        report = _rehash_report(
            report,
            candidate_suites=(changed_suite, *report.candidate_suites[1:]),
            rule_case_results=rule_results,
            aggregate_case_results=aggregate_results,
        )
    elif mutation == "rule_version":
        target = report.candidate_rules[0]
        new_version = "9.9.9"
        identities = (
            type(target)(rule_id=target.rule_id, rule_version=new_version),
            *report.candidate_rules[1:],
        )
        rule_results = []
        for item in report.rule_case_results:
            if item.rule_id != target.rule_id:
                rule_results.append(item)
                continue
            actual = type(item.actual_result)(
                **{**item.actual_result.model_dump(mode="python"), "rule_version": new_version}
            )
            expected = type(item.expected_result)(
                **{**item.expected_result.model_dump(mode="python"), "rule_version": new_version}
            )
            rule_results.append(
                type(item)(
                    **{
                        **item.model_dump(mode="python"),
                        "rule_version": new_version,
                        "actual_result": actual,
                        "expected_result": expected,
                    }
                )
            )
        aggregate_results = []
        for item in report.aggregate_case_results:
            nested = tuple(
                type(result)(
                    **{
                        **result.model_dump(mode="python"),
                        "rule_version": new_version,
                    }
                )
                if result.rule_id == target.rule_id
                else result
                for result in item.rule_results
            )
            aggregate_results.append(
                type(item)(**{**item.model_dump(mode="python"), "rule_results": nested})
            )
        report = _rehash_report(
            report,
            candidate_rules=identities,
            rule_case_results=tuple(rule_results),
            aggregate_case_results=tuple(aggregate_results),
            coverage=build_coverage(
                identities,
                tuple(rule_results),
                tuple(aggregate_results),
            ),
        )
    else:
        target_kind = "AGGREGATE" if mutation == "counts" else "RULE"
        removed = next(
            item for item in report.candidate_suites if item.kind.value == target_kind
        )
        suites = tuple(item for item in report.candidate_suites if item is not removed)
        rule_results = tuple(
            item for item in report.rule_case_results if item.suite_id != removed.suite_id
        )
        aggregate_results = tuple(
            item
            for item in report.aggregate_case_results
            if item.suite_id != removed.suite_id
        )
        total = len(rule_results) + len(aggregate_results)
        report = _rehash_report(
            report,
            candidate_suites=suites,
            total_case_count=total,
            passed_case_count=total,
            rule_case_results=rule_results,
            aggregate_case_results=aggregate_results,
            coverage=build_coverage(
                report.candidate_rules,
                rule_results,
                aggregate_results,
            ),
        )

    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise AssertionError("policy called")

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    assert TestRunReport.model_validate_json(
        report.model_dump_json(warnings="error")
    ) == report
    if mutation != "status":
        # Catalog, rule-version, count and coverage changes are valid reports but
        # cannot form a valid envelope without a matching candidate mutation.
        # The strict envelope model therefore rejects them before any boundary guard.
        with pytest.raises(ValidationError):
            IperammortamentoRunnerEnvelope(
                candidate=successful_envelope.candidate,
                test_report=report,
            )
        assert calls == 0
        return

    changed = IperammortamentoRunnerEnvelope(
        candidate=successful_envelope.candidate,
        test_report=report,
    )
    assert IperammortamentoRunnerEnvelope.model_validate_json(
        changed.model_dump_json(warnings="error")
    ) == changed
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(changed, expected_test_report_sha256=report.test_report_sha256)
    _assert_code(raised, code)
    assert calls == 0


def test_policy_exception_has_one_call_and_no_retry(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def failing(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise RuntimeError("sensitive")

    monkeypatch.setattr(readiness, "evaluate_publication_policy", failing)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_EXECUTION_FAILED,
    )
    assert calls == 1


def test_blocked_and_valid_rehashed_foreign_policy_outcomes_are_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    blocked_code = PublicationPolicyBlockingReasonCode.INPUT_POLICY_INCOHERENT
    blocked = PublicationPolicyOutcome(
        status=PublicationPolicyOutcomeStatus.BLOCKED,
        evaluation=None,
        blocking_findings=(
            PublicationPolicyBlockingFinding(
                reason_code=blocked_code,
                message=BLOCKING_MESSAGES[blocked_code],
            ),
        ),
    )
    real = readiness.evaluate_publication_policy
    foreign = real(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID + ".FOREIGN",
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    for supplied, code in (
        (blocked, IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BLOCKED),
        (foreign, IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH),
    ):
        calls = 0

        def substituted(*args, supplied_outcome=supplied, **kwargs):
            nonlocal calls
            calls += 1
            return supplied_outcome

        monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
        with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
            _build(successful_envelope)
        _assert_code(raised, code)
        assert calls == 1


@pytest.mark.parametrize(
    "mutation",
    ("redistribute", "aggregate", "missing", "added", "rule_id", "rule_version"),
)
def test_rehashed_policy_evidence_tampering_is_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    real = readiness.evaluate_publication_policy(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID,
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    assert real.evaluation is not None
    evidence = real.evaluation.evidence
    values = evidence.model_dump(mode="python")
    per_rule = list(evidence.per_rule)
    if mutation == "redistribute":
        per_rule[0] = type(per_rule[0])(
            **{**per_rule[0].model_dump(mode="python"), "direct_case_count": 5}
        )
        per_rule[1] = type(per_rule[1])(
            **{**per_rule[1].model_dump(mode="python"), "direct_case_count": 7}
        )
    elif mutation == "aggregate":
        values["aggregate_case_count"] = 27
    elif mutation == "missing":
        per_rule = per_rule[1:]
    elif mutation == "added":
        per_rule.append(
            type(per_rule[0])(
                **{**per_rule[0].model_dump(mode="python"), "rule_id": "ZZZ.FOREIGN"}
            )
        )
    elif mutation == "rule_id":
        per_rule[0] = type(per_rule[0])(
            **{**per_rule[0].model_dump(mode="python"), "rule_id": "AAA.FOREIGN"}
        )
    else:
        per_rule[0] = type(per_rule[0])(
            **{**per_rule[0].model_dump(mode="python"), "rule_version": "9.9.9"}
        )
    values["per_rule"] = tuple(sorted(per_rule, key=lambda item: (item.rule_id, item.rule_version)))
    changed_evidence = type(evidence)(**values)
    changed_evaluation = _rehash_evaluation(real.evaluation, evidence=changed_evidence)
    hostile = _completed(changed_evaluation)
    assert PublicationPolicyOutcome.model_validate_json(hostile.model_dump_json()) == hostile
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile

    monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.POLICY_EVIDENCE_BINDING_MISMATCH,
    )
    assert calls == 1


@pytest.mark.parametrize("field", ("candidate_sha256", "test_report_sha256"))
def test_rehashed_policy_identity_digest_tampering_is_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
) -> None:
    real = readiness.evaluate_publication_policy(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID,
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    assert real.evaluation is not None
    evidence_values = real.evaluation.evidence.model_dump(mode="python")
    evidence_values[field] = "0" * 64
    changed_evidence = type(real.evaluation.evidence)(**evidence_values)
    changed = _rehash_evaluation(
        real.evaluation,
        evidence=changed_evidence,
        **{field: "0" * 64},
    )
    hostile = _completed(changed)
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile

    monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH,
    )
    assert calls == 1


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("policy_id", "IT.NAT.IPERAMM2026.PUBLICATION.FOREIGN"),
        ("policy_version", "0.1.1"),
        ("minimum_direct_cases_per_rule", 4),
    ),
)
def test_rehashed_foreign_policy_is_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    value: object,
) -> None:
    real = readiness.evaluate_publication_policy(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID,
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    assert real.evaluation is not None
    policy = _rehash_policy(real.evaluation.policy, **{field: value})
    changed = _rehash_evaluation(
        real.evaluation,
        policy=policy,
        policy_sha256=policy.policy_sha256,
    )
    hostile = _completed(changed)
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile

    monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH,
    )
    assert calls == 1


@pytest.mark.parametrize(
    ("field", "policy_field", "value"),
    (
        ("pack_id", "target_pack_id", "IT.NAT.FOREIGN"),
        ("pack_version", "target_pack_version", "9.9.9"),
        ("measure_id", "target_measure_id", "IT.NAT.FOREIGN"),
        ("measure_version", "target_measure_version", "FOREIGN_BASELINE"),
    ),
)
def test_rehashed_policy_scope_tampering_is_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    field: str,
    policy_field: str,
    value: str,
) -> None:
    real = readiness.evaluate_publication_policy(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID,
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    assert real.evaluation is not None
    evidence_values = real.evaluation.evidence.model_dump(mode="python")
    evidence_values[field] = value
    evidence = type(real.evaluation.evidence)(**evidence_values)
    policy = _rehash_policy(real.evaluation.policy, **{policy_field: value})
    changed = _rehash_evaluation(
        real.evaluation,
        evidence=evidence,
        policy=policy,
        policy_sha256=policy.policy_sha256,
        **{field: value},
    )
    hostile = _completed(changed)
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile

    monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_BINDING_MISMATCH,
    )
    assert calls == 1


@pytest.mark.parametrize("mutation", ("status", "reason_code"))
def test_valid_not_satisfied_policy_evidence_is_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    real = readiness.evaluate_publication_policy(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID,
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    assert real.evaluation is not None
    evidence_values = real.evaluation.evidence.model_dump(mode="python")
    if mutation == "status":
        evidence_values["test_report_status"] = TestRunReportStatus.FAILED
    else:
        first = real.evaluation.evidence.per_rule[0]
        changed_first = type(first)(
            **{
                **first.model_dump(mode="python"),
                "direct_reason_codes": first.direct_reason_codes[:-1],
            }
        )
        evidence_values["per_rule"] = (
            changed_first,
            *real.evaluation.evidence.per_rule[1:],
        )
    evidence = type(real.evaluation.evidence)(**evidence_values)
    violations = evaluate_policy_violations(real.evaluation.policy, evidence)
    changed = _rehash_evaluation(
        real.evaluation,
        evidence=evidence,
        violations=violations,
        decision=PublicationPolicyDecision.NOT_SATISFIED,
    )
    hostile = _completed(changed)
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile

    monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_NOT_SATISFIED,
    )
    assert calls == 1


def test_invalid_final_readiness_fingerprint_is_rejected_after_one_policy_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_policy = readiness.evaluate_publication_policy
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_policy(*args, **kwargs)

    monkeypatch.setattr(readiness, "evaluate_publication_policy", counted)
    real_readiness_hash = readiness.readiness_record_sha256
    hash_calls = 0

    def inconsistent_hash(**values):
        nonlocal hash_calls
        hash_calls += 1
        return "0" * 64 if hash_calls == 1 else real_readiness_hash(**values)

    monkeypatch.setattr(readiness, "readiness_record_sha256", inconsistent_hash)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.READINESS_OUTCOME_INCOHERENT,
    )
    assert calls == 1


@pytest.mark.parametrize("mutation", ("duplicate_evidence", "policy_hash", "evaluation_hash"))
def test_model_invalid_post_policy_tampering_is_rejected_after_one_call(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    real = readiness.evaluate_publication_policy(
        successful_envelope.candidate,
        successful_envelope.test_report,
        readiness.build_iperammortamento_publication_policy(),
        evaluation_id=EVALUATION_ID,
        evaluated_at=EVALUATED_AT,
        evaluated_by=ACTOR,
    )
    assert real.evaluation is not None
    evaluation = real.evaluation
    if mutation == "duplicate_evidence":
        evidence = evaluation.evidence.model_copy(
            update={"per_rule": (*evaluation.evidence.per_rule, evaluation.evidence.per_rule[0])}
        )
        evaluation = evaluation.model_copy(update={"evidence": evidence})
    elif mutation == "policy_hash":
        policy = evaluation.policy.model_copy(update={"policy_sha256": "0" * 64})
        evaluation = evaluation.model_copy(update={"policy": policy})
    else:
        evaluation = evaluation.model_copy(update={"policy_evaluation_sha256": "0" * 64})
    hostile = real.model_copy(update={"evaluation": evaluation})
    with pytest.raises(ValidationError):
        PublicationPolicyOutcome.model_validate_json(hostile.model_dump_json())
    calls = 0

    def substituted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile

    monkeypatch.setattr(readiness, "evaluate_publication_policy", substituted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        _build(successful_envelope)
    _assert_code(
        raised,
        IperammortamentoReadinessReasonCode.PUBLICATION_POLICY_OUTCOME_INCOHERENT,
    )
    assert calls == 1


@pytest.mark.parametrize(
    "payload",
    (
        b"",
        b"\xef\xbb\xbf{}",
        b'{"candidate":{},"candidate":{},"test_report":{}}',
        b'{"candidate":{},"test_report":{"nested":{"x":1,"x":2}}}',
        b'{"candidate":{},"test_report":{},"x":1}',
        b"[]",
        b'{"candidate":{},"test_report":{},"x":NaN}',
        b'{"candidate":{},"test_report":{},"x":Infinity}',
        b'{"candidate":{},"test_report":{},"x":-Infinity}',
        b'{"candidate":{},"test_report":{},"x":1.5}',
        b'{"candidate":{},"test_report":{},"x":1e3}',
        b"null",
        b"true",
        b'"value"',
        b"123",
        b'{"candidate":{},"test_report":{}} trailing',
        b"\xff",
    ),
)
def test_hostile_parser_is_static(
    monkeypatch: pytest.MonkeyPatch, capsysbinary, payload: bytes
) -> None:
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    _stdin(monkeypatch, payload)
    assert readiness_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (readiness_cli.STATIC_ERROR + "\n").encode()
    assert calls == 0


def test_cli_accepts_exact_limit_and_rejects_one_more_byte_before_policy(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    payload = successful_envelope.model_dump_json(warnings="error").encode()
    exact = payload + b" " * (readiness_cli.MAX_STDIN_BYTES - len(payload))
    assert len(exact) == readiness_cli.MAX_STDIN_BYTES
    _stdin(monkeypatch, exact)
    assert readiness_cli.main(_cli_args()) == 0
    assert json.loads(capsysbinary.readouterr().out)["readiness_sha256"] == READINESS_SHA256

    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    _stdin(monkeypatch, exact + b" ")
    assert readiness_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (readiness_cli.STATIC_ERROR + "\n").encode()
    assert calls == 0


@pytest.mark.parametrize(
    "payload",
    (
        b'{"candidate":' + b"9" * 5_000 + b',"test_report":{}}',
        b'{"candidate":' + b"[" * 2_000 + b"0" + b"]" * 2_000 + b',"test_report":{}}',
        b'{"candidate":[' + b"0," * 100_000 + b"0],\"test_report\":{}}",
    ),
    ids=("pathological_integer", "deep", "expansive"),
)
def test_cli_rejects_pathological_json_before_policy(
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
    payload: bytes,
) -> None:
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    _stdin(monkeypatch, payload)
    assert readiness_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (readiness_cli.STATIC_ERROR + "\n").encode()
    assert calls == 0


def test_cli_rejects_nested_extra_field_before_policy(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    raw = json.loads(successful_envelope.model_dump_json())
    raw["candidate"]["unexpected"] = True
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(readiness, "evaluate_publication_policy", forbidden)
    _stdin(monkeypatch, json.dumps(raw).encode())
    assert readiness_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (readiness_cli.STATIC_ERROR + "\n").encode()
    assert calls == 0


def test_cli_nominal_is_canonical_and_does_not_write_files(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
    tmp_path: Path,
) -> None:
    payload = successful_envelope.model_dump_json(warnings="error").encode()
    monkeypatch.chdir(tmp_path)
    _stdin(monkeypatch, payload)
    assert readiness_cli.main(_cli_args()) == 0
    captured = capsysbinary.readouterr()
    decoded = json.loads(captured.out)
    assert captured.out.endswith(b"\n")
    assert decoded["readiness_sha256"] == READINESS_SHA256
    assert captured.err == b""
    assert list(tmp_path.iterdir()) == []


class _WriteBuffer:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.calls = 0

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.mode == "exception":
            raise OSError("closed")
        return len(payload) - 1

    def flush(self) -> None:
        pass


class _BinaryStdout:
    def __init__(self, buffer: _WriteBuffer) -> None:
        self.buffer = buffer


class _BrokenStderr:
    def write(self, payload: str) -> int:
        del payload
        raise OSError("closed")


@pytest.mark.parametrize("mode", ("exception", "short"))
def test_stdout_failure_has_one_attempt_and_exact_static_stderr(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
    mode: str,
) -> None:
    _stdin(monkeypatch, successful_envelope.model_dump_json().encode())
    buffer = _WriteBuffer(mode)
    monkeypatch.setattr(readiness_cli.sys, "stdout", _BinaryStdout(buffer))
    assert readiness_cli.main(_cli_args()) == 1
    assert buffer.calls == 1
    captured = capsys.readouterr()
    assert captured.err == readiness_cli.STATIC_ERROR + "\n"
    assert CANDIDATE_ID not in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("mode", ("exception", "short"))
def test_stdout_failure_keeps_exit_when_stderr_is_unavailable(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    _stdin(monkeypatch, successful_envelope.model_dump_json().encode())
    buffer = _WriteBuffer(mode)
    monkeypatch.setattr(readiness_cli.sys, "stdout", _BinaryStdout(buffer))
    monkeypatch.setattr(readiness_cli.sys, "stderr", _BrokenStderr())
    assert readiness_cli.main(_cli_args()) == 1
    assert buffer.calls == 1


@pytest.mark.parametrize("failure", (KeyboardInterrupt(), SystemExit(7)))
def test_process_control_exceptions_propagate(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
    failure: BaseException,
) -> None:
    _stdin(monkeypatch, successful_envelope.model_dump_json().encode())

    def interrupted(*args, **kwargs):
        raise failure

    monkeypatch.setattr(
        readiness_cli,
        "build_iperammortamento_publication_readiness",
        interrupted,
    )
    with pytest.raises(type(failure)):
        readiness_cli.main(_cli_args())


def test_boundary_never_reads_root_or_calls_downstream(
    successful_envelope: IperammortamentoRunnerEnvelope,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_open = builtins.open

    def forbidden_open(*args, **kwargs):
        del args, kwargs
        raise AssertionError("filesystem access")

    monkeypatch.setattr(builtins, "open", forbidden_open)
    try:
        assert _build(successful_envelope).readiness_sha256 == READINESS_SHA256
    finally:
        monkeypatch.setattr(builtins, "open", real_open)
    names = set(vars(readiness))
    assert not names.intersection(
        {
            "prepare_candidate",
            "run_candidate_tests",
            "approve_candidate",
            "publish_candidate",
            "create_release",
            "update_registry",
            "evaluate_runtime",
            "build_dossier",
        }
    )


def test_real_subprocess_pipe_pr42_pr43_pr44(tmp_path: Path) -> None:
    controlled_root = tmp_path / "controlled"
    controlled_api = controlled_root / "apps" / "api"
    controlled_pack = (
        controlled_root
        / "rule-packs"
        / "it"
        / "national"
        / "iperammortamento-2026-2028"
    )
    pr44_cwd = controlled_root / "run" / "pr44"
    shutil.copytree(
        REPOSITORY_ROOT / "apps" / "api" / "app",
        controlled_api / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        PACK_ROOT,
        controlled_pack,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    pr44_cwd.mkdir(parents=True)
    before = _file_inventory(controlled_root)
    env = {
        **os.environ,
        "PYTHONPATH": str(controlled_api),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    candidate_args = (
        sys.executable,
        "-m",
        "app.api.rule_packs.iperammortamento_candidate_snapshot_cli",
        "--pack-root",
        str(controlled_pack),
        "--candidate-id",
        CANDIDATE_ID,
        "--created-at",
        "2026-08-17T11:30:00Z",
        "--created-by",
        ACTOR,
    )
    runner_args = (
        sys.executable,
        "-m",
        "app.api.rule_packs.iperammortamento_runner_cli",
        "--expected-candidate-id",
        CANDIDATE_ID,
        "--expected-candidate-sha256",
        CANDIDATE_SHA256,
        "--run-id",
        RUN_ID,
        "--executed-at",
        "2026-08-17T11:31:00Z",
        "--executed-by",
        ACTOR,
    )
    readiness_args = (
        sys.executable,
        "-m",
        "app.api.rule_packs.iperammortamento_publication_readiness_cli",
        *_cli_args(),
    )
    pr42 = subprocess.run(
        candidate_args,
        cwd=controlled_api,
        env=env,
        capture_output=True,
        check=False,
    )
    pr43 = subprocess.run(
        runner_args,
        cwd=controlled_api,
        env=env,
        input=pr42.stdout,
        capture_output=True,
        check=False,
    )
    pr44 = subprocess.run(
        readiness_args,
        cwd=pr44_cwd,
        env=env,
        input=pr43.stdout,
        capture_output=True,
        check=False,
    )
    after = _file_inventory(controlled_root)

    for process in (pr42, pr43, pr44):
        assert process.returncode == 0
        assert process.stderr == b""
        process.stdout.decode("utf-8", errors="strict")
    candidate = json.loads(pr42.stdout)
    envelope = json.loads(pr43.stdout)
    outcome = json.loads(pr44.stdout)
    assert envelope["candidate"] == candidate["candidate"]
    assert outcome["status"] == "READY_FOR_HUMAN_REVIEW"
    assert outcome["candidate_sha256"] == CANDIDATE_SHA256
    assert outcome["artifact_set_sha256"] == ARTIFACT_SET_SHA256
    assert outcome["test_report_sha256"] == REPORT_SHA256
    assert outcome["execution_vector_sha256"] == EXECUTION_SHA256
    assert outcome["policy_sha256"] == POLICY_SHA256
    assert outcome["policy_evaluation_sha256"] == EVALUATION_SHA256
    assert outcome["readiness_sha256"] == READINESS_SHA256
    assert outcome["evaluation_id"] == EVALUATION_ID
    assert outcome["evaluated_at"] == EVALUATED_AT
    assert outcome["evaluated_by"] == ACTOR
    report = envelope["test_report"]
    evidence = outcome["publication_policy_outcome"]["evaluation"]["evidence"]
    assert len(report["candidate_rules"]) == len(evidence["per_rule"]) == 17
    assert len(report["candidate_suites"]) == 18
    assert len(report["rule_case_results"]) == sum(
        item["direct_case_count"] for item in evidence["per_rule"]
    ) == 102
    assert len(report["aggregate_case_results"]) == evidence["aggregate_case_count"] == 26
    assert report["total_case_count"] == report["passed_case_count"] == 128
    assert report["failed_case_count"] == 0
    assert evidence["direct_coverage_basis_points"] == 10_000
    assert evidence["execution_coverage_basis_points"] == 10_000
    serialized = json.dumps(outcome, ensure_ascii=False)
    assert str(REPOSITORY_ROOT) not in serialized
    assert str(REPOSITORY_ROOT).replace("\\", "/") not in serialized
    assert before == after
    assert list(pr44_cwd.iterdir()) == []
