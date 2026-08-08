from __future__ import annotations

import copy
import json

from rule_pack_builders import valid_rule_test_case, valid_rule_test_suite

from afos_api.rule_packs.candidate_hashes import (
    artifact_set_sha256,
    source_sha256,
)
from afos_api.rule_packs.candidate_hashes import (
    test_case_semantic_sha256 as case_semantic_sha256,
)
from afos_api.rule_packs.candidate_hashes import (
    test_suite_semantic_sha256 as suite_semantic_sha256,
)
from afos_api.rule_packs.candidate_models import (
    CandidateArtifactKind,
    CandidateArtifactRef,
)
from afos_api.rule_packs.test_models import EditorialRuleTestSuiteV0


def suite_with_two_cases() -> EditorialRuleTestSuiteV0:
    cases = [
        valid_rule_test_case("case-b", evidence_id="ev-b"),
        valid_rule_test_case("case-a", evidence_id="ev-a"),
    ]
    return EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite(cases))


def test_source_hash_golden_digest() -> None:
    assert source_sha256(b"afos candidate source\n") == (
        "94b3c086df483459e16dfd549e43594c94d1e5091d853a0cbf1421541900cc4b"
    )


def test_suite_semantic_hash_is_independent_of_case_and_set_like_order() -> None:
    first = suite_with_two_cases()
    payload = first.model_dump(mode="json")
    payload["cases"].reverse()
    payload["cases"][0]["facts"]["facts"].reverse()
    second = EditorialRuleTestSuiteV0.model_validate(payload)
    assert suite_semantic_sha256(first) == suite_semantic_sha256(second)


def test_suite_semantic_hash_golden_digest() -> None:
    assert suite_semantic_sha256(suite_with_two_cases()) == (
        "8ecdaa27942eaa3a717151247aa91612cf314c83f5814b36c0beb493a511a0e5"
    )


def test_case_hash_excludes_case_and_suite_identity() -> None:
    suite = EditorialRuleTestSuiteV0.model_validate(valid_rule_test_suite())
    case = suite.cases[0]
    renamed_payload = case.model_dump(mode="json")
    renamed_payload["test_case_id"] = "renamed-case"
    renamed_payload["evaluation_context"]["evaluation_id"] = "renamed-case"
    renamed_payload["expected_result"]["evaluation_id"] = "renamed-case"
    renamed = type(case).model_validate(renamed_payload)
    first = case_semantic_sha256(
        case,
        kind="RULE",
        pack_id=suite.pack_id,
        pack_version=suite.pack_version,
    )
    second = case_semantic_sha256(
        renamed,
        kind="RULE",
        pack_id=suite.pack_id,
        pack_version=suite.pack_version,
    )
    assert first == second
    assert first == "477dcd42dc58ce13cd26e207e62f7acd317af48e186be721916f8e11b91286d0"


def test_case_hash_preserves_in_expected_order() -> None:
    payload = valid_rule_test_suite()
    expected = payload["cases"][0]["expected_result"]  # type: ignore[index]
    expected["expected"] = [  # type: ignore[index]
        {"type": "string", "value": "one"},
        {"type": "string", "value": "two"},
    ]
    first = EditorialRuleTestSuiteV0.model_validate(payload)
    reversed_payload = copy.deepcopy(payload)
    reversed_payload["cases"][0]["expected_result"]["expected"].reverse()  # type: ignore[index,union-attr]
    second = EditorialRuleTestSuiteV0.model_validate(reversed_payload)
    assert suite_semantic_sha256(first) != suite_semantic_sha256(second)


def test_artifact_set_hash_is_order_independent_and_golden() -> None:
    manifest = CandidateArtifactRef(
        artifact_kind=CandidateArtifactKind.MANIFEST,
        source_file="manifest.yaml",
        source_sha256="a" * 64,
        semantic_sha256="b" * 64,
    )
    rule = CandidateArtifactRef(
        artifact_kind=CandidateArtifactKind.RULE,
        source_file="rules/RULE-001.yaml",
        source_sha256="c" * 64,
        semantic_sha256="d" * 64,
    )
    assert artifact_set_sha256((manifest, rule)) == artifact_set_sha256((rule, manifest))
    assert artifact_set_sha256((manifest, rule)) == (
        "dc2e973519d4b37d108e2210754d1e66283f75f1f9f53b2685aa566c6c42f33b"
    )


def test_case_permutation_changes_source_hash_but_not_suite_semantics() -> None:
    suite = suite_with_two_cases()
    first_payload = suite.model_dump(mode="json")
    second_payload = copy.deepcopy(first_payload)
    second_payload["cases"].reverse()
    first_bytes = json.dumps(first_payload, separators=(",", ":")).encode()
    second_bytes = json.dumps(second_payload, separators=(",", ":")).encode()
    assert source_sha256(first_bytes) != source_sha256(second_bytes)
    second = EditorialRuleTestSuiteV0.model_validate(second_payload)
    assert suite_semantic_sha256(suite) == suite_semantic_sha256(second)
