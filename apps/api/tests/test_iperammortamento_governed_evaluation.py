from __future__ import annotations

import ast
import hashlib
import hmac
import importlib.util
import inspect
import io
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import test_governed_evaluation_hashes as governed_hash_tests
import test_iperammortamento_governed_registry as registry_tests
import test_iperammortamento_governed_registry_runtime as pr49_tests
import test_iperammortamento_publication_approval as approval_tests
import test_iperammortamento_publication_release as release_tests
from governed_evaluation_builders import (
    anchors,
    authentic_resolution,
    build_evidence_snapshot,
    eligible_evidence_snapshot,
    proof_from_authorized,
    wrapper,
)
from pydantic import ValidationError

import app.models.governed_evaluation as governed_models
import app.rule_packs.governed_evaluation as core
import app.rule_packs.governed_evaluation_hashes as core_hashes
import app.rule_packs.iperammortamento_governed_evaluation as boundary
import app.rule_packs.iperammortamento_governed_evaluation_cli as cli
from app.models.governed_evaluation import (
    EvidenceCompletenessReasonCode,
    EvidenceCompletenessState,
    EvidenceCompletenessV1,
    EvidenceExclusionReasonCode,
    EvidenceProvenanceV1,
    EvidenceVerificationV1,
    ExcludedEvidenceV1,
    GovernedEvaluationOutcomeV1,
    GovernedEvaluationSnapshotV1,
    GovernedEvaluationStatus,
    GovernedEvidenceItemV1,
    RuleEvidenceCompletenessV1,
    VerificationStatus,
    authoritative_evidence_completeness,
)
from app.models.rules import (
    BooleanValue,
    EvidenceRef,
    ExtractionMethod,
    Fact,
    FactSet,
    Observation,
    ReasonCode,
    RuleEvaluationStage,
    RuleResult,
    RuleState,
)
from app.rule_packs.governed_evaluation import evaluate_governed_resolved_pack
from app.rule_packs.governed_evaluation_hashes import (
    governed_evaluated_fact_set_sha256,
    governed_evaluation_snapshot_record_sha256,
)
from app.rule_packs.iperammortamento_governed_evaluation import (
    IperammortamentoGovernedEvaluationInputV1,
    IperammortamentoGovernedEvaluationOutcomeV1,
    IperammortamentoGovernedEvaluationReasonCode,
    IperammortamentoGovernedEvaluationStatus,
    evaluate_iperammortamento_governed_snapshot,
)
from app.rule_packs.iperammortamento_governed_registry_runtime import (
    IperammortamentoAuthorizedResolutionOutcomeV1,
)

STDOUT_SHA256_GOLDEN = "6d947d8ed80a57ac5b03ca6f507e98a8668fabba25fcb49766ea15c9b402945f"
UPSTREAM_STDOUT_SHA256_GOLDENS = {
    "PR46 approval": "41d09d727029c3ccd41892e89d01693fb3666aefb546632e6833dcf34ccaad46",
    "PR47 release": "1b78171dd1049b66d260c1431e404cc6f8de003b6c9d1f2b40f841bc81221c35",
    "PR48 registry": "076012599e7fa9549ad36eca44a7e24370185b5936b66ad3d28c32592ece6cea",
    "PR49 activation": "6ab3bf2a7e8800e7df1e12eef58a17d313e719a026621e5f2d66539e88a62dbc",
    "PR49 NOT_FOUND": "f86d3689b0582b6942760297f6ea8f32fb130c301754c17611ba3073c870cf37",
    "PR49 RESOLVED": "ecae3c8dfb38566a0153b26587826566cccbf3cbfb0bddbba95d1c9c448d276d",
    "PR50 evaluation": STDOUT_SHA256_GOLDEN,
}


@dataclass(frozen=True)
class _DigestGuard:
    phase: str
    file: str
    function: str
    ordinal: int
    guard_name: str
    digest_kind: str
    failure: str
    core_count: int = 1
    rule_count: int = 17
    aggregate_count: int = 1


def _guard_group(
    phase: str,
    file: str,
    function: str,
    failure: str,
    guards: tuple[tuple[str, str], ...],
) -> tuple[_DigestGuard, ...]:
    return tuple(
        _DigestGuard(
            phase=phase,
            file=file,
            function=function,
            ordinal=ordinal,
            guard_name=guard_name,
            digest_kind=digest_kind,
            failure=failure,
        )
        for ordinal, (guard_name, digest_kind) in enumerate(guards, start=1)
    )


DIGEST_GUARD_MAP = (
    *_guard_group(
        "evidence-input",
        "models/governed_evaluation.py",
        "validate_hash",
        "INPUT_EVIDENCE_SNAPSHOT_INCOHERENT|SNAPSHOT_BUILD_FAILED|CORE_OUTCOME_INCOHERENT",
        (("evidence_snapshot_record_integrity", "evidence_snapshot_sha256"),),
    ),
    *_guard_group(
        "snapshot-validation",
        "models/governed_evaluation.py",
        "validate_snapshot",
        "SNAPSHOT_BUILD_FAILED|CORE_OUTCOME_INCOHERENT",
        (
            ("proof_registry_binding", "registry_sha256"),
            ("proof_registry_entry_binding", "registry_entry_sha256"),
            ("pack_release_binding", "release_sha256"),
            ("pack_catalog_binding", "executable_catalog_sha256"),
            ("pack_executable_binding", "executable_rule_pack_sha256"),
            ("context_evaluation_binding", "evaluation_content_id"),
            ("evaluation_content_identity", "evaluation_content_id"),
            ("embedded_evidence_snapshot_binding", "evidence_snapshot_sha256"),
            ("presented_fact_set_integrity", "evaluated_fact_set_sha256"),
            ("evaluated_rule_identity", "executable_rule_sha256"),
            ("rule_result_evaluation_binding", "evaluation_content_id"),
            ("aggregate_evaluation_binding", "evaluation_content_id"),
            ("authoritative_fact_set_binding", "evaluated_fact_set_sha256"),
            ("final_snapshot_integrity", "governed_evaluation_snapshot_sha256"),
        ),
    ),
    *_guard_group(
        "rule-result-oracle",
        "models/governed_evaluation.py",
        "authoritative_rule_result_matches",
        "RULE_RESULT_INCOHERENT|SNAPSHOT_BUILD_FAILED|CORE_OUTCOME_INCOHERENT",
        (("oracle_evaluation_binding", "evaluation_content_id"),),
    ),
    *_guard_group(
        "snapshot-build",
        "rule_packs/governed_evaluation.py",
        "evaluate_governed_resolved_pack",
        "SNAPSHOT_BUILD_FAILED",
        (("built_snapshot_integrity", "governed_evaluation_snapshot_sha256"),),
    ),
    *_guard_group(
        "evidence-projection",
        "rule_packs/governed_evaluation.py",
        "project_governed_evidence",
        "INPUT_EVIDENCE_SNAPSHOT_INCOHERENT|ValueError",
        (("public_projection_evidence_integrity", "evidence_snapshot_sha256"),),
    ),
    *_guard_group(
        "pack-binding",
        "rule_packs/governed_evaluation.py",
        "_pack_binding_matches",
        "PACK_BINDING_MISMATCH",
        (
            ("core_registry_binding", "registry_sha256"),
            ("core_registry_entry_binding", "registry_entry_sha256"),
            ("core_release_binding", "release_sha256"),
            ("core_catalog_binding", "executable_catalog_sha256"),
            ("core_executable_pack_binding", "executable_rule_pack_sha256"),
        ),
    ),
    *_guard_group(
        "aggregate-oracle",
        "rule_packs/governed_evaluation.py",
        "_aggregate_matches_expected",
        "AGGREGATE_MISMATCH",
        (("aggregate_oracle_evaluation_binding", "evaluation_content_id"),),
    ),
    *_guard_group(
        "boundary-presented-anchor",
        "rule_packs/iperammortamento_governed_evaluation.py",
        "evaluate_iperammortamento_governed_snapshot",
        "PRESENTED_ANCHOR_INVALID|RESOLUTION_NOT_AUTHORIZED",
        (
            ("presented_activation_record_anchor", "activation_record_sha256"),
            ("presented_activated_registry_anchor", "registry_sha256"),
            ("presented_activated_entry_anchor", "registry_entry_sha256"),
            ("presented_resolution_record_anchor", "resolution_record_sha256"),
            ("presented_release_anchor", "release_sha256"),
            ("presented_catalog_anchor", "executable_catalog_sha256"),
            ("presented_executable_pack_anchor", "executable_rule_pack_sha256"),
            ("authorized_activation_record_binding", "activation_record_sha256"),
            ("authorized_registry_binding", "registry_sha256"),
            ("authorized_registry_entry_binding", "registry_entry_sha256"),
            ("authorized_resolution_record_binding", "resolution_record_sha256"),
            ("authorized_release_binding", "release_sha256"),
            ("authorized_catalog_binding", "executable_catalog_sha256"),
            ("authorized_executable_pack_binding", "executable_rule_pack_sha256"),
        ),
    ),
    *_guard_group(
        "boundary-post-core",
        "rule_packs/iperammortamento_governed_evaluation.py",
        "_snapshot_matches",
        "CORE_OUTCOME_INCOHERENT",
        (
            ("returned_evidence_snapshot_binding", "evidence_snapshot_sha256"),
            ("returned_activation_record_binding", "activation_record_sha256"),
            ("returned_registry_binding", "registry_sha256"),
            ("returned_registry_entry_binding", "registry_entry_sha256"),
            ("returned_resolution_record_binding", "resolution_record_sha256"),
            ("returned_release_binding", "release_sha256"),
            ("returned_catalog_binding", "executable_catalog_sha256"),
            ("returned_executable_pack_binding", "executable_rule_pack_sha256"),
        ),
    ),
)


def _production_sources() -> dict[str, Path]:
    app_root = Path(governed_models.__file__).resolve().parents[1]
    paths = (
        Path(governed_models.__file__).resolve(),
        Path(core.__file__).resolve(),
        Path(core_hashes.__file__).resolve(),
        Path(boundary.__file__).resolve(),
        Path(cli.__file__).resolve(),
    )
    return {path.relative_to(app_root).as_posix(): path for path in paths}


def _static_compare_digest_sites() -> tuple[dict[tuple[str, str, int], int], dict[Path, ast.AST]]:
    sites: dict[tuple[str, str, int], int] = {}
    trees: dict[Path, ast.AST] = {}
    for file, path in _production_sources().items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        trees[path] = tree
        functions = (
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        )
        for function in functions:
            calls = sorted(
                (
                    node
                    for node in ast.walk(function)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "hmac"
                    and node.func.attr == "compare_digest"
                ),
                key=lambda node: (node.lineno, node.col_offset),
            )
            for ordinal, call in enumerate(calls, start=1):
                sites[(file, function.name, ordinal)] = call.lineno
    return sites, trees


def _contains_authoritative_digest_name(node: ast.AST) -> bool:
    names = {
        value
        for item in ast.walk(node)
        if isinstance(item, (ast.Name, ast.Attribute))
        for value in (item.id if isinstance(item, ast.Name) else item.attr,)
    }
    return any(
        name == "digest"
        or "sha256" in name
        or "fingerprint" in name
        or name in {"evaluation_id", "content_id", "content_digest"}
        for name in names
    )


class _Input:
    def __init__(self, payload: bytes):
        self.buffer = io.BytesIO(payload)


class _Output:
    def __init__(self, *, short=False, fail_write=False, fail_flush=False):
        self.payload = b""
        self.calls = 0
        self.flush_calls = 0
        self.short = short
        self.fail_write = fail_write
        self.fail_flush = fail_flush

    def write(self, payload: bytes) -> int:
        self.calls += 1
        if self.fail_write:
            raise OSError("write failed")
        if self.short:
            self.payload += payload[:-1]
            return len(payload) - 1
        self.payload += payload
        return len(payload)

    def flush(self) -> None:
        self.flush_calls += 1
        if self.fail_flush:
            raise OSError("flush failed")


class _Stdout:
    def __init__(self, output: _Output):
        self.buffer = output


def _args(**changes) -> tuple[str, ...]:
    values = anchors()
    values.update(changes)
    mapping = {
        "--expected-activation-record-sha256": "expected_activation_record_sha256",
        "--expected-activated-registry-sha256": "expected_activated_registry_sha256",
        "--expected-activated-registry-entry-sha256": ("expected_activated_registry_entry_sha256"),
        "--expected-resolution-record-sha256": "expected_resolution_record_sha256",
        "--expected-release-sha256": "expected_release_sha256",
        "--expected-executable-catalog-sha256": "expected_executable_catalog_sha256",
        "--expected-executable-rule-pack-sha256": ("expected_executable_rule_pack_sha256"),
    }
    return tuple(part for flag, key in mapping.items() for part in (flag, values[key]))


def _stdin_payload(value=None) -> bytes:
    supplied = wrapper() if value is None else value
    return json.dumps(
        supplied.model_dump(mode="json", warnings="error"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _evidence_variant(kind):
    snapshot = eligible_evidence_snapshot()
    item = next(
        value
        for value in snapshot.evidence_items
        if value.fact_assertion.fact_path == "investment.asset_is_new"
    )
    remaining = tuple(value for value in snapshot.evidence_items if value is not item)
    if kind == "missing":
        return build_evidence_snapshot(remaining)
    if kind in {"future_observed", "future_verified", "temporal_boundary"}:
        resolution = authentic_resolution()
        assert resolution.resolution_record is not None
        as_of = resolution.resolution_record.as_of
        observed_at = as_of
        verified_at = as_of
        if kind == "future_observed":
            observed_at = as_of + timedelta(seconds=1)
            verified_at = observed_at
        elif kind == "future_verified":
            verified_at = as_of + timedelta(seconds=1)
        replacement = GovernedEvidenceItemV1(
            **item.model_dump(mode="python", exclude={"provenance", "verification"}),
            provenance=item.provenance.model_copy(update={"observed_at": observed_at}),
            verification=item.verification.model_copy(update={"verified_at": verified_at}),
        )
        return build_evidence_snapshot((*remaining, replacement))
    if kind in {"pending", "rejected", "expired"}:
        status = {
            "pending": VerificationStatus.PENDING,
            "rejected": VerificationStatus.REJECTED,
            "expired": VerificationStatus.VERIFIED,
        }[kind]
        component = EvidenceVerificationV1(
            verification_status=status,
            verified_at=item.verification.verified_at if kind == "expired" else None,
            valid_from=item.verification.valid_from,
            valid_until=(datetime(2026, 8, 20, tzinfo=UTC) if kind == "expired" else None),
        )
        replacement = GovernedEvidenceItemV1(
            **item.model_dump(mode="python", exclude={"verification"}),
            verification=component,
        )
    elif kind == "unqualified":
        component = EvidenceProvenanceV1(
            extraction_method=ExtractionMethod.DOCUMENT_EXTRACTED,
            observed_at=item.provenance.observed_at,
            observation_version=item.provenance.observation_version,
        )
        replacement = GovernedEvidenceItemV1(
            **item.model_dump(mode="python", exclude={"provenance"}),
            provenance=component,
        )
    else:
        replacement = item
        conflict = GovernedEvidenceItemV1(
            evidence_id="EV.CLI.CONFLICT",
            fact_assertion=item.fact_assertion.model_copy(
                update={"value": BooleanValue(type="boolean", value=False)}
            ),
            source=item.source,
            provenance=item.provenance,
            verification=item.verification,
        )
        return build_evidence_snapshot((*snapshot.evidence_items, conflict))
    return build_evidence_snapshot((*remaining, replacement))


def _coordinated_hostile_snapshot(
    base: GovernedEvaluationSnapshotV1,
    *,
    facts: FactSet | None = None,
    exclusions: tuple[ExcludedEvidenceV1, ...] | None = None,
) -> GovernedEvaluationSnapshotV1:
    presented_facts = base.evaluated_fact_set if facts is None else facts
    presented_exclusions = base.excluded_evidence if exclusions is None else exclusions
    entries = base.resolution_proof.executable_rule_pack.entries
    context = base.context.rule_engine_context
    results = tuple(core.evaluate_rule(entry.rule, presented_facts, context) for entry in entries)
    aggregate = core.aggregate_results(results, context)
    completeness = authoritative_evidence_completeness(entries, results, presented_exclusions)
    values = {
        name: getattr(base, name)
        for name in GovernedEvaluationSnapshotV1.model_fields
        if name != "governed_evaluation_snapshot_sha256"
    }
    values.update(
        evaluated_fact_set=presented_facts,
        evaluated_fact_set_sha256=governed_evaluated_fact_set_sha256(presented_facts),
        excluded_evidence=presented_exclusions,
        rule_results=results,
        aggregate_result=aggregate,
        legal_eligibility=aggregate.aggregate_state,
        evidence_completeness=completeness,
    )
    digest = governed_evaluation_snapshot_record_sha256(**values)
    return GovernedEvaluationSnapshotV1.model_construct(
        **values,
        governed_evaluation_snapshot_sha256=digest,
    )


def _hostile_fact_set(base: GovernedEvaluationSnapshotV1, attack: str) -> FactSet:
    facts = list(base.evaluated_fact_set.facts)
    first = facts[0]
    observation = first.observations[0]
    if attack == "fact_added":
        facts.append(Fact(path="hostile.added", observations=(observation,)))
    elif attack == "fact_omitted":
        facts.pop(0)
    elif attack == "fact_value":
        replacement = observation.model_copy(
            update={"value": BooleanValue(type="boolean", value=False)}
        )
        facts[0] = Fact(path=first.path, observations=(replacement, *first.observations[1:]))
    elif attack == "evidence_binding":
        reference = observation.evidence.model_copy(update={"evidence_id": "EV.HOSTILE.BINDING"})
        replacement = observation.model_copy(update={"evidence": reference})
        facts[0] = Fact(path=first.path, observations=(replacement, *first.observations[1:]))
    elif attack == "conflict_set":
        reference = EvidenceRef(
            **observation.evidence.model_dump(mode="python", exclude={"evidence_id"}),
            evidence_id="EV.HOSTILE.CONFLICT",
        )
        conflict = Observation(
            value=BooleanValue(type="boolean", value=not observation.value.value),
            evidence=reference,
            observed_at=observation.observed_at,
            effective_date=observation.effective_date,
            observation_version=observation.observation_version,
        )
        facts[0] = Fact(path=first.path, observations=(observation, conflict))
    return FactSet(facts=tuple(facts))


def _smoke_fact_set_oracle(evidence, as_of) -> FactSet:
    facts: dict[str, list[Observation]] = {}
    for item in evidence.evidence_items:
        verification = item.verification
        assertion = item.fact_assertion
        assert verification.verification_status is VerificationStatus.VERIFIED
        assert item.provenance.observed_at <= as_of
        assert verification.verified_at is not None
        assert verification.verified_at <= as_of
        assert verification.valid_from is None or verification.valid_from <= as_of
        assert verification.valid_until is None or as_of < verification.valid_until
        assert assertion.effective_from is None or assertion.effective_from <= as_of
        assert assertion.effective_to is None or as_of < assertion.effective_to
        source = item.source
        reference = EvidenceRef(
            evidence_id=item.evidence_id,
            source_id=source.source_id,
            source_type=source.source_type,
            document_id=source.document_id,
            document_version=source.document_version,
            page=source.page,
            locator=source.locator,
            extraction_method=item.provenance.extraction_method,
        )
        facts.setdefault(assertion.fact_path, []).append(
            Observation(
                value=assertion.value,
                evidence=reference,
                observed_at=item.provenance.observed_at,
                effective_date=(
                    None if assertion.effective_from is None else assertion.effective_from.date()
                ),
                observation_version=item.provenance.observation_version,
            )
        )
    return FactSet(
        facts=tuple(
            Fact(
                path=path,
                observations=tuple(sorted(values, key=lambda value: value.evidence.evidence_id)),
            )
            for path, values in sorted(facts.items())
        )
    )


def _smoke_completeness_oracle(entries, results) -> EvidenceCompletenessV1:
    assessments: list[RuleEvidenceCompletenessV1] = []
    for entry, result in zip(entries, results, strict=True):
        if result.state is RuleState.NOT_APPLICABLE:
            reason = (
                EvidenceCompletenessReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
                if result.reason_code is ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
                else EvidenceCompletenessReasonCode.RULE_NOT_APPLICABLE
            )
            state = EvidenceCompletenessState.NOT_REQUIRED
            reasons = (reason,)
        else:
            assert result.state in {RuleState.PASS, RuleState.FAIL}
            assert result.evaluation_stage is RuleEvaluationStage.REQUIREMENT
            state = EvidenceCompletenessState.COMPLETE
            reasons = ()
        assessments.append(
            RuleEvidenceCompletenessV1(
                rule_id=entry.rule_id,
                rule_version=entry.rule_version,
                state=state,
                reason_codes=reasons,
                evidence_ids=result.used_evidence_ids,
            )
        )
    return EvidenceCompletenessV1(
        overall_state=EvidenceCompletenessState.COMPLETE,
        rule_assessments=tuple(assessments),
    )


def test_boundary_nominal_binds_all_pr49_anchors_and_calls_core_once(monkeypatch) -> None:
    real = boundary.evaluate_governed_resolved_pack
    calls = 0

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", counted)
    outcome = evaluate_iperammortamento_governed_snapshot(wrapper(), **anchors())
    assert calls == 1
    assert outcome.status is IperammortamentoGovernedEvaluationStatus.COMPLETED
    assert outcome.snapshot is not None
    proof = outcome.snapshot.resolution_proof
    expected = anchors()
    assert proof.activation_record_sha256 == expected["expected_activation_record_sha256"]
    assert proof.registry_sha256 == expected["expected_activated_registry_sha256"]
    assert proof.registry_entry_sha256 == expected["expected_activated_registry_entry_sha256"]
    assert (
        proof.resolution_record.resolution_sha256 == expected["expected_resolution_record_sha256"]
    )
    assert proof.executable_rule_pack.release_sha256 == expected["expected_release_sha256"]
    assert (
        proof.executable_rule_pack.executable_catalog_sha256
        == expected["expected_executable_catalog_sha256"]
    )
    assert (
        proof.executable_rule_pack.executable_rule_pack_sha256
        == expected["expected_executable_rule_pack_sha256"]
    )


@pytest.mark.parametrize("field", tuple(anchors()))
def test_each_presented_anchor_is_individually_checked(field) -> None:
    changed = anchors()
    changed[field] = "0" * 64
    outcome = evaluate_iperammortamento_governed_snapshot(wrapper(), **changed)
    assert outcome.status is IperammortamentoGovernedEvaluationStatus.BLOCKED
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID
    )


@pytest.mark.parametrize(
    ("field", "digest_kind", "guard", "expected"),
    [
        (
            "expected_activation_record_sha256",
            "activation_record",
            "presented_to_deliberated",
            boundary.EXPECTED_ACTIVATION_RECORD_SHA256,
        ),
        (
            "expected_activated_registry_sha256",
            "activated_registry",
            "presented_to_deliberated",
            boundary.EXPECTED_ACTIVATED_REGISTRY_SHA256,
        ),
        (
            "expected_activated_registry_entry_sha256",
            "activated_registry_entry",
            "presented_to_deliberated",
            boundary.EXPECTED_ACTIVATED_ENTRY_SHA256,
        ),
        (
            "expected_resolution_record_sha256",
            "resolution_record",
            "presented_to_deliberated",
            boundary.EXPECTED_RESOLUTION_RECORD_SHA256,
        ),
        (
            "expected_release_sha256",
            "release",
            "presented_to_deliberated",
            boundary.EXPECTED_RELEASE_SHA256,
        ),
        (
            "expected_executable_catalog_sha256",
            "executable_catalog",
            "presented_to_deliberated",
            boundary.EXPECTED_EXECUTABLE_CATALOG_SHA256,
        ),
        (
            "expected_executable_rule_pack_sha256",
            "executable_rule_pack",
            "presented_to_deliberated",
            boundary.EXPECTED_EXECUTABLE_RULE_PACK_SHA256,
        ),
    ],
    ids=lambda value: str(value),
)
def test_presented_digest_guard_map_uses_real_compare_digest_and_is_pre_core(
    field, digest_kind, guard, expected, monkeypatch
) -> None:
    original_compare = hmac.compare_digest
    observed: list[tuple[object, object]] = []

    def observe(actual, wanted):
        observed.append((actual, wanted))
        return original_compare(actual, wanted)

    counts = {"core": 0, "rule": 0, "aggregate": 0}

    def forbidden_core(*args, **kwargs):
        counts["core"] += 1
        raise AssertionError("core must not run for a rejected presented anchor")

    def forbidden_rule(*args, **kwargs):
        counts["rule"] += 1
        raise AssertionError("rule engine must not run")

    def forbidden_aggregate(*args, **kwargs):
        counts["aggregate"] += 1
        raise AssertionError("aggregation must not run")

    monkeypatch.setattr(boundary.hmac, "compare_digest", observe)
    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", forbidden_core)
    monkeypatch.setattr(core, "evaluate_rule", forbidden_rule)
    monkeypatch.setattr(core, "aggregate_results", forbidden_aggregate)
    changed = anchors()
    changed[field] = "0" * 64
    outcome = evaluate_iperammortamento_governed_snapshot(wrapper(), **changed)
    assert ("0" * 64, expected) in observed, ("boundary", guard, digest_kind)
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.PRESENTED_ANCHOR_INVALID
    )
    assert counts == {"core": 0, "rule": 0, "aggregate": 0}
    classification = next(
        item
        for item in DIGEST_GUARD_MAP
        if item.phase == "boundary-presented-anchor"
        and item.ordinal == tuple(anchors()).index(field) + 1
    )
    assert classification.failure.startswith("PRESENTED_ANCHOR_INVALID")
    assert classification.guard_name.startswith("presented_")
    assert all((classification.phase, classification.file, guard, digest_kind))


def test_digest_guard_map_is_statically_exhaustive_and_forbids_ordinary_comparison() -> None:
    sites, trees = _static_compare_digest_sites()
    classified = {(item.file, item.function, item.ordinal): item for item in DIGEST_GUARD_MAP}
    assert len(classified) == len(DIGEST_GUARD_MAP)
    assert set(sites) == set(classified)
    assert all(
        (
            item.phase,
            item.file,
            item.function,
            item.guard_name,
            item.digest_kind,
            item.failure,
        )
        and (item.core_count, item.rule_count, item.aggregate_count) == (1, 17, 1)
        for item in classified.values()
    )

    ordinary_digest_comparisons: list[tuple[str, str]] = []
    source_by_path = {path: file for file, path in _production_sources().items()}
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare) or not any(
                isinstance(operator, (ast.Eq, ast.NotEq)) for operator in node.ops
            ):
                continue
            operands = (node.left, *node.comparators)
            if any(_contains_authoritative_digest_name(operand) for operand in operands):
                ordinary_digest_comparisons.append((source_by_path[path], ast.unparse(node)))
    assert ordinary_digest_comparisons == []


def test_nominal_digest_guard_map_observes_embedded_chain_and_exact_counts(monkeypatch) -> None:
    original_compare = hmac.compare_digest
    sites, _ = _static_compare_digest_sites()
    paths = _production_sources()
    classified = {(item.file, item.function, item.ordinal): item for item in DIGEST_GUARD_MAP}
    classification_by_location = {
        (paths[file], line): classified[(file, function, ordinal)]
        for (file, function, ordinal), line in sites.items()
    }
    observed: list[tuple[_DigestGuard, object, object]] = []

    def observe(actual, expected):
        frame = inspect.currentframe()
        assert frame is not None and frame.f_back is not None
        caller = frame.f_back
        site = (Path(caller.f_code.co_filename).resolve(), caller.f_lineno)
        if site in classification_by_location:
            observed.append((classification_by_location[site], actual, expected))
        return original_compare(actual, expected)

    counts = {"core": 0, "rule": 0, "aggregate": 0}
    real_core = boundary.evaluate_governed_resolved_pack
    real_rule = core.evaluate_rule
    real_aggregate = core.aggregate_results

    def counted_core(*args, **kwargs):
        counts["core"] += 1
        return real_core(*args, **kwargs)

    def counted_rule(*args, **kwargs):
        counts["rule"] += 1
        return real_rule(*args, **kwargs)

    def counted_aggregate(*args, **kwargs):
        counts["aggregate"] += 1
        return real_aggregate(*args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(boundary.hmac, "compare_digest", observe)
        context.setattr(boundary, "evaluate_governed_resolved_pack", counted_core)
        context.setattr(core, "evaluate_rule", counted_rule)
        context.setattr(core, "aggregate_results", counted_aggregate)
        outcome = evaluate_iperammortamento_governed_snapshot(wrapper(), **anchors())
    assert outcome.status is IperammortamentoGovernedEvaluationStatus.COMPLETED
    assert counts == {"core": 1, "rule": 17, "aggregate": 1}
    observed_classifications = {item for item, _, _ in observed}
    assert observed_classifications == set(DIGEST_GUARD_MAP)
    assert all(
        (item.core_count, item.rule_count, item.aggregate_count)
        == (counts["core"], counts["rule"], counts["aggregate"])
        for item in observed_classifications
    )
    observed_pairs = [(actual, expected) for _, actual, expected in observed]
    assert all((digest, digest) in observed_pairs for digest in anchors().values())
    assert all(
        item.digest_kind == "evaluation_content_id"
        and isinstance(actual, str)
        and isinstance(expected, str)
        and actual.startswith("GEV1:")
        and expected.startswith("GEV1:")
        or (
            item.digest_kind != "evaluation_content_id"
            and isinstance(actual, str)
            and isinstance(expected, str)
            and len(actual) == len(expected) == 64
        )
        for item, actual, expected in observed
    )
    assert hmac.compare_digest is original_compare


def test_resolution_not_resolved_is_distinct() -> None:
    _, _, _, source = pr49_tests.governed_runtime_chain.__wrapped__()
    activation = pr49_tests._activate(source)
    not_found = pr49_tests._resolve(activation, "2026-08-19T23:59:59Z")
    value = IperammortamentoGovernedEvaluationInputV1(
        authorized_resolution_outcome=not_found,
        evidence_snapshot=eligible_evidence_snapshot(),
    )
    outcome = evaluate_iperammortamento_governed_snapshot(value, **anchors())
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_RESOLVED
    )


def test_integral_but_unauthorized_resolution_is_distinct() -> None:
    resolved = authentic_resolution()
    values = resolved.model_dump(mode="python")
    values["activation_record_sha256"] = "0" * 64
    hostile = IperammortamentoAuthorizedResolutionOutcomeV1(**values)
    outcome = evaluate_iperammortamento_governed_snapshot(wrapper(resolved=hostile), **anchors())
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED
    )


def test_subclass_and_model_construct_wrapper_fail_closed() -> None:
    class ForeignInput(IperammortamentoGovernedEvaluationInputV1):
        pass

    nominal = wrapper()
    foreign = ForeignInput(**nominal.model_dump(mode="python"))
    constructed = IperammortamentoGovernedEvaluationInputV1.model_construct(
        authorized_resolution_outcome=nominal.authorized_resolution_outcome,
        evidence_snapshot=object(),
    )
    for value in (foreign, constructed):
        outcome = evaluate_iperammortamento_governed_snapshot(value, **anchors())
        assert outcome.blocking_reason is (
            IperammortamentoGovernedEvaluationReasonCode.INPUT_WRAPPER_INCOHERENT
        )


def test_core_fault_blocked_and_hostile_outcome_are_distinct(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise RuntimeError("ordinary failure")

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", fail)
    fault = evaluate_iperammortamento_governed_snapshot(wrapper(), **anchors())
    assert (
        fault.blocking_reason is IperammortamentoGovernedEvaluationReasonCode.CORE_EXECUTION_FAILED
    )

    def blocked(proof, evidence):
        changed = proof.model_copy(update={"registry_sha256": "0" * 64})
        return evaluate_governed_resolved_pack(changed, evidence)

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", blocked)
    blocked_outcome = evaluate_iperammortamento_governed_snapshot(wrapper(), **anchors())
    assert blocked_outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_BLOCKED
    )
    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", lambda *args: object())
    hostile = evaluate_iperammortamento_governed_snapshot(wrapper(), **anchors())
    assert hostile.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT
    )


def test_rehashed_pydantic_valid_foreign_core_outcome_is_hostile(monkeypatch) -> None:
    original = wrapper()
    evidence = original.evidence_snapshot
    changed = eligible_evidence_snapshot()
    changed = changed.model_copy(
        update={
            "evidence_items": tuple(
                item
                for item in changed.evidence_items
                if item.fact_assertion.fact_path != "investment.asset_is_new"
            )
        }
    )
    changed = build_evidence_snapshot(changed.evidence_items)

    def foreign(proof, supplied_evidence):
        assert supplied_evidence == evidence
        return evaluate_governed_resolved_pack(proof, changed)

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", foreign)
    outcome = evaluate_iperammortamento_governed_snapshot(original, **anchors())
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT
    )


def test_boundary_rejects_reaggregated_rehashed_semantically_false_snapshot(
    monkeypatch,
) -> None:
    supplied = wrapper()
    proof = boundary.GovernedResolutionProofV1(
        activation_record_id=supplied.authorized_resolution_outcome.activation_record_id,
        activation_record_sha256=supplied.authorized_resolution_outcome.activation_record_sha256,
        registry_id=supplied.authorized_resolution_outcome.registry_id,
        registry_sha256=supplied.authorized_resolution_outcome.registry_sha256,
        registry_entry_id=supplied.authorized_resolution_outcome.resolution_record.registry_entry_id,
        registry_entry_sha256=(
            supplied.authorized_resolution_outcome.resolution_record.registry_entry_sha256
        ),
        resolution_record=supplied.authorized_resolution_outcome.resolution_record,
        executable_rule_pack=supplied.authorized_resolution_outcome.executable_rule_pack,
    )
    nominal = evaluate_governed_resolved_pack(proof, supplied.evidence_snapshot)
    assert nominal.snapshot is not None
    snapshot = nominal.snapshot
    index = next(
        offset
        for offset, result in enumerate(snapshot.rule_results)
        if result.state is RuleState.PASS
    )
    original = snapshot.rule_results[index]
    rule = snapshot.resolution_proof.executable_rule_pack.entries[index].rule
    values = original.model_dump(mode="python")
    values.update(
        state=RuleState.FAIL,
        reason_code=ReasonCode.PREDICATE_NOT_SATISFIED,
        message=rule.messages.fail,
    )
    hostile_result = RuleResult(**values)
    assert (
        RuleResult.model_validate_json(
            hostile_result.model_dump_json(warnings="error"), strict=True
        )
        == hostile_result
    )
    results = list(snapshot.rule_results)
    results[index] = hostile_result
    results = tuple(results)
    aggregate = core.aggregate_results(results, snapshot.context.rule_engine_context)
    snapshot_values = {
        field: getattr(snapshot, field)
        for field in GovernedEvaluationSnapshotV1.model_fields
        if field != "governed_evaluation_snapshot_sha256"
    }
    snapshot_values.update(
        rule_results=results,
        aggregate_result=aggregate,
        legal_eligibility=aggregate.aggregate_state,
    )
    digest = governed_evaluation_snapshot_record_sha256(**snapshot_values)
    hostile_snapshot = GovernedEvaluationSnapshotV1.model_construct(
        **snapshot_values,
        governed_evaluation_snapshot_sha256=digest,
    )
    hostile_outcome = GovernedEvaluationOutcomeV1.model_construct(
        schema_version="afos.governed-evaluation-outcome/v1",
        status=GovernedEvaluationStatus.COMPLETED,
        snapshot=hostile_snapshot,
        blocking_findings=(),
    )
    calls = 0

    def hostile_core(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile_outcome

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", hostile_core)
    outcome = evaluate_iperammortamento_governed_snapshot(supplied, **anchors())
    assert calls == 1
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT
    )


@pytest.mark.parametrize("attack", ["omission", "duplication", "reordering", "additional"])
def test_boundary_rejects_hostile_rule_result_cardinality_and_order(attack, monkeypatch) -> None:
    supplied = wrapper()
    nominal_boundary = evaluate_iperammortamento_governed_snapshot(supplied, **anchors())
    assert nominal_boundary.snapshot is not None
    snapshot = nominal_boundary.snapshot
    results = snapshot.rule_results
    if attack == "omission":
        changed = results[:-1]
    elif attack == "duplication":
        changed = (*results, results[-1])
    elif attack == "reordering":
        changed = tuple(reversed(results))
    else:
        values = results[-1].model_dump(mode="python")
        values["rule_id"] = "HOSTILE.ADDITIONAL.RULE"
        changed = (*results, RuleResult(**values))
    snapshot_values = {
        field: getattr(snapshot, field)
        for field in GovernedEvaluationSnapshotV1.model_fields
        if field != "governed_evaluation_snapshot_sha256"
    }
    snapshot_values["rule_results"] = changed
    digest = governed_evaluation_snapshot_record_sha256(**snapshot_values)
    hostile_snapshot = GovernedEvaluationSnapshotV1.model_construct(
        **snapshot_values,
        governed_evaluation_snapshot_sha256=digest,
    )
    hostile_outcome = GovernedEvaluationOutcomeV1.model_construct(
        schema_version="afos.governed-evaluation-outcome/v1",
        status=GovernedEvaluationStatus.COMPLETED,
        snapshot=hostile_snapshot,
        blocking_findings=(),
    )
    monkeypatch.setattr(
        boundary,
        "evaluate_governed_resolved_pack",
        lambda *args, **kwargs: hostile_outcome,
    )
    outcome = evaluate_iperammortamento_governed_snapshot(supplied, **anchors())
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT
    )


@pytest.mark.parametrize(
    "attack",
    [
        "empty_foreign",
        "evidence_a_fact_b",
        "excluded_omitted",
        "excluded_added",
        "excluded_reason",
        "excluded_order",
        "fact_added",
        "fact_omitted",
        "fact_value",
        "evidence_binding",
        "conflict_set",
    ],
)
def test_boundary_rejects_coordinated_rehashed_evidence_projection_attack(
    attack, monkeypatch
) -> None:
    if attack == "empty_foreign":
        base = evaluate_governed_resolved_pack(
            proof_from_authorized(), build_evidence_snapshot(())
        ).snapshot
        foreign = evaluate_governed_resolved_pack(
            proof_from_authorized(), eligible_evidence_snapshot()
        ).snapshot
        assert base is not None and foreign is not None
        hostile = _coordinated_hostile_snapshot(base, facts=foreign.evaluated_fact_set)
    elif attack == "evidence_a_fact_b":
        base = evaluate_governed_resolved_pack(
            proof_from_authorized(), eligible_evidence_snapshot()
        ).snapshot
        foreign = evaluate_governed_resolved_pack(
            proof_from_authorized(), _evidence_variant("conflict")
        ).snapshot
        assert base is not None and foreign is not None
        hostile = _coordinated_hostile_snapshot(base, facts=foreign.evaluated_fact_set)
    elif attack.startswith("excluded_"):
        base = evaluate_governed_resolved_pack(
            proof_from_authorized(), _evidence_variant("pending")
        ).snapshot
        assert base is not None and base.excluded_evidence
        current = base.excluded_evidence[0]
        extra = ExcludedEvidenceV1(
            evidence_id="EV.HOSTILE.EXCLUDED",
            fact_path="aaa.hostile",
            reason_codes=(EvidenceExclusionReasonCode.VERIFICATION_PENDING,),
        )
        if attack == "excluded_omitted":
            exclusions = ()
        elif attack == "excluded_added":
            exclusions = tuple(
                sorted(
                    (*base.excluded_evidence, extra),
                    key=lambda item: (item.fact_path, item.evidence_id),
                )
            )
        elif attack == "excluded_reason":
            replacement = ExcludedEvidenceV1(
                evidence_id=current.evidence_id,
                fact_path=current.fact_path,
                reason_codes=(EvidenceExclusionReasonCode.VERIFICATION_REJECTED,),
            )
            exclusions = (replacement, *base.excluded_evidence[1:])
        else:
            exclusions = (current, extra)
        hostile = _coordinated_hostile_snapshot(base, exclusions=exclusions)
    else:
        base = evaluate_governed_resolved_pack(
            proof_from_authorized(), eligible_evidence_snapshot()
        ).snapshot
        assert base is not None
        hostile = _coordinated_hostile_snapshot(base, facts=_hostile_fact_set(base, attack))
    assert type(hostile) is GovernedEvaluationSnapshotV1
    with pytest.raises(
        ValidationError,
        match="evidence projection binding mismatch|excluded evidence must",
    ):
        GovernedEvaluationSnapshotV1.model_validate_json(
            hostile.model_dump_json(warnings="error"), strict=True
        )
    hostile_outcome = GovernedEvaluationOutcomeV1.model_construct(
        status=GovernedEvaluationStatus.COMPLETED,
        snapshot=hostile,
        blocking_findings=(),
    )
    calls = 0

    def hostile_core(*args, **kwargs):
        nonlocal calls
        calls += 1
        return hostile_outcome

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", hostile_core)
    outcome = evaluate_iperammortamento_governed_snapshot(
        wrapper(evidence=base.evidence_snapshot), **anchors()
    )
    assert calls == 1
    assert outcome.status is IperammortamentoGovernedEvaluationStatus.BLOCKED
    assert outcome.blocking_reason is (
        IperammortamentoGovernedEvaluationReasonCode.CORE_OUTCOME_INCOHERENT
    )


@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit, MemoryError])
def test_boundary_propagates_control_exceptions(monkeypatch, error) -> None:
    calls = 0

    def fail(*args, **kwargs):
        nonlocal calls
        calls += 1
        raise error

    monkeypatch.setattr(boundary, "evaluate_governed_resolved_pack", fail)
    with pytest.raises(error):
        evaluate_iperammortamento_governed_snapshot(wrapper(), **anchors())
    assert calls == 1


def test_cli_nominal_has_literal_stdout_golden_and_measured_headroom(
    monkeypatch, capsysbinary
) -> None:
    monkeypatch.setattr(cli.sys, "stdin", _Input(_stdin_payload()))
    assert cli.main(_args()) == 0
    captured = capsysbinary.readouterr()
    assert captured.err == b""
    assert hashlib.sha256(captured.out).hexdigest() == STDOUT_SHA256_GOLDEN
    assert len(_stdin_payload()) < cli.MAX_STDIN_BYTES
    assert len(captured.out) < cli.MAX_STDOUT_BYTES
    parsed = IperammortamentoGovernedEvaluationOutcomeV1.model_validate_json(
        captured.out, strict=True
    )
    assert parsed.status is IperammortamentoGovernedEvaluationStatus.COMPLETED


@pytest.mark.parametrize(
    "kind", ["missing", "pending", "rejected", "expired", "unqualified", "conflict"]
)
def test_cli_evidence_outcomes_are_success_not_transport_failures(
    kind, monkeypatch, capsysbinary
) -> None:
    value = wrapper(evidence=_evidence_variant(kind))
    monkeypatch.setattr(cli.sys, "stdin", _Input(_stdin_payload(value)))
    assert cli.main(_args()) == 0
    captured = capsysbinary.readouterr()
    assert captured.err == b""
    parsed = IperammortamentoGovernedEvaluationOutcomeV1.model_validate_json(
        captured.out, strict=True
    )
    assert parsed.status is IperammortamentoGovernedEvaluationStatus.COMPLETED


@pytest.mark.parametrize(
    ("kind", "expected_exclusion_reasons"),
    [
        (
            "future_observed",
            (
                EvidenceExclusionReasonCode.EVIDENCE_OBSERVED_AFTER_AS_OF,
                EvidenceExclusionReasonCode.EVIDENCE_VERIFIED_AFTER_AS_OF,
            ),
        ),
        (
            "future_verified",
            (EvidenceExclusionReasonCode.EVIDENCE_VERIFIED_AFTER_AS_OF,),
        ),
        ("temporal_boundary", ()),
    ],
)
def test_cli_temporal_as_of_outcomes_are_completed_once(
    kind, expected_exclusion_reasons, monkeypatch, capsysbinary
) -> None:
    evidence = _evidence_variant(kind)
    value = wrapper(evidence=evidence)
    assert (
        IperammortamentoGovernedEvaluationInputV1.model_validate_json(
            _stdin_payload(value), strict=True
        )
        == value
    )
    real_boundary = cli.evaluate_iperammortamento_governed_snapshot
    boundary_calls = 0

    def counted_boundary(*args, **kwargs):
        nonlocal boundary_calls
        boundary_calls += 1
        return real_boundary(*args, **kwargs)

    output = _Output()
    monkeypatch.setattr(cli, "evaluate_iperammortamento_governed_snapshot", counted_boundary)
    monkeypatch.setattr(cli.sys, "stdin", _Input(_stdin_payload(value)))
    monkeypatch.setattr(cli.sys, "stdout", _Stdout(output))
    assert cli.main(_args()) == 0
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == b""
    assert (boundary_calls, output.calls, output.flush_calls) == (1, 1, 1)
    assert output.payload.startswith(b"{") and output.payload.endswith(b"}\n")
    assert output.payload.count(b"\n") == 1
    assert b"Traceback" not in output.payload
    parsed = IperammortamentoGovernedEvaluationOutcomeV1.model_validate_json(
        output.payload, strict=True
    )
    rebuilt = IperammortamentoGovernedEvaluationOutcomeV1.model_validate_json(
        parsed.model_dump_json(warnings="error"), strict=True
    )
    assert type(parsed) is IperammortamentoGovernedEvaluationOutcomeV1
    assert rebuilt == parsed
    assert parsed.status is IperammortamentoGovernedEvaluationStatus.COMPLETED
    assert parsed.snapshot is not None
    target = next(
        item
        for item in evidence.evidence_items
        if item.fact_assertion.fact_path == "investment.asset_is_new"
    )
    exclusions = {item.evidence_id: item for item in parsed.snapshot.excluded_evidence}
    assessment = next(
        item
        for item in parsed.snapshot.evidence_completeness.rule_assessments
        if item.rule_id.endswith("INV.001")
    )
    if expected_exclusion_reasons:
        assert exclusions[target.evidence_id].reason_codes == expected_exclusion_reasons
        assert assessment.state is EvidenceCompletenessState.INCOMPLETE
        assert assessment.reason_codes == tuple(
            EvidenceCompletenessReasonCode(reason.value) for reason in expected_exclusion_reasons
        )
    else:
        assert target.evidence_id not in exclusions
        assert assessment.state is EvidenceCompletenessState.COMPLETE
        assert assessment.reason_codes == ()


@pytest.mark.parametrize(
    "payload",
    [
        b"\xef\xbb\xbf{}",
        b'{"authorized_resolution_outcome":{},"authorized_resolution_outcome":{}}',
        b'{"x":1.0}',
        b'{"x":1e2}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b"{} trailing",
        b'{"as_of":"2026-08-20T00:00:00Z"}',
    ],
)
def test_cli_restricted_json_and_minimal_input_shape(payload, monkeypatch, capsysbinary) -> None:
    monkeypatch.setattr(cli.sys, "stdin", _Input(payload))
    assert cli.main(_args()) == 1
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (cli.STATIC_INPUT_ERROR + "\n").encode()


def test_cli_exit_taxonomy(monkeypatch, capsysbinary) -> None:
    monkeypatch.setattr(cli.sys, "stdin", _Input(_stdin_payload()))
    assert cli.main(_args(expected_release_sha256="bad")) == 1
    assert capsysbinary.readouterr().out == b""

    reason = IperammortamentoGovernedEvaluationReasonCode.RESOLUTION_NOT_AUTHORIZED
    blocked = IperammortamentoGovernedEvaluationOutcomeV1(
        status=IperammortamentoGovernedEvaluationStatus.BLOCKED,
        snapshot=None,
        blocking_reason=reason,
        message=boundary.BOUNDARY_MESSAGES[reason],
    )
    monkeypatch.setattr(cli.sys, "stdin", _Input(_stdin_payload()))
    monkeypatch.setattr(cli, "evaluate_iperammortamento_governed_snapshot", lambda *a, **k: blocked)
    assert cli.main(_args()) == 2
    captured = capsysbinary.readouterr()
    assert captured.out == b""
    assert captured.err == (cli.STATIC_BLOCKED_ERROR + "\n").encode()


def test_cli_all_exact_limits_and_plus_one(monkeypatch) -> None:
    assert len(cli._bounded_argv(_args())) == cli.MAX_ARGV_ITEMS
    with pytest.raises(cli._CliInputError):
        cli._bounded_argv((*_args(), "extra"))
    args = list(_args())
    args[1] = "x" * cli.MAX_TOKEN_CHARS
    assert cli._bounded_argv(tuple(args)) == tuple(args)
    args[1] += "x"
    with pytest.raises(cli._CliInputError):
        cli._bounded_argv(tuple(args))

    exact_stdin = b"x" * cli.MAX_STDIN_BYTES
    monkeypatch.setattr(cli.sys, "stdin", _Input(exact_stdin))
    assert len(cli._read_bounded_stdin()) == cli.MAX_STDIN_BYTES
    monkeypatch.setattr(cli.sys, "stdin", _Input(exact_stdin + b"x"))
    with pytest.raises(cli._CliInputError):
        cli._read_bounded_stdin()

    overhead = len(cli._canonical_json(""))
    assert len(cli._canonical_json("x" * (cli.MAX_STDOUT_BYTES - overhead))) == (
        cli.MAX_STDOUT_BYTES
    )
    with pytest.raises(cli._CliInputError):
        cli._canonical_json("x" * (cli.MAX_STDOUT_BYTES - overhead + 1))

    assert len(str(cli._bounded_integer("1" * cli.MAX_INTEGER_DIGITS))) == (cli.MAX_INTEGER_DIGITS)
    with pytest.raises(cli._CliInputError):
        cli._bounded_integer("1" * (cli.MAX_INTEGER_DIGITS + 1))
    depth: object = 0
    for _ in range(cli.MAX_JSON_DEPTH - 1):
        depth = [depth]
    cli._complexity(depth)
    with pytest.raises(cli._CliInputError):
        cli._complexity([depth])
    cli._complexity([0] * (cli.MAX_JSON_NODES - 1))
    with pytest.raises(cli._CliInputError):
        cli._complexity([0] * cli.MAX_JSON_NODES)


@pytest.mark.parametrize(
    ("short", "fail_write", "fail_flush"),
    [(True, False, False), (False, True, False), (False, False, True)],
)
def test_cli_output_failures_never_retry(
    monkeypatch, capsysbinary, short, fail_write, fail_flush
) -> None:
    output = _Output(short=short, fail_write=fail_write, fail_flush=fail_flush)
    monkeypatch.setattr(cli.sys, "stdin", _Input(_stdin_payload()))
    monkeypatch.setattr(cli.sys, "stdout", _Stdout(output))
    assert cli.main(_args()) == 2
    assert output.calls == 1
    assert output.flush_calls == (0 if short or fail_write else 1)
    captured = capsysbinary.readouterr()
    assert captured.err == (cli.STATIC_BLOCKED_ERROR + "\n").encode()


def _filtered_path_list(value: str | None, repository_root: Path) -> str | None:
    if value is None:
        return None
    resolved_repository_root = repository_root.resolve(strict=False)
    repository_marker = str(resolved_repository_root).casefold()
    safe_segments: list[str] = []
    for segment in value.split(os.pathsep):
        if not segment:
            continue
        raw_path = Path(segment)
        if not raw_path.is_absolute():
            continue
        resolved_path = raw_path.resolve(strict=False)
        if repository_marker in str(raw_path).casefold():
            continue
        if repository_marker in str(resolved_path).casefold():
            continue
        safe_segments.append(segment)
    return os.pathsep.join(safe_segments) or None


def test_filtered_path_list_absent_is_not_propagated(tmp_path) -> None:
    assert _filtered_path_list(None, tmp_path / "repository") is None


def test_filtered_path_list_preserves_safe_absolute_path(tmp_path) -> None:
    safe_path = tmp_path / "runtime" / "lib"
    assert _filtered_path_list(str(safe_path), tmp_path / "repository") == str(safe_path)


def test_filtered_path_list_preserves_safe_order_and_platform_separator(tmp_path) -> None:
    safe_paths = (tmp_path / "runtime-a" / "lib", tmp_path / "runtime-b" / "lib")
    value = os.pathsep.join(map(str, safe_paths))
    assert _filtered_path_list(value, tmp_path / "repository") == value
    assert _filtered_path_list(value, tmp_path / "repository").split(os.pathsep) == list(
        map(str, safe_paths)
    )


def test_filtered_path_list_excludes_repository_and_descendants(tmp_path) -> None:
    repository_root = tmp_path / "repository"
    safe_path = tmp_path / "runtime" / "lib"
    value = os.pathsep.join((str(repository_root), str(repository_root / "nested"), str(safe_path)))
    assert _filtered_path_list(value, repository_root) == str(safe_path)


def test_filtered_path_list_excludes_resolved_symlink_into_repository(tmp_path) -> None:
    repository_root = tmp_path / "repository"
    repository_root.mkdir()
    target = repository_root / "loader"
    target.mkdir()
    link = tmp_path / "runtime-link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (NotImplementedError, OSError) as error:
        pytest.skip(f"directory symlink capability unavailable: {error}")
    assert _filtered_path_list(str(link), repository_root) is None


def test_filtered_path_list_excludes_empty_and_relative_segments(tmp_path) -> None:
    safe_path = tmp_path / "runtime" / "lib"
    value = os.pathsep.join(("", str(safe_path), "relative", ""))
    assert _filtered_path_list(value, tmp_path / "repository") == str(safe_path)


def test_filtered_path_list_returns_none_when_all_segments_are_unsafe(tmp_path) -> None:
    repository_root = tmp_path / "repository"
    value = os.pathsep.join(("", "relative", str(repository_root / "nested"), ""))
    assert _filtered_path_list(value, repository_root) is None


def test_real_subprocess_pr46_through_pr50_without_operational_pack(tmp_path) -> None:
    chain = release_tests.chain.__wrapped__()
    approval_input = approval_tests._wrapper(chain)
    real_api_root = Path(__file__).resolve().parents[1]
    repository_root = real_api_root.parents[1]
    repository_marker = str(repository_root).casefold()
    runtime_python = Path(sys.executable).resolve(strict=True)
    assert runtime_python.is_file(), "the active pytest interpreter must be a real file"
    assert runtime_python.name == Path(runtime_python.name).name
    controlled_root = tmp_path / "controlled"
    controlled_api_root = controlled_root / "apps" / "api"
    shutil.copytree(
        real_api_root / "app",
        controlled_api_root / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    dependency_root = controlled_root / "dependencies"
    dependency_root.mkdir()
    for package_name in (
        "annotated_types",
        "pydantic",
        "pydantic_core",
        "typing_extensions",
        "typing_inspection",
        "yaml",
    ):
        specification = importlib.util.find_spec(package_name)
        assert specification is not None and specification.origin is not None
        source = Path(specification.origin)
        if specification.submodule_search_locations:
            shutil.copytree(
                source.parent,
                dependency_root / source.parent.name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        else:
            shutil.copy2(source, dependency_root / source.name)
    synthetic_runtime_root = controlled_root / "runtime"
    synthetic_bin = synthetic_runtime_root / "bin"
    synthetic_bin.mkdir(parents=True)
    synthetic_executable = synthetic_bin / runtime_python.name
    shutil.copytree(
        runtime_python.parents[1] / "lib",
        synthetic_runtime_root / "lib",
        symlinks=True,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy2(runtime_python, synthetic_executable)
    bootstrap = controlled_root / "isolated_cli_bootstrap.py"
    bootstrap.write_text(
        "\n".join(
            (
                "import os",
                "import runpy",
                "import sys",
                "from pathlib import Path",
                "module = sys.argv[1]",
                "logical_argv = sys.argv[2:]",
                f"forbidden = {json.dumps(repository_marker)}",
                (
                    "clean_path = [value for value in sys.path "
                    "if forbidden not in str(value).casefold()]"
                ),
                f"sys.executable = {json.dumps(str(synthetic_executable))}",
                "sys._base_executable = sys.executable",
                f"sys.prefix = {json.dumps(str(synthetic_runtime_root))}",
                "sys.base_prefix = sys.prefix",
                (
                    f"sys.path = [{json.dumps(str(controlled_api_root))}, "
                    f"{json.dumps(str(dependency_root))}, *clean_path]"
                ),
                "sys.argv = [module, *logical_argv]",
                "sys.orig_argv = ['python', '-m', module, *logical_argv]",
                "loader_path = os.environ.get('LD_LIBRARY_PATH')",
                (
                    "loader_segments = loader_path.split(os.pathsep) "
                    "if loader_path is not None else ()"
                ),
                (
                    "if loader_path is not None and any(not segment or "
                    "not Path(segment).is_absolute() for segment in loader_segments):"
                ),
                "    raise RuntimeError('unsafe LD_LIBRARY_PATH segment')",
                (
                    "if any(forbidden in segment.casefold() or forbidden in "
                    "str(Path(segment).resolve(strict=False)).casefold() "
                    "for segment in loader_segments):"
                ),
                "    raise RuntimeError('repository path remains in LD_LIBRARY_PATH')",
                (
                    "observed = (sys.executable, sys._base_executable, sys.prefix, "
                    "sys.base_prefix, *sys.path, *sys.argv, *sys.orig_argv, "
                    "os.getcwd(), *os.environ.items(), __file__)"
                ),
                "if any(forbidden in str(value).casefold() for value in observed):",
                "    raise RuntimeError('repository path remains observable')",
                ("del forbidden, clean_path, observed, logical_argv, loader_path, loader_segments"),
                "runpy.run_module(module, run_name='__main__', alter_sys=False)",
                "",
            )
        ),
        encoding="utf-8",
        newline="\n",
    )
    cwd = controlled_root / "run" / "pr50"
    cwd.mkdir(parents=True)
    preserved_environment_keys = (
        "SystemRoot",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "PATHEXT",
        "TMPDIR",
        "LANG",
        "LC_ALL",
    )
    environment = {
        key: value
        for key in preserved_environment_keys
        if (value := os.environ.get(key)) is not None and repository_marker not in value.casefold()
    }
    environment["PATH"] = os.pathsep.join(
        item
        for item in os.environ.get("PATH", "").split(os.pathsep)
        if item and repository_marker not in item.casefold()
    )
    filtered_loader_path = _filtered_path_list(os.environ.get("LD_LIBRARY_PATH"), repository_root)
    if filtered_loader_path is not None:
        environment["LD_LIBRARY_PATH"] = filtered_loader_path
    environment.update(PYTHONPATH=str(controlled_api_root), PYTHONDONTWRITEBYTECODE="1")
    assert "PYTHONHOME" not in environment
    assert not any(key.startswith("AFOS") for key in environment)
    assert not any(repository_marker in str(value).casefold() for value in environment.values())
    assert not (controlled_root / "rule-packs").exists()

    def run_step(name, module, argv, payload, model):
        process = subprocess.run(
                (str(runtime_python), "-S", str(bootstrap), module, *argv),
            executable=runtime_python,
            cwd=cwd,
            env=environment,
            input=payload,
            capture_output=True,
            check=False,
        )
        stderr = process.stderr.decode("utf-8", errors="replace")
        sanitized = stderr.replace(str(repository_root), "<REPOSITORY>")
        assert process.returncode == 0, (
            f"{name}: returncode={process.returncode}; stderr={sanitized!r}"
        )
        assert process.stderr == b"", f"{name}: unexpected stderr={sanitized!r}"
        assert process.stdout.startswith(b"{") and process.stdout.endswith(b"}\n"), (
            f"{name}: stdout is not one serialized-first JSON object"
        )
        assert process.stdout.count(b"\n") == 1
        assert b"Traceback" not in process.stdout + process.stderr
        assert (
            str(repository_root).casefold().encode()
            not in (process.stdout + process.stderr).lower()
        )
        assert hashlib.sha256(process.stdout).hexdigest() == UPSTREAM_STDOUT_SHA256_GOLDENS[name]
        parsed = model.model_validate_json(process.stdout, strict=True)
        rebuilt = model.model_validate_json(parsed.model_dump_json(warnings="error"), strict=True)
        assert type(parsed) is model
        assert rebuilt == parsed
        canonical = (
            json.dumps(
                parsed.model_dump(mode="json", warnings="error"),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
            + b"\n"
        )
        assert process.stdout == canonical
        return process, parsed

    approval_process, approval_payload = run_step(
        "PR46 approval",
        "app.rule_packs.iperammortamento_publication_approval_cli",
        approval_tests._cli_args(approval_input),
        approval_input.model_dump_json(warnings="error").encode(),
        approval_tests.IperammortamentoPublicationApprovalOutcomeV1,
    )
    release_process, release_payload = run_step(
        "PR47 release",
        "app.rule_packs.iperammortamento_publication_release_cli",
        release_tests._argv(None, **release_tests.APPROVED_ANCHORS),
        approval_process.stdout,
        release_tests.PublicationReleaseOutcomeV1,
    )
    registry_input = json.dumps(
        {
            "approval_outcome": approval_payload.model_dump(mode="json", warnings="error"),
            "publication_release_outcome": release_payload.model_dump(
                mode="json", warnings="error"
            ),
        },
        separators=(",", ":"),
    ).encode()
    registry_process, registry_payload = run_step(
        "PR48 registry",
        "app.rule_packs.iperammortamento_governed_registry_cli",
        registry_tests._cli_args(),
        registry_input,
        pr49_tests.RulePackReleaseRegistryV2,
    )
    activation_process, activation_payload = run_step(
        "PR49 activation",
        "app.rule_packs.iperammortamento_registry_activation_cli",
        pr49_tests._activation_cli_args(),
        registry_process.stdout,
        pr49_tests.RulePackReleaseActivationOutcomeV1,
    )
    not_found_process, not_found = run_step(
        "PR49 NOT_FOUND",
        "app.rule_packs.iperammortamento_registry_resolution_cli",
        pr49_tests._resolution_cli_args(activation_payload, "2026-08-19T23:59:59Z"),
        activation_process.stdout,
        IperammortamentoAuthorizedResolutionOutcomeV1,
    )
    resolution_process, resolution_payload = run_step(
        "PR49 RESOLVED",
        "app.rule_packs.iperammortamento_registry_resolution_cli",
        pr49_tests._resolution_cli_args(activation_payload, "2026-08-20T00:00:00Z"),
        activation_process.stdout,
        IperammortamentoAuthorizedResolutionOutcomeV1,
    )
    evidence = eligible_evidence_snapshot()
    evaluation_input = json.dumps(
        {
            "authorized_resolution_outcome": resolution_payload.model_dump(
                mode="json", warnings="error"
            ),
            "evidence_snapshot": evidence.model_dump(mode="json", warnings="error"),
        },
        separators=(",", ":"),
    ).encode()
    evaluation_process, evaluation_payload = run_step(
        "PR50 evaluation",
        "app.rule_packs.iperammortamento_governed_evaluation_cli",
        _args(),
        evaluation_input,
        IperammortamentoGovernedEvaluationOutcomeV1,
    )
    processes = (
        approval_process,
        release_process,
        registry_process,
        activation_process,
        not_found_process,
        resolution_process,
        evaluation_process,
    )
    parsed = evaluation_payload
    assert parsed.status is IperammortamentoGovernedEvaluationStatus.COMPLETED
    assert parsed.snapshot is not None
    snapshot = parsed.snapshot
    proof = snapshot.resolution_proof
    assert resolution_payload.resolution_record is not None
    assert resolution_payload.executable_rule_pack is not None
    assert proof.activation_record_id == resolution_payload.activation_record_id
    assert proof.registry_id == resolution_payload.registry_id
    assert proof.registry_entry_id == resolution_payload.resolution_record.registry_entry_id
    assert proof.resolution_record == resolution_payload.resolution_record
    assert proof.executable_rule_pack == resolution_payload.executable_rule_pack
    expected_anchors = anchors()
    actual_anchors = {
        "expected_activation_record_sha256": proof.activation_record_sha256,
        "expected_activated_registry_sha256": proof.registry_sha256,
        "expected_activated_registry_entry_sha256": proof.registry_entry_sha256,
        "expected_resolution_record_sha256": proof.resolution_record.resolution_sha256,
        "expected_release_sha256": proof.executable_rule_pack.release_sha256,
        "expected_executable_catalog_sha256": (
            proof.executable_rule_pack.executable_catalog_sha256
        ),
        "expected_executable_rule_pack_sha256": (
            proof.executable_rule_pack.executable_rule_pack_sha256
        ),
    }
    assert all(
        hmac.compare_digest(actual_anchors[key], expected_anchors[key]) for key in expected_anchors
    )
    approval_record = approval_payload.approval_governance_outcome.approval_record
    assert approval_record is not None
    registry = registry_payload
    released = release_payload
    assert released.rule_pack_release is not None
    assert released.executable_rule_pack is not None
    assert released.rule_pack_release.approval_record_id == approval_record.approval_record_id
    assert hmac.compare_digest(
        released.rule_pack_release.approval_record_sha256,
        approval_record.approval_record_sha256,
    )
    assert released.executable_rule_pack == proof.executable_rule_pack
    assert hmac.compare_digest(
        released.rule_pack_release.release_sha256,
        proof.executable_rule_pack.release_sha256,
    )
    assert hmac.compare_digest(
        released.rule_pack_release.executable_catalog_sha256,
        proof.executable_rule_pack.executable_catalog_sha256,
    )
    assert tuple(
        (item.rule_id, item.rule_version) for item in released.rule_pack_release.transitions
    ) == tuple((item.rule_id, item.rule_version) for item in proof.executable_rule_pack.entries)
    source_entry = next(
        item for item in registry.entries if item.registry_entry_id == proof.registry_entry_id
    )
    assert source_entry.approval_record == approval_record
    assert source_entry.rule_pack_release == released.rule_pack_release
    assert source_entry.executable_rule_pack == released.executable_rule_pack
    activation = activation_payload
    assert activation.activation_record is not None
    assert activation.activated_registry is not None
    assert not_found.status is pr49_tests.RulePackReleaseResolutionStatusV2.NOT_FOUND
    assert not_found.not_found_record is not None
    assert not_found.resolution_record is None
    assert not_found.executable_rule_pack is None
    assert not_found.activation_record_id == activation.activation_record.activation_record_id
    assert not_found.registry_id == activation.activated_registry.registry_id
    assert hmac.compare_digest(
        not_found.activation_record_sha256,
        activation.activation_record.activation_record_sha256,
    )
    assert hmac.compare_digest(
        not_found.registry_sha256,
        activation.activated_registry.registry_sha256,
    )
    assert resolution_payload.status is pr49_tests.RulePackReleaseResolutionStatusV2.RESOLVED
    assert hmac.compare_digest(
        registry.registry_sha256,
        activation.activation_record.source_registry_sha256,
    )
    assert hmac.compare_digest(activation.activated_registry.registry_sha256, proof.registry_sha256)
    assert hmac.compare_digest(
        activation.activation_record.activation_record_sha256,
        proof.activation_record_sha256,
    )
    entry = next(
        item
        for item in activation.activated_registry.entries
        if item.registry_entry_id == proof.registry_entry_id
    )
    assert hmac.compare_digest(entry.registry_entry_sha256, proof.registry_entry_sha256)
    assert hmac.compare_digest(
        entry.executable_rule_pack_sha256,
        proof.executable_rule_pack.executable_rule_pack_sha256,
    )
    assert snapshot.evidence_snapshot == evidence
    assert hmac.compare_digest(
        snapshot.evidence_snapshot_sha256,
        governed_hash_tests._evidence_oracle(evidence),
    )
    expected_facts = _smoke_fact_set_oracle(evidence, proof.resolution_record.as_of)
    assert snapshot.evaluated_fact_set == expected_facts
    expected_fact_digest = governed_hash_tests._digest(
        "governed-evaluated-fact-set",
        "afos.governed-evaluated-fact-set/v1",
        governed_hash_tests._fact_set_payload(expected_facts),
    )
    assert hmac.compare_digest(snapshot.evaluated_fact_set_sha256, expected_fact_digest)
    expected_rule_keys = tuple(
        (entry.rule_id, entry.rule_version) for entry in proof.executable_rule_pack.entries
    )
    assert (
        tuple((result.rule_id, result.rule_version) for result in snapshot.rule_results)
        == expected_rule_keys
    )
    assert all(
        result.evaluation_id == snapshot.evaluation_id
        and result.as_of == snapshot.context.rule_engine_context.as_of
        for result in snapshot.rule_results
    )
    assert snapshot.aggregate_result.evaluated_rule_ids == tuple(
        result.rule_id for result in snapshot.rule_results
    )
    assert snapshot.legal_eligibility is snapshot.aggregate_result.aggregate_state
    assert snapshot.evidence_completeness == _smoke_completeness_oracle(
        proof.executable_rule_pack.entries, snapshot.rule_results
    )
    assert snapshot.excluded_evidence == ()
    expected_content_digest = governed_hash_tests._digest(
        "governed-evaluation-content-identity",
        "afos.governed-evaluation-content-identity/v1",
        {
            "resolution_record_sha256": proof.resolution_record.resolution_sha256,
            "evidence_snapshot_sha256": snapshot.evidence_snapshot_sha256,
        },
    )
    assert hmac.compare_digest(
        snapshot.evaluation_id,
        "GEV1:" + expected_content_digest,
    )
    assert hmac.compare_digest(
        snapshot.governed_evaluation_snapshot_sha256,
        governed_hash_tests._snapshot_oracle(snapshot),
    )
    assert all(
        str(repository_root).casefold() not in str(argument).casefold()
        for process in processes
        for argument in process.args
    )
    assert all(
        str(repository_root).casefold() not in value.casefold() for value in environment.values()
    )
    assert list(cwd.iterdir()) == []
