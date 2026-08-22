from __future__ import annotations

import ast
import builtins
import hashlib
import inspect
import io
import json
import os
import shutil
import socket
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

import app.api.rule_packs.approval_governance as approval_boundary
import app.api.rule_packs.candidate as candidate_boundary
import app.api.rule_packs.iperammortamento_final_review_packet as packet_boundary
import app.api.rule_packs.iperammortamento_final_review_packet_cli as packet_cli
import app.api.rule_packs.iperammortamento_publication_readiness as readiness_boundary
import app.api.rule_packs.pre_eligibility_dossier as dossier_boundary
import app.api.rule_packs.release as release_boundary
import app.api.rule_packs.release_registry as registry_boundary
import app.api.rule_packs.runner as generic_runner_boundary
import app.workflows.pre_eligibility as runtime_boundary
from app.models.approval_governance import (
    ActorKind,
    AssuranceLevel,
    GovernanceProfile,
)
from app.models.candidate import CandidatePreparationOutcome
from app.models.publication_policy import (
    PublicationPolicyEvaluation,
    PublicationPolicyEvidenceSnapshot,
    PublicationPolicyRuleEvidence,
    PublicationPolicyV0,
)
from app.models.rules import AggregateReasonCode, ReasonCode, RuleState
from app.models.runner import TestRunReportStatus
from app.api.rule_packs.candidate import load_declared_candidate_documents
from app.api.rule_packs.iperammortamento_candidate_snapshot import (
    build_iperammortamento_candidate_snapshot,
)
from app.api.rule_packs.iperammortamento_final_review_packet import (
    EXPECTED_ACCOUNTABLE_PUBLISHER_ID,
    EXPECTED_ARTIFACT_SET_SHA256,
    EXPECTED_AUTOMATED_REVIEWER_ID,
    EXPECTED_CANDIDATE_SHA256,
    EXPECTED_EVALUATION_SHA256,
    EXPECTED_EXECUTION_VECTOR_SHA256,
    EXPECTED_POLICY_SHA256,
    EXPECTED_READINESS_SHA256,
    EXPECTED_TEST_REPORT_SHA256,
    IperammortamentoFinalReviewPacketError,
    IperammortamentoFinalReviewPacketV0,
    IperammortamentoFinalReviewReasonCode,
    build_iperammortamento_final_review_packet,
    packet_record_sha256,
    packet_sha256,
)
from app.api.rule_packs.iperammortamento_publication_readiness import (
    IperammortamentoPublicationReadinessError,
    IperammortamentoPublicationReadinessOutcome,
    IperammortamentoReadinessReasonCode,
    build_iperammortamento_publication_readiness,
    readiness_record_sha256,
    validate_iperammortamento_publication_readiness_outcome,
)
from app.api.rule_packs.iperammortamento_runner import (
    IperammortamentoRunnerEnvelope,
    run_iperammortamento_candidate_snapshot,
)
from app.api.rule_packs.publication_policy_hashes import (
    publication_policy_evaluation_record_sha256,
    publication_policy_record_sha256,
)
from app.api.rule_packs.validator import validate_draft_rule_pack

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
PACK_ROOT = REPOSITORY_ROOT / "rule-packs/it/national/iperammortamento-2026-2028"
CANDIDATE_ID = "IT.NAT.IPERAMM2026.CANDIDATE.001"
RUN_ID = "IT.NAT.IPERAMM2026.RUN.001"
ACTOR = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
EVALUATION_ID = "IT.NAT.IPERAMM2026.READINESS.001"
PACKET_ID = "IT.NAT.IPERAMM2026.FINAL-REVIEW-PACKET.001"
PACKET_SHA256 = "551cf91c952f33524e80bd7e46e39b17b90c3cab17f236bcd51e991c5134d9b4"
PACKET_CANONICAL_BYTES = 10_720

READINESS_METADATA = {
    "expected_candidate_id": CANDIDATE_ID,
    "expected_candidate_sha256": EXPECTED_CANDIDATE_SHA256,
    "expected_run_id": RUN_ID,
    "expected_test_report_sha256": EXPECTED_TEST_REPORT_SHA256,
    "expected_executed_at": "2026-08-17T11:31:00Z",
    "expected_executed_by": ACTOR,
    "evaluation_id": EVALUATION_ID,
    "evaluated_at": "2026-08-17T11:32:00Z",
    "evaluated_by": ACTOR,
}
PACKET_METADATA = {
    "expected_candidate_sha256": EXPECTED_CANDIDATE_SHA256,
    "expected_artifact_set_sha256": EXPECTED_ARTIFACT_SET_SHA256,
    "expected_test_report_sha256": EXPECTED_TEST_REPORT_SHA256,
    "expected_execution_vector_sha256": EXPECTED_EXECUTION_VECTOR_SHA256,
    "expected_policy_sha256": EXPECTED_POLICY_SHA256,
    "expected_evaluation_sha256": EXPECTED_EVALUATION_SHA256,
    "expected_readiness_sha256": EXPECTED_READINESS_SHA256,
    "packet_id": PACKET_ID,
    "prepared_at": "2026-08-17T11:33:00Z",
    "prepared_by": ACTOR,
    "accountable_publisher_id": EXPECTED_ACCOUNTABLE_PUBLISHER_ID,
    "automated_reviewer_id": EXPECTED_AUTOMATED_REVIEWER_ID,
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
def runner_envelope(
    candidate_outcome: CandidatePreparationOutcome,
) -> IperammortamentoRunnerEnvelope:
    return run_iperammortamento_candidate_snapshot(
        candidate_outcome,
        expected_candidate_id=CANDIDATE_ID,
        expected_candidate_sha256=EXPECTED_CANDIDATE_SHA256,
        run_id=RUN_ID,
        executed_at="2026-08-17T11:31:00Z",
        executed_by=ACTOR,
    )


@pytest.fixture(scope="module")
def readiness_outcome(
    runner_envelope: IperammortamentoRunnerEnvelope,
) -> IperammortamentoPublicationReadinessOutcome:
    return build_iperammortamento_publication_readiness(runner_envelope, **READINESS_METADATA)


def _build(
    outcome: IperammortamentoPublicationReadinessOutcome,
    **changes: str,
) -> IperammortamentoFinalReviewPacketV0:
    return build_iperammortamento_final_review_packet(outcome, **{**PACKET_METADATA, **changes})


def _assert_code(
    raised: pytest.ExceptionInfo[IperammortamentoFinalReviewPacketError],
    code: IperammortamentoFinalReviewReasonCode,
) -> None:
    assert raised.value.code is code
    assert str(raised.value) == code.value.lower().replace("_", " ")


def _rehash_policy(policy: PublicationPolicyV0, **changes: object) -> PublicationPolicyV0:
    values = policy.model_dump(mode="python", exclude={"policy_sha256"})
    values.update(changes)
    return PublicationPolicyV0(**values, policy_sha256=publication_policy_record_sha256(**values))


def _rehash_evaluation(
    evaluation: PublicationPolicyEvaluation, **changes: object
) -> PublicationPolicyEvaluation:
    values = evaluation.model_dump(mode="python", exclude={"policy_evaluation_sha256"})
    values.update(changes)
    return PublicationPolicyEvaluation(
        **values,
        policy_evaluation_sha256=publication_policy_evaluation_record_sha256(**values),
    )


def _rehash_readiness(
    outcome: IperammortamentoPublicationReadinessOutcome,
    evaluation: PublicationPolicyEvaluation,
) -> IperammortamentoPublicationReadinessOutcome:
    generic = outcome.publication_policy_outcome.model_copy(update={"evaluation": evaluation})
    values = outcome.model_dump(
        mode="python", exclude={"readiness_sha256", "publication_policy_outcome"}
    )
    values.update(
        evaluation_id=evaluation.evaluation_id,
        evaluated_at=evaluation.evaluated_at,
        evaluated_by=evaluation.evaluated_by,
        policy_sha256=evaluation.policy_sha256,
        policy_evaluation_sha256=evaluation.policy_evaluation_sha256,
        publication_policy_outcome=generic,
    )
    digest_values = {
        key: value for key, value in values.items() if key != "publication_policy_outcome"
    }
    return IperammortamentoPublicationReadinessOutcome(
        **values, readiness_sha256=readiness_record_sha256(**digest_values)
    )


def _stdin(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> None:
    monkeypatch.setattr(
        packet_cli.sys,
        "stdin",
        io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8"),
    )


def _cli_args(**changes: str) -> tuple[str, ...]:
    values = {**PACKET_METADATA, **changes}
    return (
        "--expected-candidate-sha256",
        values["expected_candidate_sha256"],
        "--expected-artifact-set-sha256",
        values["expected_artifact_set_sha256"],
        "--expected-test-report-sha256",
        values["expected_test_report_sha256"],
        "--expected-execution-vector-sha256",
        values["expected_execution_vector_sha256"],
        "--expected-policy-sha256",
        values["expected_policy_sha256"],
        "--expected-evaluation-sha256",
        values["expected_evaluation_sha256"],
        "--expected-readiness-sha256",
        values["expected_readiness_sha256"],
        "--packet-id",
        values["packet_id"],
        "--prepared-at",
        values["prepared_at"],
        "--prepared-by",
        values["prepared_by"],
        "--accountable-publisher-id",
        values["accountable_publisher_id"],
        "--automated-reviewer-id",
        values["automated_reviewer_id"],
    )


def _file_inventory(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(item for item in root.rglob("*") if item.is_file())
    }


def _json_complexity(value: object) -> tuple[int, int]:
    nodes = 0
    maximum_depth = 0
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        nodes += 1
        maximum_depth = max(maximum_depth, depth)
        if type(current) is dict:
            stack.extend((item, depth + 1) for item in current.values())
        elif type(current) is list:
            stack.extend((item, depth + 1) for item in current)
    return maximum_depth, nodes


def _governed_digest_multiset(
    compared: list[tuple[str, str]],
) -> Counter[tuple[str, str]]:
    governed = {
        EXPECTED_CANDIDATE_SHA256,
        EXPECTED_ARTIFACT_SET_SHA256,
        EXPECTED_TEST_REPORT_SHA256,
        EXPECTED_EXECUTION_VECTOR_SHA256,
        EXPECTED_POLICY_SHA256,
        EXPECTED_EVALUATION_SHA256,
        EXPECTED_READINESS_SHA256,
    }
    return Counter(pair for pair in compared if pair[0] in governed or pair[1] in governed)


def test_nominal_packet_is_deterministic_complete_and_not_a_decision(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
) -> None:
    first = _build(readiness_outcome)
    second = _build(readiness_outcome)
    assert first == second
    assert first.readiness_outcome == readiness_outcome
    assert first.packet_sha256 == PACKET_SHA256
    assert packet_sha256(first) == first.packet_sha256
    assert first.governance_profile is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
    assert first.required_assurance is AssuranceLevel.HUMAN_CONFIRMED
    assert first.accountable_publisher_actor_kind is ActorKind.HUMAN
    assert first.automated_reviewer_actor_kind is ActorKind.AUTOMATED_SYSTEM
    assert "status" not in type(first).model_fields
    serialized = first.model_dump_json()
    for forbidden in (
        "AutomatedReviewEvidenceV0",
        "HumanApprovalAttestationV0",
        "ApprovalRecordV1",
        '"APPROVED"',
        '"REJECTED"',
        '"PROVISIONAL"',
    ):
        assert forbidden not in serialized


@pytest.mark.parametrize(
    ("change", "value"),
    (
        ("packet_id", PACKET_ID + ".ALT"),
        ("prepared_at", "2026-08-17T11:33:01Z"),
        ("prepared_by", "AFOS_PACKET_PREPARER"),
    ),
)
def test_packet_metadata_is_hash_sensitive(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    change: str,
    value: str,
) -> None:
    baseline = _build(readiness_outcome)
    alternate = _build(readiness_outcome, **{change: value})
    assert alternate.packet_sha256 != baseline.packet_sha256


@pytest.mark.parametrize(
    ("field", "value"),
    (
        ("packet_id", PACKET_ID + ".ALT"),
        ("prepared_at", "2026-08-17T11:33:01Z"),
        ("prepared_by", "AFOS_PACKET_PREPARER"),
        ("accountable_publisher_id", "FOREIGN.PUBLISHER"),
        ("automated_reviewer_id", "FOREIGN.REVIEWER"),
    ),
)
def test_packet_projection_binds_every_governed_metadata(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    field: str,
    value: str,
) -> None:
    packet = _build(readiness_outcome)
    values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    changed = {**values, field: value}
    assert packet_record_sha256(**changed) != packet.packet_sha256


def test_public_pr44_validator_is_used_exactly_once(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = validate_iperammortamento_publication_readiness_outcome
    calls = 0

    def counted(value: object):
        nonlocal calls
        calls += 1
        return real(value)

    monkeypatch.setattr(
        packet_boundary,
        "validate_iperammortamento_publication_readiness_outcome",
        counted,
    )
    _build(readiness_outcome)
    assert calls == 1


def test_builder_and_public_validator_use_the_same_full_helper_once(
    runner_envelope: IperammortamentoRunnerEnvelope,
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_helper = readiness_boundary._validate_publication_readiness_outcome
    helper_calls = 0

    def counted(value: object) -> IperammortamentoPublicationReadinessOutcome:
        nonlocal helper_calls
        helper_calls += 1
        assert type(value) is IperammortamentoPublicationReadinessOutcome
        assert IperammortamentoPublicationReadinessOutcome.model_validate_json(
            value.model_dump_json(warnings="error")
        ) == value
        return real_helper(value)

    monkeypatch.setattr(readiness_boundary, "_validate_publication_readiness_outcome", counted)
    built = build_iperammortamento_publication_readiness(runner_envelope, **READINESS_METADATA)
    assert built == readiness_outcome
    assert helper_calls == 1
    validated = validate_iperammortamento_publication_readiness_outcome(readiness_outcome)
    assert validated == readiness_outcome
    assert helper_calls == 2

    public_parameters = inspect.signature(
        validate_iperammortamento_publication_readiness_outcome
    ).parameters
    helper_parameters = inspect.signature(real_helper).parameters
    assert tuple(public_parameters) == ("value",)
    assert tuple(helper_parameters) == ("value",)
    assert all(
        parameter.default is inspect.Parameter.empty
        for parameter in public_parameters.values()
    )
    assert all(
        parameter.default is inspect.Parameter.empty
        for parameter in helper_parameters.values()
    )


def test_public_validator_digest_multiset_is_exact_and_individual(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = readiness_boundary.hmac.compare_digest
    compared: list[tuple[str, str]] = []

    def tracked(left: str, right: str) -> bool:
        compared.append((left, right))
        return real(left, right)

    monkeypatch.setattr(readiness_boundary.hmac, "compare_digest", tracked)
    assert (
        validate_iperammortamento_publication_readiness_outcome(readiness_outcome)
        == readiness_outcome
    )
    actual = _governed_digest_multiset(compared)
    assert actual == Counter(
        {
            (EXPECTED_CANDIDATE_SHA256, EXPECTED_CANDIDATE_SHA256): 4,
            (EXPECTED_ARTIFACT_SET_SHA256, EXPECTED_ARTIFACT_SET_SHA256): 1,
            (EXPECTED_TEST_REPORT_SHA256, EXPECTED_TEST_REPORT_SHA256): 4,
            (EXPECTED_EXECUTION_VECTOR_SHA256, EXPECTED_EXECUTION_VECTOR_SHA256): 1,
            (EXPECTED_POLICY_SHA256, EXPECTED_POLICY_SHA256): 4,
            (EXPECTED_EVALUATION_SHA256, EXPECTED_EVALUATION_SHA256): 3,
            (EXPECTED_READINESS_SHA256, EXPECTED_READINESS_SHA256): 1,
        }
    )
    assert all(len(left) == 64 and len(right) == 64 for left, right in actual)


def test_pr45_digest_guard_map_is_exact_individual_and_reason_aware() -> None:
    digest_specs = {
        "candidate": (
            "candidate_sha256",
            "expected_candidate_sha256",
            "EXPECTED_CANDIDATE_SHA256",
            "CANDIDATE_FINGERPRINT_MISMATCH",
            "packet candidate binding mismatch",
        ),
        "artifact-set": (
            "artifact_set_sha256",
            "expected_artifact_set_sha256",
            "EXPECTED_ARTIFACT_SET_SHA256",
            "ARTIFACT_SET_FINGERPRINT_MISMATCH",
            "packet artifact set binding mismatch",
        ),
        "test-report": (
            "test_report_sha256",
            "expected_test_report_sha256",
            "EXPECTED_TEST_REPORT_SHA256",
            "REPORT_FINGERPRINT_MISMATCH",
            "packet report binding mismatch",
        ),
        "execution-vector": (
            "execution_vector_sha256",
            "expected_execution_vector_sha256",
            "EXPECTED_EXECUTION_VECTOR_SHA256",
            "EXECUTION_VECTOR_FINGERPRINT_MISMATCH",
            "packet execution vector binding mismatch",
        ),
        "policy": (
            "policy_sha256",
            "expected_policy_sha256",
            "EXPECTED_POLICY_SHA256",
            "POLICY_FINGERPRINT_MISMATCH",
            "packet policy binding mismatch",
        ),
        "evaluation": (
            "policy_evaluation_sha256",
            "expected_evaluation_sha256",
            "EXPECTED_EVALUATION_SHA256",
            "EVALUATION_FINGERPRINT_MISMATCH",
            "packet evaluation binding mismatch",
        ),
        "readiness": (
            "readiness_sha256",
            "expected_readiness_sha256",
            "EXPECTED_READINESS_SHA256",
            "READINESS_FINGERPRINT_MISMATCH",
            "packet readiness binding mismatch",
        ),
    }
    expected: dict[tuple[str, str], tuple[str, str, str, str]] = {}
    for kind, (field, expected_input, golden, reason, model_message) in digest_specs.items():
        guard_stem = kind.replace("-", "_").replace("test_", "")
        expected[("expected_golden", f"expected_{guard_stem}_golden")] = (
            kind,
            expected_input,
            golden,
            reason,
        )
        expected[("outcome_expected", f"outcome_{guard_stem}_expected")] = (
            kind,
            f"validated.{field}",
            expected_input,
            reason,
        )
        packet_guard = "packet_report_binding" if kind == "test-report" else (
            f"packet_{guard_stem}_binding"
        )
        expected[("packet_outcome_binding", packet_guard)] = (
            kind,
            f"self.{field}",
            f"self.readiness_outcome.{field}",
            model_message,
        )

    tree = ast.parse(inspect.getsource(packet_boundary))
    actual: dict[tuple[str, str], tuple[str, str, str, str]] = {}
    occurrences: Counter[tuple[str, str]] = Counter()
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.UnaryOp):
            continue
        call = node.test.operand
        if not isinstance(call, ast.Call) or ast.unparse(call.func) != "_compare_digest_guarded":
            continue
        keywords = {item.arg: item.value for item in call.keywords if item.arg is not None}
        phase = ast.literal_eval(keywords["phase"])
        guard = ast.literal_eval(keywords["guard"])
        statement = node.body[0]
        if isinstance(statement, ast.Raise):
            assert isinstance(statement.exc, ast.Call)
            reason = ast.literal_eval(statement.exc.args[0])
        else:
            reason = ast.unparse(statement).rsplit(".", 1)[-1].rstrip(")")
        occurrences[(phase, guard)] += 1
        actual_expression = ast.unparse(keywords["actual"])
        expected_expression = ast.unparse(keywords["expected"])
        joined = f"{actual_expression} {expected_expression}"
        kind = next(
            candidate_kind
            for candidate_kind, (field, expected_input, *_rest) in digest_specs.items()
            if field in joined or expected_input in joined
        )
        actual[(phase, guard)] = (kind, actual_expression, expected_expression, reason)
    assert len(expected) == 21
    assert occurrences == Counter({key: 1 for key in expected})
    assert actual == expected

    source = inspect.getsource(packet_boundary)
    for forbidden in ("digest_fields", "supplied =", "observed =", "golden =", "codes =", "zip("):
        assert forbidden not in source
    parameters = inspect.signature(packet_boundary._compare_digest_guarded).parameters
    assert tuple(parameters) == ("phase", "guard", "actual", "expected")
    assert all(
        parameter.kind is inspect.Parameter.KEYWORD_ONLY for parameter in parameters.values()
    )
    assert all(parameter.default is inspect.Parameter.empty for parameter in parameters.values())
    helper_tree = ast.parse(inspect.getsource(packet_boundary._compare_digest_guarded))
    assert [
        ast.unparse(node.func)
        for node in ast.walk(helper_tree)
        if isinstance(node, ast.Call)
    ] == ["hmac.compare_digest"]


@pytest.mark.parametrize(
    ("field", "code"),
    (
        (
            "expected_candidate_sha256",
            IperammortamentoFinalReviewReasonCode.CANDIDATE_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_artifact_set_sha256",
            IperammortamentoFinalReviewReasonCode.ARTIFACT_SET_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_test_report_sha256",
            IperammortamentoFinalReviewReasonCode.REPORT_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_execution_vector_sha256",
            IperammortamentoFinalReviewReasonCode.EXECUTION_VECTOR_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_policy_sha256",
            IperammortamentoFinalReviewReasonCode.POLICY_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_evaluation_sha256",
            IperammortamentoFinalReviewReasonCode.EVALUATION_FINGERPRINT_MISMATCH,
        ),
        (
            "expected_readiness_sha256",
            IperammortamentoFinalReviewReasonCode.READINESS_FINGERPRINT_MISMATCH,
        ),
    ),
)
def test_each_external_anchor_is_independent_and_mutation_sensitive(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    field: str,
    code: IperammortamentoFinalReviewReasonCode,
) -> None:
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(readiness_outcome, **{field: "0" * 64})
    _assert_code(raised, code)


def test_invalid_fingerprint_shape_and_packet_metadata_are_specific(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
) -> None:
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(readiness_outcome, expected_candidate_sha256="invalid")
    _assert_code(raised, IperammortamentoFinalReviewReasonCode.EXPECTED_FINGERPRINT_INVALID)
    for changes in (
        {"packet_id": "invalid packet"},
        {"prepared_at": "2026-08-17"},
        {"prepared_at": "2026-08-17T11:31:59Z"},
    ):
        with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
            _build(readiness_outcome, **changes)
        _assert_code(raised, IperammortamentoFinalReviewReasonCode.PACKET_METADATA_INVALID)


def test_boundary_guard_precedence_is_contractual(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_validator = validate_iperammortamento_publication_readiness_outcome
    validator_calls = 0
    packet_calls = 0

    def counted(value: object) -> IperammortamentoPublicationReadinessOutcome:
        nonlocal validator_calls
        validator_calls += 1
        return real_validator(value)

    def forbidden_packet(*args, **kwargs) -> None:
        nonlocal packet_calls
        packet_calls += 1
        del args, kwargs
        raise AssertionError("packet construction reached")

    monkeypatch.setattr(
        packet_boundary,
        "validate_iperammortamento_publication_readiness_outcome",
        counted,
    )
    monkeypatch.setattr(
        packet_boundary,
        "IperammortamentoFinalReviewPacketV0",
        forbidden_packet,
    )
    incoherent = readiness_outcome.model_copy(update={"candidate_sha256": "0" * 64})
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(incoherent, expected_candidate_sha256="invalid", packet_id="bad id")
    _assert_code(
        raised,
        IperammortamentoFinalReviewReasonCode.EXPECTED_FINGERPRINT_INVALID,
    )
    assert validator_calls == 0
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(
            incoherent,
            packet_id="bad id",
            accountable_publisher_id="FOREIGN.PUBLISHER",
        )
    _assert_code(raised, IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT)
    assert validator_calls == 1
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(
            readiness_outcome,
            expected_candidate_sha256="0" * 64,
            packet_id="bad id",
        )
    _assert_code(
        raised,
        IperammortamentoFinalReviewReasonCode.CANDIDATE_FINGERPRINT_MISMATCH,
    )
    assert validator_calls == 2
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(
            readiness_outcome,
            packet_id="bad id",
            accountable_publisher_id="FOREIGN.PUBLISHER",
        )
    _assert_code(raised, IperammortamentoFinalReviewReasonCode.PACKET_METADATA_INVALID)
    assert validator_calls == 3
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(
            readiness_outcome,
            accountable_publisher_id="FOREIGN.PUBLISHER",
        )
    _assert_code(
        raised,
        IperammortamentoFinalReviewReasonCode.GOVERNANCE_BINDING_MISMATCH,
    )
    assert validator_calls == 4
    assert packet_calls == 0


def test_prepared_at_accepts_exact_evaluation_time_and_rejects_variants(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_validator = validate_iperammortamento_publication_readiness_outcome
    validator_calls = 0

    def counted(value: object) -> IperammortamentoPublicationReadinessOutcome:
        nonlocal validator_calls
        validator_calls += 1
        return real_validator(value)

    monkeypatch.setattr(
        packet_boundary,
        "validate_iperammortamento_publication_readiness_outcome",
        counted,
    )
    packet = _build(readiness_outcome, prepared_at=readiness_outcome.evaluated_at)
    assert packet.prepared_at == readiness_outcome.evaluated_at
    assert validator_calls == 1
    for prepared_at in (
        "2026-08-17T11:32:00+00:00",
        "2026-08-17T12:32:00+01:00",
        "2026-08-17T11:32:00.000Z",
        "2026-08-17T11:32:00",
        "2026-02-30T11:32:00Z",
    ):
        with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
            _build(readiness_outcome, prepared_at=prepared_at)
        _assert_code(
            raised,
            IperammortamentoFinalReviewReasonCode.PACKET_METADATA_INVALID,
        )
    assert validator_calls == 6


@pytest.mark.parametrize(
    "changes",
    (
        {"accountable_publisher_id": "FOREIGN.PUBLISHER"},
        {"automated_reviewer_id": "FOREIGN.REVIEWER"},
    ),
)
def test_governance_actor_ids_are_closed(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    changes: dict[str, str],
) -> None:
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(readiness_outcome, **changes)
    _assert_code(raised, IperammortamentoFinalReviewReasonCode.GOVERNANCE_BINDING_MISMATCH)


def test_packet_model_rejects_governance_and_hash_tampering(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
) -> None:
    packet = _build(readiness_outcome)
    raw = packet.model_dump(mode="python", exclude={"packet_sha256"})
    for field, value in (
        ("governance_profile", GovernanceProfile.AUTOMATED_PROVISIONAL),
        ("required_assurance", AssuranceLevel.PROVISIONAL),
        ("accountable_publisher_id", "FOREIGN.PUBLISHER"),
        ("accountable_publisher_actor_kind", ActorKind.AUTOMATED_SYSTEM),
        ("automated_reviewer_id", "FOREIGN.REVIEWER"),
        ("automated_reviewer_actor_kind", ActorKind.HUMAN),
    ):
        changed = {**raw, field: value}
        digest = packet_record_sha256(**changed)
        with pytest.raises(ValidationError, match="governance binding mismatch"):
            IperammortamentoFinalReviewPacketV0(
                **changed,
                packet_sha256=digest,
            )
    with pytest.raises(ValidationError, match="packet hash mismatch"):
        IperammortamentoFinalReviewPacketV0(**raw, packet_sha256="0" * 64)


def test_coherently_rehashed_policy_and_evaluation_tampering_is_rejected(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
) -> None:
    evaluation = readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
    changed_policy = _rehash_policy(evaluation.policy, minimum_direct_cases_per_rule=4)
    changed_evaluation = _rehash_evaluation(
        evaluation,
        policy=changed_policy,
        policy_sha256=changed_policy.policy_sha256,
    )
    changed = _rehash_readiness(readiness_outcome, changed_evaluation)
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(
            changed,
            expected_policy_sha256=changed.policy_sha256,
            expected_evaluation_sha256=changed.policy_evaluation_sha256,
            expected_readiness_sha256=changed.readiness_sha256,
        )
    _assert_code(raised, IperammortamentoFinalReviewReasonCode.INPUT_OUTCOME_INCOHERENT)


@pytest.mark.parametrize(
    "mutation",
    (
        "missing",
        "additional",
        "substituted_id",
        "substituted_version",
        "redistributed_counts",
        "aggregate_count",
        "aggregate_reason",
    ),
)
def test_coherently_rehashed_evidence_mutations_hit_structural_oracle(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    mutation: str,
) -> None:
    evaluation = readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
    values = evaluation.evidence.model_dump(mode="python")
    rules = list(evaluation.evidence.per_rule)
    if mutation == "missing":
        rules.pop()
    elif mutation == "additional":
        rules.append(
            PublicationPolicyRuleEvidence(
                **{
                    **rules[-1].model_dump(mode="python"),
                    "rule_id": "IT.NAT.IPERAMM2026.EXTRA.001",
                }
            )
        )
    elif mutation == "substituted_id":
        rules[0] = PublicationPolicyRuleEvidence(
            **{
                **rules[0].model_dump(mode="python"),
                "rule_id": "IT.NAT.IPERAMM2026.SUBSTITUTED.001",
            }
        )
    elif mutation == "substituted_version":
        rules[0] = PublicationPolicyRuleEvidence(
            **{**rules[0].model_dump(mode="python"), "rule_version": "0.1.1"}
        )
    elif mutation == "redistributed_counts":
        rules[3] = rules[3].model_copy(update={"direct_case_count": rules[3].direct_case_count + 1})
        rules[13] = rules[13].model_copy(
            update={"direct_case_count": rules[13].direct_case_count - 1}
        )
    elif mutation == "aggregate_count":
        values["aggregate_case_count"] += 1
    else:
        values["aggregate_reason_codes"] = (
            *values["aggregate_reason_codes"],
            AggregateReasonCode.NO_APPLICABLE_REQUIREMENTS,
        )
        values["aggregate_reason_codes"] = tuple(
            sorted(values["aggregate_reason_codes"], key=lambda item: item.value)
        )
    if mutation in {
        "missing",
        "additional",
        "substituted_id",
        "substituted_version",
        "redistributed_counts",
    }:
        rules.sort(key=lambda item: (item.rule_id, item.rule_version))
        values["per_rule"] = tuple(rules)
    evidence = PublicationPolicyEvidenceSnapshot(**values)
    changed_evaluation = _rehash_evaluation(evaluation, evidence=evidence)
    changed = _rehash_readiness(readiness_outcome, changed_evaluation)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        validate_iperammortamento_publication_readiness_outcome(changed)
    assert raised.value.code is IperammortamentoReadinessReasonCode.POLICY_EVIDENCE_BINDING_MISMATCH


@pytest.mark.parametrize("mutation", ("state", "reason"))
def test_applicability_state_and_reason_tampering_reaches_evidence_oracle(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    mutation: str,
) -> None:
    evaluation = readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
    values = evaluation.evidence.model_dump(mode="python")
    rules = list(evaluation.evidence.per_rule)
    index = next(
        position
        for position, item in enumerate(rules)
        if item.rule_id == "IT.NAT.IPERAMM2026.SUBJ.002.FER"
    )
    rule_values = rules[index].model_dump(mode="python")
    if mutation == "state":
        rule_values["direct_rule_states"] = tuple(
            state
            for state in rule_values["direct_rule_states"]
            if state is not RuleState.NOT_APPLICABLE
        )
    else:
        rule_values["direct_reason_codes"] = tuple(
            reason
            for reason in rule_values["direct_reason_codes"]
            if reason is not ReasonCode.APPLICABILITY_NOT_MET
        )
    rules[index] = PublicationPolicyRuleEvidence(**rule_values)
    values["per_rule"] = tuple(rules)
    evidence = PublicationPolicyEvidenceSnapshot(**values)
    changed_evaluation = _rehash_evaluation(evaluation, evidence=evidence)
    assert changed_evaluation.decision == evaluation.decision
    assert changed_evaluation.violations == ()
    changed = _rehash_readiness(readiness_outcome, changed_evaluation)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        validate_iperammortamento_publication_readiness_outcome(changed)
    assert raised.value.code is IperammortamentoReadinessReasonCode.POLICY_EVIDENCE_BINDING_MISMATCH


def test_builder_hostile_evidence_must_reach_the_full_helper(
    runner_envelope: IperammortamentoRunnerEnvelope,
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    evaluation = readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
    values = evaluation.evidence.model_dump(mode="python")
    rules = list(evaluation.evidence.per_rule)
    index = next(
        position
        for position, item in enumerate(rules)
        if item.rule_id == "IT.NAT.IPERAMM2026.SUBJ.002.FER"
    )
    rule_values = rules[index].model_dump(mode="python")
    rule_values["direct_rule_states"] = tuple(
        state
        for state in rule_values["direct_rule_states"]
        if state is not RuleState.NOT_APPLICABLE
    )
    rules[index] = PublicationPolicyRuleEvidence(**rule_values)
    values["per_rule"] = tuple(rules)
    evidence = PublicationPolicyEvidenceSnapshot(**values)
    hostile_evaluation = _rehash_evaluation(evaluation, evidence=evidence)
    hostile = readiness_outcome.publication_policy_outcome.model_copy(
        update={"evaluation": hostile_evaluation}
    )
    assert type(hostile).model_validate_json(hostile.model_dump_json(warnings="error")) == hostile

    helper_calls = 0
    real_helper = readiness_boundary._validate_publication_readiness_outcome

    def counted(value: object) -> IperammortamentoPublicationReadinessOutcome:
        nonlocal helper_calls
        helper_calls += 1
        return real_helper(value)

    monkeypatch.setattr(
        readiness_boundary,
        "evaluate_publication_policy",
        lambda *args, **kwargs: hostile,
    )
    monkeypatch.setattr(readiness_boundary, "_policy_evidence_bound", lambda *args: True)
    monkeypatch.setattr(readiness_boundary, "_validate_publication_readiness_outcome", counted)
    with pytest.raises(IperammortamentoPublicationReadinessError) as raised:
        build_iperammortamento_publication_readiness(runner_envelope, **READINESS_METADATA)
    assert raised.value.code is IperammortamentoReadinessReasonCode.POLICY_EVIDENCE_BINDING_MISMATCH
    assert helper_calls == 1


@pytest.mark.parametrize(
    "mutation",
    ("duplicate", "coverage", "aggregate_state", "report_status"),
)
def test_nonrepresentable_evidence_mutations_fail_strict_model_validation(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    mutation: str,
) -> None:
    evaluation = readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
    values = evaluation.evidence.model_dump(mode="python")
    if mutation == "duplicate":
        rules = list(evaluation.evidence.per_rule)
        rules[-1] = rules[0]
        values["per_rule"] = tuple(rules)
    elif mutation == "coverage":
        values["direct_coverage_basis_points"] -= 1
    elif mutation == "aggregate_state":
        values["aggregate_states"] = values["aggregate_states"][:-1]
    else:
        values["test_report_status"] = TestRunReportStatus.FAILED
    if mutation in {"duplicate", "coverage"}:
        with pytest.raises(ValidationError):
            PublicationPolicyEvidenceSnapshot(**values)
        return
    evidence = PublicationPolicyEvidenceSnapshot(**values)
    with pytest.raises(ValidationError, match="violations are inconsistent"):
        _rehash_evaluation(evaluation, evidence=evidence)


def test_packet_structural_binding_cannot_be_rehashed_away(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
) -> None:
    packet = _build(readiness_outcome)
    evaluation = readiness_outcome.publication_policy_outcome.evaluation
    assert evaluation is not None
    evidence = PublicationPolicyEvidenceSnapshot(
        **{
            **evaluation.evidence.model_dump(mode="python"),
            "aggregate_case_count": evaluation.evidence.aggregate_case_count + 1,
        }
    )
    changed_evaluation = _rehash_evaluation(evaluation, evidence=evidence)
    changed_readiness = _rehash_readiness(readiness_outcome, changed_evaluation)
    values = packet.model_dump(mode="python", exclude={"packet_sha256"})
    values["readiness_outcome"] = changed_readiness
    digest = packet_record_sha256(**values)
    with pytest.raises(ValidationError, match="packet evaluation binding mismatch"):
        IperammortamentoFinalReviewPacketV0(**values, packet_sha256=digest)


def test_packet_construction_failure_has_reachable_reason_code(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(packet_boundary, "packet_sha256", lambda packet: "0" * 64)
    with pytest.raises(IperammortamentoFinalReviewPacketError) as raised:
        _build(readiness_outcome)
    _assert_code(raised, IperammortamentoFinalReviewReasonCode.PACKET_BUILD_FAILED)


@pytest.mark.parametrize(
    "payload",
    (
        b"",
        b"null",
        b"[]",
        b"{}{}",
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":-Infinity}',
        b'{"x":1.0}',
        b'{"x":1e2}',
        b'{"x":1,"x":2}',
        b"\xef\xbb\xbf{}",
        b"\xff",
    ),
)
def test_cli_hostile_parser_is_static(
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
    payload: bytes,
) -> None:
    _stdin(monkeypatch, payload)
    assert packet_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (packet_cli.STATIC_ERROR + "\n").encode()


@pytest.mark.parametrize(
    ("needle", "replacement"),
    (
        (
            b'"aggregate_case_count":26',
            b'"aggregate_case_count":26.0',
        ),
        (
            b'"aggregate_case_count":26',
            b'"aggregate_case_count":2.6e1',
        ),
        (
            b'"aggregate_case_count":26',
            b'"aggregate_case_count":NaN',
        ),
    ),
)
def test_numeric_parser_guards_fire_before_model_validation(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    needle: bytes,
    replacement: bytes,
) -> None:
    payload = (
        readiness_outcome.model_dump_json()
        .encode()
        .replace(
            needle,
            replacement,
            1,
        )
    )
    calls = 0

    def forbidden(value: object) -> object:
        nonlocal calls
        calls += 1
        del value
        raise AssertionError("model validation reached")

    monkeypatch.setattr(
        packet_cli.IperammortamentoPublicationReadinessOutcome,
        "model_validate_json",
        forbidden,
    )
    _stdin(monkeypatch, payload)
    with pytest.raises(packet_cli._CliInputError):
        packet_cli._read_readiness_outcome()
    assert calls == 0


def test_duplicate_key_guard_is_mutation_sensitive_on_nominal_payload(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = (
        readiness_outcome.model_dump_json()
        .encode()
        .replace(
            b'"evidence":{"candidate_id":',
            b'"evidence":{"candidate_id":"shadowed","candidate_id":',
            1,
        )
    )
    calls = 0

    def forbidden(value: object) -> object:
        nonlocal calls
        calls += 1
        del value
        raise AssertionError("model validation reached")

    monkeypatch.setattr(
        packet_cli.IperammortamentoPublicationReadinessOutcome,
        "model_validate_json",
        forbidden,
    )
    _stdin(monkeypatch, payload)
    with pytest.raises(packet_cli._CliInputError, match="duplicate JSON key"):
        packet_cli._read_readiness_outcome()
    assert calls == 0


def test_json_depth_node_and_integer_budgets_are_static(
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    payloads = (
        (
            b'{"x":'
            + b"[" * (packet_cli.MAX_JSON_DEPTH - 1)
            + b"0"
            + b"]" * (packet_cli.MAX_JSON_DEPTH - 1)
            + b"}"
        ),
        json.dumps([None] * packet_cli.MAX_JSON_NODES).encode(),
        (b'{"x":' + b"9" * 10_000 + b"}"),
    )
    for payload in payloads:
        _stdin(monkeypatch, payload)
        assert packet_cli.main(_cli_args()) == 1
        captured = capsysbinary.readouterr()
        assert captured.out == b""
        assert captured.err == (packet_cli.STATIC_ERROR + "\n").encode()


def test_json_budget_exact_boundaries_and_nominal_measurement(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
) -> None:
    exact_depth: object = 0
    for _ in range(packet_cli.MAX_JSON_DEPTH - 1):
        exact_depth = [exact_depth]
    assert _json_complexity(exact_depth) == (32, 32)
    packet_cli._validate_json_complexity(exact_depth)

    over_depth = [exact_depth]
    assert _json_complexity(over_depth) == (33, 33)
    with pytest.raises(packet_cli._CliInputError, match="JSON complexity limit exceeded"):
        packet_cli._validate_json_complexity(over_depth)

    exact_nodes = [None] * (packet_cli.MAX_JSON_NODES - 1)
    assert _json_complexity(exact_nodes) == (2, 20_000)
    packet_cli._validate_json_complexity(exact_nodes)

    over_nodes = [None] * packet_cli.MAX_JSON_NODES
    assert _json_complexity(over_nodes) == (2, 20_001)
    with pytest.raises(packet_cli._CliInputError, match="JSON complexity limit exceeded"):
        packet_cli._validate_json_complexity(over_nodes)

    nominal = json.loads(readiness_outcome.model_dump_json(warnings="error"))
    nominal_complexity = _json_complexity(nominal)
    assert nominal_complexity == (8, 371)
    assert nominal_complexity[0] <= packet_cli.MAX_JSON_DEPTH
    assert nominal_complexity[1] <= packet_cli.MAX_JSON_NODES


@pytest.mark.parametrize("error", (RecursionError("deep"), ValueError("integer limit")))
def test_json_parser_runtime_limits_have_static_diagnostics(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
    error: Exception,
) -> None:
    monkeypatch.setattr(
        packet_cli.json,
        "loads",
        lambda *args, **kwargs: (_ for _ in ()).throw(error),
    )
    _stdin(monkeypatch, readiness_outcome.model_dump_json(warnings="error").encode())
    assert packet_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (packet_cli.STATIC_ERROR + "\n").encode()


def test_cli_accepts_trailing_whitespace_only(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    _stdin(monkeypatch, readiness_outcome.model_dump_json().encode() + b" \r\n\t")
    assert packet_cli.main(_cli_args()) == 0
    assert capsysbinary.readouterr().err == b""


def test_cli_exact_limit_and_plus_one(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    payload = readiness_outcome.model_dump_json().encode()
    exact = payload + b" " * (packet_cli.MAX_STDIN_BYTES - len(payload))
    _stdin(monkeypatch, exact)
    assert packet_cli.main(_cli_args()) == 0
    assert capsysbinary.readouterr().err == b""
    _stdin(monkeypatch, exact + b" ")
    assert packet_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (packet_cli.STATIC_ERROR + "\n").encode()


def test_cli_output_is_canonical_and_complete(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
) -> None:
    _stdin(monkeypatch, readiness_outcome.model_dump_json().encode())
    assert packet_cli.main(_cli_args()) == 0
    captured = capsysbinary.readouterr()
    assert captured.err == b""
    packet = IperammortamentoFinalReviewPacketV0.model_validate_json(captured.out)
    assert packet.readiness_outcome == readiness_outcome
    assert packet.packet_sha256 == PACKET_SHA256
    assert len(captured.out) == PACKET_CANONICAL_BYTES
    assert captured.out == packet_cli._canonical_json(packet.model_dump(mode="json"))


@pytest.mark.parametrize("location", ("top", "nested"))
def test_cli_rejects_extra_before_boundary(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsysbinary,
    location: str,
) -> None:
    raw = json.loads(readiness_outcome.model_dump_json())
    if location == "top":
        raw["extra"] = True
    else:
        raw["publication_policy_outcome"]["evaluation"]["evidence"]["extra"] = True
    calls = 0

    def forbidden(*args, **kwargs):
        nonlocal calls
        calls += 1
        del args, kwargs
        raise AssertionError

    monkeypatch.setattr(packet_cli, "build_iperammortamento_final_review_packet", forbidden)
    _stdin(monkeypatch, json.dumps(raw).encode())
    assert packet_cli.main(_cli_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (packet_cli.STATIC_ERROR + "\n").encode()
    assert calls == 0


class _WriteBuffer:
    def __init__(self, *, error: BaseException | None = None, short: bool = False) -> None:
        self.calls = 0
        self.flush_calls = 0
        self.payloads: list[bytes] = []
        self.error = error
        self.short = short

    def write(self, payload: bytes) -> int:
        self.calls += 1
        self.payloads.append(payload)
        if self.error is not None:
            raise self.error
        return len(payload) - 1 if self.short else len(payload)

    def flush(self) -> None:
        self.flush_calls += 1


class _BinaryStdout:
    def __init__(self, buffer: _WriteBuffer) -> None:
        self.buffer = buffer


def test_nominal_stdout_has_one_write_and_one_flush(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
) -> None:
    buffer = _WriteBuffer()
    _stdin(monkeypatch, readiness_outcome.model_dump_json(warnings="error").encode())
    monkeypatch.setattr(packet_cli.sys, "stdout", _BinaryStdout(buffer))
    assert packet_cli.main(_cli_args()) == 0
    assert buffer.calls == 1
    assert buffer.flush_calls == 1
    payload = b"".join(buffer.payloads)
    packet = IperammortamentoFinalReviewPacketV0.model_validate_json(payload)
    assert packet.packet_sha256 == PACKET_SHA256
    assert len(payload) == PACKET_CANONICAL_BYTES
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("buffer", (_WriteBuffer(error=OSError("boom")), _WriteBuffer(short=True)))
def test_stdout_failure_has_no_retry_and_static_stderr(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
    buffer: _WriteBuffer,
) -> None:
    _stdin(monkeypatch, readiness_outcome.model_dump_json().encode())
    monkeypatch.setattr(packet_cli.sys, "stdout", _BinaryStdout(buffer))
    assert packet_cli.main(_cli_args()) == 1
    assert buffer.calls == 1
    assert capsys.readouterr().err == packet_cli.STATIC_ERROR + "\n"


def test_stderr_unavailable_does_not_retry_stdout(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenStderr:
        def write(self, value: str) -> int:
            del value
            raise OSError("stderr unavailable")

    buffer = _WriteBuffer(error=OSError("stdout unavailable"))
    _stdin(monkeypatch, readiness_outcome.model_dump_json().encode())
    monkeypatch.setattr(packet_cli.sys, "stdout", _BinaryStdout(buffer))
    monkeypatch.setattr(packet_cli.sys, "stderr", BrokenStderr())
    assert packet_cli.main(_cli_args()) == 1
    assert buffer.calls == 1


@pytest.mark.parametrize("error", (KeyboardInterrupt(), SystemExit(7)))
def test_process_control_exceptions_propagate(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
    error: BaseException,
) -> None:
    def interrupted(*args, **kwargs):
        del args, kwargs
        raise error

    _stdin(monkeypatch, readiness_outcome.model_dump_json().encode())
    monkeypatch.setattr(packet_cli, "build_iperammortamento_final_review_packet", interrupted)
    with pytest.raises(type(error)):
        packet_cli.main(_cli_args())


def test_boundary_has_no_runtime_downstream_or_io_calls(
    readiness_outcome: IperammortamentoPublicationReadinessOutcome,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    validator_calls = 0

    def forbidden(name: str):
        def fail(*args, **kwargs):
            del args, kwargs
            calls.append(name)
            raise AssertionError(f"forbidden side effect: {name}")

        return fail

    real_validator = validate_iperammortamento_publication_readiness_outcome

    def counted(value: object) -> IperammortamentoPublicationReadinessOutcome:
        nonlocal validator_calls
        validator_calls += 1
        return real_validator(value)

    monkeypatch.setattr(candidate_boundary, "prepare_candidate", forbidden("candidate"))
    monkeypatch.setattr(
        generic_runner_boundary,
        "run_candidate_tests",
        forbidden("runner"),
    )
    monkeypatch.setattr(
        readiness_boundary,
        "evaluate_publication_policy",
        forbidden("policy"),
    )
    monkeypatch.setattr(
        approval_boundary,
        "evaluate_approval_governance",
        forbidden("approval"),
    )
    monkeypatch.setattr(
        packet_boundary,
        "validate_iperammortamento_publication_readiness_outcome",
        counted,
    )
    monkeypatch.setattr(
        release_boundary,
        "build_publication_release",
        forbidden("release"),
    )
    monkeypatch.setattr(
        registry_boundary,
        "resolve_executable_rule_pack",
        forbidden("registry"),
    )
    monkeypatch.setattr(
        runtime_boundary,
        "execute_pre_eligibility_workflow",
        forbidden("runtime"),
    )
    monkeypatch.setattr(
        dossier_boundary,
        "build_pre_eligibility_dossier",
        forbidden("dossier"),
    )
    monkeypatch.setattr(builtins, "open", forbidden("filesystem-open"))
    monkeypatch.setattr(Path, "read_bytes", forbidden("filesystem-read"))
    monkeypatch.setattr(Path, "write_bytes", forbidden("filesystem-write"))
    monkeypatch.setattr(socket, "create_connection", forbidden("network"))
    monkeypatch.setattr(socket.socket, "connect", forbidden("network-connect"))
    packet = _build(readiness_outcome)
    assert packet.packet_sha256 == PACKET_SHA256
    assert validator_calls == 1
    assert calls == []


def test_real_subprocess_pipe_pr42_pr43_pr44_pr45(tmp_path: Path) -> None:
    controlled_root = tmp_path / "controlled"
    controlled_api = controlled_root / "apps" / "api"
    controlled_pack = (
        controlled_root / "rule-packs" / "it" / "national" / "iperammortamento-2026-2028"
    )
    final_cwd = controlled_root / "run" / "pr45"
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
    final_cwd.mkdir(parents=True)
    before = _file_inventory(controlled_root)
    env = {
        **os.environ,
        "PYTHONPATH": str(controlled_api),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    commands = (
        (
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
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_runner_cli",
            "--expected-candidate-id",
            CANDIDATE_ID,
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--run-id",
            RUN_ID,
            "--executed-at",
            "2026-08-17T11:31:00Z",
            "--executed-by",
            ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_publication_readiness_cli",
            "--expected-candidate-id",
            CANDIDATE_ID,
            "--expected-candidate-sha256",
            EXPECTED_CANDIDATE_SHA256,
            "--expected-run-id",
            RUN_ID,
            "--expected-test-report-sha256",
            EXPECTED_TEST_REPORT_SHA256,
            "--expected-executed-at",
            "2026-08-17T11:31:00Z",
            "--expected-executed-by",
            ACTOR,
            "--evaluation-id",
            EVALUATION_ID,
            "--evaluated-at",
            "2026-08-17T11:32:00Z",
            "--evaluated-by",
            ACTOR,
        ),
        (
            sys.executable,
            "-m",
            "app.api.rule_packs.iperammortamento_final_review_packet_cli",
            *_cli_args(),
        ),
    )
    payload: bytes | None = None
    processes: list[subprocess.CompletedProcess[bytes]] = []
    inputs: list[bytes | None] = []
    for index, command in enumerate(commands):
        inputs.append(payload)
        process = subprocess.run(
            command,
            cwd=controlled_api if index < 3 else final_cwd,
            env=env,
            input=payload,
            capture_output=True,
            check=False,
        )
        processes.append(process)
        payload = process.stdout
    after = _file_inventory(controlled_root)
    for process in processes:
        assert process.returncode == 0
        assert process.stderr == b""
    assert payload is not None
    packet = IperammortamentoFinalReviewPacketV0.model_validate_json(payload)
    readiness = IperammortamentoPublicationReadinessOutcome.model_validate_json(processes[2].stdout)
    assert inputs == [
        None,
        processes[0].stdout,
        processes[1].stdout,
        processes[2].stdout,
    ]
    assert packet.readiness_outcome == readiness
    assert set(json.loads(payload)) == set(IperammortamentoFinalReviewPacketV0.model_fields)
    assert len(payload) == PACKET_CANONICAL_BYTES
    assert packet.packet_sha256 == PACKET_SHA256
    assert packet.candidate_sha256 == EXPECTED_CANDIDATE_SHA256
    assert packet.artifact_set_sha256 == EXPECTED_ARTIFACT_SET_SHA256
    assert packet.test_report_sha256 == EXPECTED_TEST_REPORT_SHA256
    assert packet.execution_vector_sha256 == EXPECTED_EXECUTION_VECTOR_SHA256
    assert packet.policy_sha256 == EXPECTED_POLICY_SHA256
    assert packet.policy_evaluation_sha256 == EXPECTED_EVALUATION_SHA256
    assert packet.readiness_sha256 == EXPECTED_READINESS_SHA256
    for path in (controlled_root, controlled_api, controlled_pack, final_cwd):
        assert str(path).encode() not in payload
    assert before == after
