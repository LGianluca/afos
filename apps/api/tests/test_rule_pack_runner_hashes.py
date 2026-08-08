from __future__ import annotations

from pathlib import Path

from rule_pack_builders import prepared_candidate, valid_rule_test_suite

from afos_api.rule_packs import run_candidate_tests
from afos_api.rule_packs.runner_hashes import (
    test_report_projection as report_projection,
)
from afos_api.rule_packs.runner_hashes import (
    test_report_record_sha256 as report_record_sha256,
)
from afos_api.rule_packs.runner_hashes import (
    test_report_sha256 as report_sha256,
)


def report_for(tmp_path: Path, *, executed_by: str = "tester-id"):
    candidate = prepared_candidate(tmp_path / executed_by)
    outcome = run_candidate_tests(
        candidate,
        run_id="run-hash",
        executed_at="2026-07-31T13:00:00Z",
        executed_by=executed_by,
    )
    assert outcome.test_report is not None
    return outcome.test_report


def test_report_hash_golden_and_lowercase_sha256(tmp_path: Path) -> None:
    digest = report_for(tmp_path).test_report_sha256
    assert digest == "dffb97162cccd6287ee7baa1cd8e0cc8d67ab6fbf3c1efb177503b8c592b8ed6"
    assert len(digest) == 64
    assert digest == digest.lower()


def test_report_hash_python_and_json_round_trip(tmp_path: Path) -> None:
    report = report_for(tmp_path)
    assert report_sha256(report) == report.test_report_sha256
    assert type(report).model_validate_json(report.model_dump_json()) == report


def test_same_candidate_and_metadata_produce_same_hash(tmp_path: Path) -> None:
    candidate = prepared_candidate(tmp_path / "pack")
    metadata = {
        "run_id": "run-repeatable",
        "executed_at": "2026-07-31T13:00:00Z",
        "executed_by": "tester-id",
    }
    first = run_candidate_tests(candidate, **metadata).test_report
    second = run_candidate_tests(candidate, **metadata).test_report
    assert first is not None and second is not None
    assert first == second
    assert first.test_report_sha256 == second.test_report_sha256


def test_explicit_metadata_change_changes_hash(tmp_path: Path) -> None:
    first = report_for(tmp_path, executed_by="tester-one")
    second = report_for(tmp_path, executed_by="tester-two")
    assert first.test_report_sha256 != second.test_report_sha256


def test_semantically_relevant_result_change_changes_hash(tmp_path: Path) -> None:
    passing = report_for(tmp_path)
    suite = valid_rule_test_suite()
    expected = suite["cases"][0]["expected_result"]  # type: ignore[index]
    expected.update(
        state="FAIL",
        reason_code="PREDICATE_NOT_SATISFIED",
        message="Requirement not satisfied.",
    )
    candidate = prepared_candidate(tmp_path / "failed-pack", suites={"rules.yaml": suite})
    failed = run_candidate_tests(
        candidate,
        run_id="run-hash",
        executed_at="2026-07-31T13:00:00Z",
        executed_by="tester-id",
    ).test_report
    assert failed is not None
    assert passing.test_report_sha256 != failed.test_report_sha256


def test_hash_projection_excludes_digest_and_canonicalizes_mapping_order(
    tmp_path: Path,
) -> None:
    report = report_for(tmp_path)
    projection = report_projection(report)
    assert "test_report_sha256" not in projection
    values = report.model_dump(mode="python", exclude={"test_report_sha256"})
    reverse_order = dict(reversed(tuple(values.items())))
    assert report_record_sha256(**values) == report_record_sha256(**reverse_order)
