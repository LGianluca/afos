from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path


def valid_source() -> dict[str, object]:
    return {
        "source_id": "SOURCE.001",
        "source_version": "1",
        "title": "Official source",
        "source_type": "OFFICIAL_DOCUMENT",
        "official_uri": "https://example.invalid/source.pdf",
        "publication_date": "2026-01-15",
        "retrieved_at": "2026-07-31T10:00:00+02:00",
        "verification_status": "VERIFIED",
        "content_sha256": "a" * 64,
    }


def valid_interpretation() -> dict[str, object]:
    return {
        "interpretation_id": "INT.GEO.001",
        "interpretation_version": "1.0.0",
        "title": "Territorial interpretation",
        "status": "DRAFT",
        "source_refs": [
            {
                "source_id": "SOURCE.001",
                "source_version": "1",
                "locator": "article 1",
            }
        ],
        "rationale": "Documented editorial rationale.",
        "authored_by": "author-id",
        "reviewed_by": None,
        "decision_record_id": None,
    }


def valid_rule() -> dict[str, object]:
    return {
        "schema_version": "afos.rule/v0",
        "id": "IT.PIE.TEST.001",
        "rule_version": "1.0.0",
        "measure_id": "IT.PIE.TEST",
        "interpretation_id": "INT.GEO.001",
        "interpretation_version": "1.0.0",
        "lifecycle_status": "DRAFT",
        "binding_level": "UNVALIDATED",
        "title": "Synthetic territorial rule",
        "fact_path": "operating_unit.region_code",
        "operator": "equals",
        "expected": {"type": "string", "value": "IT-21"},
        "severity": "HARD",
        "applicability": {"mode": "always"},
        "messages": {
            "pass_message": "Requirement satisfied.",
            "fail": "Requirement not satisfied.",
            "unknown": "Information is missing.",
            "not_applicable": "Requirement is not applicable.",
            "conflict": "Evidence conflicts.",
        },
        "normative_references": [
            {
                "source_id": "SOURCE.001",
                "source_version": "1",
                "locator": "article 1",
            }
        ],
        "effective_from": "2026-01-01",
        "effective_to": None,
    }


def valid_manifest(rule_hash: str = "PENDING") -> dict[str, object]:
    return {
        "schema_version": "afos.rule-pack/v0",
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "measure_id": "IT.PIE.TEST",
        "measure_version": "PENDING",
        "country": "IT",
        "jurisdiction": "IT-21",
        "locale": "it-IT",
        "title": "Synthetic draft pack",
        "lifecycle_status": "DRAFT",
        "binding_level": "UNVALIDATED",
        "effective_from": None,
        "effective_to": None,
        "measure_owner": "owner-id",
        "reviewer": None,
        "normative_sources": [valid_source()],
        "interpretations": [valid_interpretation()],
        "rule_files": [
            {
                "path": "rules/RULE-001.yaml",
                "rule_id": "IT.PIE.TEST.001",
                "rule_version": "1.0.0",
                "source_sha256": rule_hash,
            }
        ],
        "test_vector_files": [],
    }


def approved_interpretation() -> dict[str, object]:
    interpretation = valid_interpretation()
    interpretation.update(
        status="APPROVED",
        reviewed_by="reviewer-id",
        decision_record_id="decision-id",
    )
    return interpretation


def valid_evidence(evidence_id: str = "ev-001") -> dict[str, object]:
    return {
        "evidence_id": evidence_id,
        "source_id": "synthetic-test-source",
        "source_type": "HUMAN_DECLARATION",
        "document_id": None,
        "document_version": None,
        "page": None,
        "locator": "test-vector",
        "extraction_method": "HUMAN_DECLARED",
    }


def valid_rule_test_case(
    test_case_id: str = "GEO-001-pass",
    *,
    evidence_id: str = "ev-001",
) -> dict[str, object]:
    return {
        "test_case_id": test_case_id,
        "rule_id": "IT.PIE.TEST.001",
        "rule_version": "1.0.0",
        "evaluation_context": {
            "evaluation_id": test_case_id,
            "as_of": "2026-07-31",
        },
        "facts": {
            "facts": [
                {
                    "path": "operating_unit.region_code",
                    "observations": [
                        {
                            "value": {"type": "string", "value": "IT-21"},
                            "evidence": valid_evidence(evidence_id),
                            "observed_at": "2026-07-30T10:00:00Z",
                            "effective_date": None,
                            "observation_version": "test-v1",
                        }
                    ],
                }
            ]
        },
        "expected_result": {
            "evaluation_id": test_case_id,
            "rule_id": "IT.PIE.TEST.001",
            "rule_version": "1.0.0",
            "state": "PASS",
            "reason_code": "PREDICATE_SATISFIED",
            "evaluation_stage": "REQUIREMENT",
            "severity": "HARD",
            "message": "Requirement satisfied.",
            "observed": {"type": "string", "value": "IT-21"},
            "expected": {"type": "string", "value": "IT-21"},
            "applicability_evidence_ids": [],
            "used_evidence_ids": [evidence_id],
            "conflicting_evidence_ids": [],
            "normative_references": [
                {
                    "source_id": "SOURCE.001",
                    "source_version": "1",
                    "locator": "article 1",
                }
            ],
            "as_of": "2026-07-31",
        },
    }


def valid_rule_test_suite(
    cases: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "schema_version": "afos.rule-test-suite/v0",
        "suite_id": "GEO-001-rules",
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "cases": cases if cases is not None else [valid_rule_test_case()],
    }


def valid_aggregate_test_case(
    test_case_id: str = "aggregate-positive",
) -> dict[str, object]:
    return {
        "test_case_id": test_case_id,
        "evaluation_context": {
            "evaluation_id": test_case_id,
            "as_of": "2026-07-31",
        },
        "facts": {"facts": []},
        "expected_result": {
            "evaluation_id": test_case_id,
            "as_of": "2026-07-31",
            "aggregate_state": "ELIGIBLE",
            "aggregate_reason_code": "ALL_APPLICABLE_RULES_PASSED",
            "total_rules": 1,
            "counts": {
                "passed": 1,
                "failed": 0,
                "unknown": 0,
                "not_applicable": 0,
                "conflict": 0,
            },
            "evaluated_rule_ids": ["IT.PIE.TEST.001"],
            "blocking_rule_ids": [],
            "unknown_rule_ids": [],
            "conflicting_rule_ids": [],
            "applicable_rule_ids": ["IT.PIE.TEST.001"],
        },
    }


def valid_aggregate_test_suite() -> dict[str, object]:
    return {
        "schema_version": "afos.aggregate-test-suite/v0",
        "suite_id": "pack-aggregate",
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "cases": [valid_aggregate_test_case()],
    }


def passing_aggregate_test_suite(
    rule_ids: tuple[str, ...] = ("IT.PIE.TEST.001",),
) -> dict[str, object]:
    suite = valid_aggregate_test_suite()
    rule_case = valid_rule_test_case()
    case = suite["cases"][0]  # type: ignore[index]
    case["facts"] = copy.deepcopy(rule_case["facts"])  # type: ignore[index]
    expected = case["expected_result"]  # type: ignore[index]
    expected["total_rules"] = len(rule_ids)  # type: ignore[index]
    expected["counts"]["passed"] = len(rule_ids)  # type: ignore[index]
    expected["evaluated_rule_ids"] = list(rule_ids)  # type: ignore[index]
    expected["applicable_rule_ids"] = list(rule_ids)  # type: ignore[index]
    return suite


def encode_yaml_compatible(payload: object) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def write_pack(
    root: Path,
    *,
    manifest_changes: dict[str, object] | None = None,
    rule_changes: dict[str, object] | None = None,
    test_vectors: dict[str, bytes] | None = None,
) -> Path:
    root.mkdir()
    (root / "rules").mkdir()
    rule = valid_rule()
    if rule_changes:
        rule.update(copy.deepcopy(rule_changes))
    rule_bytes = encode_yaml_compatible(rule)
    (root / "rules" / "RULE-001.yaml").write_bytes(rule_bytes)
    manifest = valid_manifest(hashlib.sha256(rule_bytes).hexdigest())
    if test_vectors:
        (root / "tests").mkdir()
        declarations = []
        for name, content in sorted(test_vectors.items()):
            (root / "tests" / name).write_bytes(content)
            declarations.append(
                {
                    "path": f"tests/{name}",
                    "source_sha256": hashlib.sha256(content).hexdigest(),
                }
            )
        manifest["test_vector_files"] = declarations
    if manifest_changes:
        manifest.update(copy.deepcopy(manifest_changes))
    (root / "manifest.yaml").write_bytes(encode_yaml_compatible(manifest))
    return root


def prepared_candidate(
    root: Path,
    *,
    suites: dict[str, dict[str, object]] | None = None,
    second_rule: bool = False,
    rule_changes: dict[str, object] | None = None,
):
    """Build a fully ready synthetic candidate for runner contract tests."""
    from afos_api.rule_packs import (
        load_declared_candidate_documents,
        prepare_candidate,
        validate_draft_rule_pack,
    )

    payloads = suites or {"rules.yaml": valid_rule_test_suite()}
    pack = write_pack(
        root,
        manifest_changes={"interpretations": [approved_interpretation()]},
        rule_changes=rule_changes,
        test_vectors={name: encode_yaml_compatible(value) for name, value in payloads.items()},
    )
    if second_rule:
        second = valid_rule()
        second.update(id="IT.PIE.TEST.002", title="Second synthetic rule")
        second_content = encode_yaml_compatible(second)
        second_path = pack / "rules" / "RULE-002.yaml"
        second_path.write_bytes(second_content)
        manifest_path = pack / "manifest.yaml"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["rule_files"].append(
            {
                "path": "rules/RULE-002.yaml",
                "rule_id": "IT.PIE.TEST.002",
                "rule_version": "1.0.0",
                "source_sha256": hashlib.sha256(second_content).hexdigest(),
            }
        )
        manifest_path.write_bytes(encode_yaml_compatible(manifest))
    draft = validate_draft_rule_pack(pack)
    documents = load_declared_candidate_documents(pack, draft)
    outcome = prepare_candidate(
        draft,
        documents,
        candidate_id="candidate-001",
        created_at="2026-07-31T10:00:00Z",
        created_by="owner-id",
    )
    assert outcome.candidate is not None
    return outcome.candidate


def prepared_candidate_with_rule_count(root: Path, rule_count: int):
    """Build a genuinely validated candidate with a configurable rule count."""
    from afos_api.rule_packs import (
        LoaderLimits,
        load_declared_candidate_documents,
        prepare_candidate,
        validate_draft_rule_pack,
    )

    if rule_count < 1:
        raise ValueError("rule_count must be positive")
    pack = write_pack(
        root,
        manifest_changes={"interpretations": [approved_interpretation()]},
        test_vectors={"rules.yaml": encode_yaml_compatible(valid_rule_test_suite())},
    )
    manifest_path = pack / "manifest.yaml"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for index in range(2, rule_count + 1):
        rule = valid_rule()
        rule_id = f"IT.PIE.TEST.{index:03}"
        source_file = f"rules/RULE-{index:03}.yaml"
        rule.update(id=rule_id, title=f"Synthetic rule {index:03}")
        content = encode_yaml_compatible(rule)
        (pack / source_file).write_bytes(content)
        manifest["rule_files"].append(
            {
                "path": source_file,
                "rule_id": rule_id,
                "rule_version": "1.0.0",
                "source_sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    manifest_path.write_bytes(encode_yaml_compatible(manifest))
    limits = LoaderLimits(max_rules=rule_count)
    draft = validate_draft_rule_pack(pack, limits=limits)
    documents = load_declared_candidate_documents(pack, draft, limits=limits)
    outcome = prepare_candidate(
        draft,
        documents,
        candidate_id=f"candidate-{rule_count}",
        created_at="2026-07-31T10:00:00Z",
        created_by="owner-id",
        limits=limits,
    )
    assert outcome.candidate is not None
    assert len(outcome.candidate.rules) == rule_count
    return outcome.candidate


def completed_test_report(candidate, *, run_id: str = "run-policy-001"):
    """Build a validated deterministic report for publication-policy tests."""
    from afos_api.rule_packs import run_candidate_tests

    outcome = run_candidate_tests(
        candidate,
        run_id=run_id,
        executed_at="2026-07-31T11:00:00Z",
        executed_by="tester-id",
    )
    assert outcome.test_report is not None
    return outcome.test_report


def valid_publication_policy(**changes):
    """Build a hash-coherent v0 publication policy with permissive defaults."""
    from afos_api.rule_packs.publication_policy_hashes import (
        publication_policy_record_sha256,
    )
    from afos_api.rule_packs.publication_policy_models import (
        CANDIDATE_CONTRACT_VERSION,
        RULE_ENGINE_CONTRACT_VERSION,
        RUNNER_CONTRACT_VERSION,
        PublicationPolicyV0,
    )

    values = {
        "schema_version": "afos.publication-policy/v0",
        "policy_id": "policy-v0",
        "policy_version": "1.0.0",
        "candidate_contract_version": CANDIDATE_CONTRACT_VERSION,
        "runner_contract_version": RUNNER_CONTRACT_VERSION,
        "rule_engine_contract_version": RULE_ENGINE_CONTRACT_VERSION,
        "require_test_report_passed": True,
        "minimum_direct_coverage_basis_points": 0,
        "minimum_execution_coverage_basis_points": 0,
        "minimum_direct_cases_per_rule": 0,
        "minimum_aggregate_case_count": 0,
        "required_direct_rule_states_per_rule": (),
        "required_direct_reason_codes_per_rule": (),
        "required_aggregate_states": (),
        "required_aggregate_reason_codes": (),
        "target_pack_id": None,
        "target_pack_version": None,
        "target_measure_id": None,
        "target_measure_version": None,
    }
    values.update(changes)
    digest = publication_policy_record_sha256(**values)
    return PublicationPolicyV0(**values, policy_sha256=digest)


def completed_policy_evaluation(candidate, report, policy):
    """Build a validated policy evaluation for approval-boundary tests."""
    from afos_api.rule_packs import evaluate_publication_policy

    outcome = evaluate_publication_policy(
        candidate,
        report,
        policy,
        evaluation_id="policy-evaluation-001",
        evaluated_at="2026-07-31T12:00:00Z",
        evaluated_by="policy-reviewer-id",
    )
    assert outcome.evaluation is not None
    return outcome.evaluation


def valid_approval_attestation(candidate, report, policy, evaluation, **changes):
    """Build a hash-coherent approval attestation with explicit artifact binding."""
    from afos_api.rule_packs.approval_hashes import (
        approval_attestation_record_sha256,
    )
    from afos_api.rule_packs.approval_models import (
        APPROVAL_CONTRACT_VERSION,
        ApprovalAttestationV0,
        ApprovalDecision,
        ApprovalRole,
    )

    values = {
        "schema_version": "afos.approval-attestation/v0",
        "approval_contract_version": APPROVAL_CONTRACT_VERSION,
        "attestation_id": "attestation-owner-001",
        "role": ApprovalRole.MEASURE_OWNER,
        "decision": ApprovalDecision.APPROVE,
        "actor_id": "owner-id",
        "attested_at": "2026-07-31T13:00:00Z",
        "decision_record_id": "decision-owner-001",
        "candidate_id": candidate.candidate_id,
        "candidate_sha256": candidate.candidate_sha256,
        "test_run_id": report.run_id,
        "test_report_sha256": report.test_report_sha256,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_sha256": policy.policy_sha256,
        "policy_evaluation_id": evaluation.evaluation_id,
        "policy_evaluation_sha256": evaluation.policy_evaluation_sha256,
    }
    values.update(changes)
    digest = approval_attestation_record_sha256(**values)
    return ApprovalAttestationV0(**values, attestation_sha256=digest)


def valid_automated_review_evidence(candidate, report, policy, evaluation, **changes):
    """Build synthetic, hash-coherent automated review evidence."""
    from afos_api.rule_packs.approval_governance_hashes import (
        automated_review_evidence_record_sha256,
    )
    from afos_api.rule_packs.approval_governance_models import (
        APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        ActorKind,
        AutomatedReviewEvidenceV0,
    )
    from afos_api.rule_packs.approval_models import ApprovalDecision

    values = {
        "schema_version": "afos.automated-review-evidence/v0",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "evidence_id": "automated-evidence-001",
        "actor_kind": ActorKind.AUTOMATED_SYSTEM,
        "reviewer_id": "YEPA_RESEARCH_LLM_REVIEWER",
        "system_id": "AFOS_REVIEW_PIPELINE",
        "model_id": "synthetic-test-model",
        "decision": ApprovalDecision.APPROVE,
        "generated_at": "2026-07-31T12:30:00Z",
        "candidate_id": candidate.candidate_id,
        "candidate_sha256": candidate.candidate_sha256,
        "test_run_id": report.run_id,
        "test_report_sha256": report.test_report_sha256,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_sha256": policy.policy_sha256,
        "policy_evaluation_id": evaluation.evaluation_id,
        "policy_evaluation_sha256": evaluation.policy_evaluation_sha256,
    }
    values.update(changes)
    return AutomatedReviewEvidenceV0(
        **values,
        evidence_sha256=automated_review_evidence_record_sha256(**values),
    )


def valid_human_approval_attestation(candidate, report, policy, evaluation, **changes):
    """Build a synthetic, hash-coherent human governance attestation."""
    from afos_api.rule_packs.approval_governance_hashes import (
        human_approval_attestation_record_sha256,
    )
    from afos_api.rule_packs.approval_governance_models import (
        APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        ActorKind,
        GovernanceRole,
        HumanApprovalAttestationV0,
    )
    from afos_api.rule_packs.approval_models import ApprovalDecision

    values = {
        "schema_version": "afos.human-approval-attestation/v0",
        "governance_contract_version": APPROVAL_GOVERNANCE_CONTRACT_VERSION,
        "attestation_id": "human-attestation-001",
        "actor_kind": ActorKind.HUMAN,
        "actor_id": "YEPA_RESEARCH_GIANLUCA_LAMMINO",
        "role": GovernanceRole.ACCOUNTABLE_PUBLISHER,
        "decision": ApprovalDecision.APPROVE,
        "attested_at": "2026-07-31T13:00:00Z",
        "decision_record_id": "decision-human-001",
        "candidate_id": candidate.candidate_id,
        "candidate_sha256": candidate.candidate_sha256,
        "test_run_id": report.run_id,
        "test_report_sha256": report.test_report_sha256,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "policy_sha256": policy.policy_sha256,
        "policy_evaluation_id": evaluation.evaluation_id,
        "policy_evaluation_sha256": evaluation.policy_evaluation_sha256,
    }
    values.update(changes)
    return HumanApprovalAttestationV0(
        **values,
        attestation_sha256=human_approval_attestation_record_sha256(**values),
    )


def completed_approval_record(candidate, report, policy, evaluation):
    """Build an authentic approval record by replaying the complete upstream chain."""
    from afos_api.rule_packs import evaluate_approval_record
    from afos_api.rule_packs.approval_models import ApprovalRole

    owner = valid_approval_attestation(candidate, report, policy, evaluation)
    reviewer = valid_approval_attestation(
        candidate,
        report,
        policy,
        evaluation,
        attestation_id="attestation-reviewer-001",
        role=ApprovalRole.INDEPENDENT_REVIEWER,
        actor_id="reviewer-id",
        decision_record_id="decision-reviewer-001",
        attested_at="2026-07-31T13:30:00Z",
    )
    outcome = evaluate_approval_record(
        candidate,
        report,
        policy,
        evaluation,
        (owner, reviewer),
        approval_record_id="approval-record-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="approval-recorder-id",
    )
    assert outcome.approval_record is not None
    return outcome.approval_record


def completed_governed_approval_record(candidate, report, policy, evaluation):
    """Build the synthetic Piemonte-style single-publisher v1 record."""
    from afos_api.rule_packs.approval_governance import evaluate_approval_governance
    from afos_api.rule_packs.approval_governance_models import (
        AssuranceLevel,
        GovernanceProfile,
    )

    human = valid_human_approval_attestation(candidate, report, policy, evaluation)
    evidence = valid_automated_review_evidence(candidate, report, policy, evaluation)
    outcome = evaluate_approval_governance(
        candidate,
        report,
        policy,
        evaluation,
        (human,),
        (evidence,),
        governance_profile=GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER,
        assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
        approval_record_id="approval-governance-001",
        recorded_at="2026-07-31T14:00:00Z",
        recorded_by="approval-recorder-id",
    )
    assert outcome.approval_record is not None
    return outcome.approval_record


def completed_governed_publication_release(candidate, report, policy, evaluation, approval):
    """Build deterministic synthetic governed release artifacts."""
    from afos_api.rule_packs.release_governance import build_publication_release_v1

    outcome = build_publication_release_v1(
        candidate,
        report,
        policy,
        evaluation,
        approval,
        release_id="release-governed-001",
        released_at="2026-07-31T15:00:00Z",
        released_by="release-operator-id",
        decision_record_id="release-decision-001",
    )
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    return outcome.rule_pack_release, outcome.executable_rule_pack


def completed_publication_release(candidate, report, policy, evaluation, approval):
    """Build a released outcome using explicit deterministic release metadata."""
    from afos_api.rule_packs import build_publication_release

    return build_publication_release(
        candidate,
        report,
        policy,
        evaluation,
        approval,
        release_id="release-001",
        released_at="2026-07-31T15:00:00Z",
        released_by="release-manager-id",
        decision_record_id="release-decision-001",
    )


def runtime_fact_set(*, value: str = "IT-21", evidence_id: str = "ev-runtime-001"):
    """Build a strict FactSet suitable for runtime-boundary tests."""
    from afos_api.rules.models import FactSet

    return FactSet.model_validate_json(
        json.dumps(
            {
                "facts": (
                    {
                        "path": "operating_unit.region_code",
                        "observations": (
                            {
                                "value": {"type": "string", "value": value},
                                "evidence": valid_evidence(evidence_id),
                                "observed_at": "2026-07-30T10:00:00Z",
                                "effective_date": None,
                                "observation_version": "runtime-v1",
                            },
                        ),
                    },
                )
            }
        )
    )


def runtime_evaluation_context():
    from datetime import date

    from afos_api.rules.models import EvaluationContext

    return EvaluationContext(evaluation_id="runtime-evaluation-001", as_of=date(2026, 7, 31))


def executable_rule_pack(rule_count: int = 1, **rule_changes):
    """Build a hash-coherent released artifact without replaying publication workflow."""
    from afos_api.rule_packs.release_hashes import (
        executable_rule_catalog_sha256,
        executable_rule_pack_record_sha256,
        executable_rule_record_sha256,
    )
    from afos_api.rule_packs.release_models import ExecutableRuleEntry, ExecutableRulePack
    from afos_api.rules.models import Rule

    entries = []
    for index in range(1, rule_count + 1):
        source = valid_rule()
        source.pop("schema_version")
        source.pop("measure_id")
        source.pop("interpretation_id")
        source.pop("interpretation_version")
        source.update(
            id=f"IT.PIE.TEST.{index:03}",
            lifecycle_status="APPROVED",
            binding_level="VALIDATED",
            **copy.deepcopy(rule_changes),
        )
        rule = Rule.model_validate_json(json.dumps(source))
        values = {
            "rule": rule,
            "rule_id": rule.id,
            "rule_version": rule.rule_version,
            "source_sha256": f"{index:064x}",
            "draft_rule_semantic_sha256": f"{index + 100:064x}",
            "interpretation_id": "INT.GEO.001",
            "interpretation_version": "1.0.0",
        }
        entries.append(
            ExecutableRuleEntry(
                **values,
                executable_rule_sha256=executable_rule_record_sha256(**values),
            )
        )
    catalog = tuple(entries)
    pack_values = {
        "schema_version": "afos.executable-rule-pack/v0",
        "release_contract_version": "afos.rule-pack-publication-release/v0",
        "release_id": "release-runtime-001",
        "release_sha256": "b" * 64,
        "draft_pack_semantic_sha256": "c" * 64,
        "pack_id": "IT.PIE.TEST",
        "pack_version": "0.1.0",
        "measure_id": "IT.PIE.TEST",
        "measure_version": "2026.1",
        "executable_catalog_sha256": executable_rule_catalog_sha256(catalog),
        "entries": catalog,
    }
    return ExecutableRulePack(
        **pack_values,
        executable_rule_pack_sha256=executable_rule_pack_record_sha256(**pack_values),
    )
