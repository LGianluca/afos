from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_piemonte_publication_release_cli as release_fixture
from fastapi.testclient import TestClient
from rule_pack_builders import runtime_fact_set

import app.rule_packs.case_intake as case_intake_workflow
import app.rule_packs.piemonte_governed_registry_artifacts_cli as cli
from app.adapters.release_registry_json_file import (
    RegistryAdapterError,
    load_governed_release_registry_json_file,
    load_release_registry_json_file,
)
from app.api.v2.dependencies import StaticGovernedRegistryProvider
from app.main import create_app
from app.models.approval_governance import (
    ApprovalRecordV1Status,
    AssuranceLevel,
    GovernanceProfile,
)
from app.models.case_intake import (
    CASE_INTAKE_CONTRACT_VERSION,
    CaseFactRole,
    ExpectedCaseFact,
    PreEligibilityCaseSnapshot,
)
from app.models.release_governance import PublicationReleaseOutcomeV1
from app.models.release_registry import RulePackReleaseActivationStatus
from app.models.rules import EvaluationContext, PredicateApplicability
from app.rule_packs.case_intake_hashes import (
    case_snapshot_record_sha256,
    document_catalog_sha256,
)
from app.rule_packs.release_governance import build_publication_release_v1
from app.rule_packs.release_registry_governance import (
    ResolutionStatusV1,
    RulePackReleaseRegistryV1,
    RulePackReleaseResolutionRequestV1,
    resolve_executable_rule_pack_v1,
)
from app.rule_packs.runtime_evaluation_hashes import fact_set_sha256

PACK_ROOT = release_fixture.PACK_ROOT
TEST_RELEASE_ID = "IT.PIE.VDPMI2026.0.2.1.RELEASE.TEST"
TEST_RELEASED_AT = "2026-08-03T13:35:00Z"
TEST_RELEASED_BY = "YEPA_RESEARCH_GIANLUCA_LAMMINO"
TEST_DECISION_ID = "IT.PIE.VDPMI2026.0.2.1.RELEASE-DECISION.TEST"
TEST_ENTRY_ID = "IT.PIE.VDPMI2026.0.2.1.REGISTRY-ENTRY.TEST"
TEST_REGISTRY_ID = "IT.PIE.VDPMI2026.0.2.1.REGISTRY.TEST"


class _BinaryOutput:
    def __init__(self, mode: str = "complete") -> None:
        self.buffer = self
        self.mode = mode
        self.payload = b""
        self.calls = 0
        self.flush_calls = 0

    def write(self, payload):
        if type(payload) is str:
            raise AssertionError("text stdout is forbidden")
        self.calls += 1
        if self.mode == "raise":
            raise BrokenPipeError("SENSITIVE")
        if self.mode == "none":
            self.payload += payload
            return None
        accepted = len(payload) if self.mode == "complete" else len(payload) - 1
        self.payload += payload[:accepted]
        return accepted

    def flush(self) -> None:
        self.flush_calls += 1


def _canonical(value: object) -> bytes:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", warnings="error")
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def _manifest(root: Path, artifacts: tuple[str, ...]) -> None:
    content = "".join(
        f"{hashlib.sha256((root / name).read_bytes()).hexdigest()}  {name}\n" for name in artifacts
    )
    (root / "SHA256SUMS.txt").write_bytes(content.encode("ascii"))


def _release_directory(root: Path, approval: Path, chain: dict[str, object]):
    root.mkdir()
    record = chain["approval"].approval_record
    assert record is not None
    outcome = build_publication_release_v1(
        chain["candidate"],
        chain["report"],
        chain["policy"],
        chain["evaluation"],
        record,
        release_id=TEST_RELEASE_ID,
        released_at=TEST_RELEASED_AT,
        released_by=TEST_RELEASED_BY,
        decision_record_id=TEST_DECISION_ID,
    )
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    values = (
        (approval / "10-approval-outcome.json").read_bytes(),
        _canonical(outcome.rule_pack_release),
        _canonical(outcome.executable_rule_pack),
        _canonical(outcome),
    )
    for name, value in zip(cli.RELEASE_ARTIFACTS, values, strict=True):
        (root / name).write_bytes(value)
    _manifest(root, cli.RELEASE_ARTIFACTS)
    return outcome


@pytest.fixture(scope="module")
def _governed_files(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[tuple[tuple[str, bytes], ...], tuple[tuple[str, bytes], ...], bytes]:
    # Keep only immutable nominal inputs. Registry replay and assertions remain
    # per test; alternate chains still use the uncached builders directly.
    root = tmp_path_factory.mktemp("governed-seed")
    approval = root / "approval-TEST"
    chain = release_fixture._approval_directory(approval)
    release = root / "release-TEST"
    outcome = _release_directory(release, approval, chain)
    return (
        release_fixture._snapshot_files(approval),
        release_fixture._snapshot_files(release),
        _canonical(outcome),
    )


@pytest.fixture
def governed_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _governed_files: tuple[tuple[tuple[str, bytes], ...], tuple[tuple[str, bytes], ...], bytes],
):
    approval_files, release_files, outcome_json = _governed_files
    approval = tmp_path / "approval-TEST"
    release = tmp_path / "release-TEST"
    release_fixture._restore_files(approval, approval_files)
    release_fixture._restore_files(release, release_files)
    # Rehydrate a new model graph, never share mutable model instances.
    outcome = PublicationReleaseOutcomeV1.model_validate_json(outcome_json)
    assert outcome.rule_pack_release is not None
    assert outcome.executable_rule_pack is not None
    monkeypatch.setattr(cli, "EXPECTED_RELEASE_ID", TEST_RELEASE_ID)
    monkeypatch.setattr(cli, "EXPECTED_RELEASE_SHA256", outcome.rule_pack_release.release_sha256)
    monkeypatch.setattr(
        cli,
        "EXPECTED_EXECUTABLE_RULE_PACK_SHA256",
        outcome.executable_rule_pack.executable_rule_pack_sha256,
    )
    return approval, release, outcome


def _args(approval: Path, release: Path, **changes: str) -> tuple[str, ...]:
    values = {
        "approval_dir": str(approval),
        "release_dir": str(release),
        "pack_root": str(PACK_ROOT),
        "registry_entry_id": TEST_ENTRY_ID,
        "registry_id": TEST_REGISTRY_ID,
        "activation_status": "ACTIVE",
        "active_from": "2026-08-03",
        "active_to": "2026-12-31",
        **changes,
    }
    return (
        "--approval-dir",
        values["approval_dir"],
        "--release-dir",
        values["release_dir"],
        "--pack-root",
        values["pack_root"],
        "--registry-entry-id",
        values["registry_entry_id"],
        "--registry-id",
        values["registry_id"],
        "--activation-status",
        values["activation_status"],
        "--active-from",
        values["active_from"],
        "--active-to",
        values["active_to"],
    )


def _run(monkeypatch, capsys, args: tuple[str, ...], mode: str = "complete"):
    output = _BinaryOutput(mode)
    monkeypatch.setattr(sys, "stdout", output)
    code = cli.main(args)
    error = capsys.readouterr().err
    return code, output, error


def _replace(root: Path, name: str, transform) -> None:
    value = json.loads((root / name).read_bytes())
    transform(value)
    (root / name).write_bytes(_canonical(value))
    artifacts = (
        cli.APPROVAL_ARTIFACTS
        if len(cli.APPROVAL_ARTIFACTS) + 1 == len(tuple(root.iterdir()))
        else cli.RELEASE_ARTIFACTS
    )
    _manifest(root, artifacts)


def test_help_and_required_argv(capsys) -> None:
    assert cli.main(("--help",)) == 0
    assert "--approval-dir" in capsys.readouterr().out
    assert cli.main(()) == 1
    assert capsys.readouterr().err == cli.STATIC_ERROR + "\n"


@pytest.mark.parametrize(
    "argv",
    [
        ("--unknown", "SENSITIVE"),
        ("--approval-dir",),
        ("SENSITIVE_POSITIONAL",),
        ("--approval-dir=SENSITIVE",),
        ("--activation-status", "active"),
        (
            "--approval-dir",
            "x",
            "--approval-dir",
            "y",
            "--release-dir",
            "z",
            "--pack-root",
            "p",
            "--registry-entry-id",
            "e",
            "--registry-id",
            "r",
            "--activation-status",
            "ACTIVE",
            "--active-from",
            "2026-08-03",
        ),
    ],
)
def test_argv_shape_rejects_unknown_missing_duplicate_and_positional(argv) -> None:
    with pytest.raises(cli._InputError) as raised:
        cli._bounded_argv(argv)
    assert "SENSITIVE" not in str(raised.value)


@pytest.mark.parametrize(
    "value",
    [
        "relative",
        "C:drive-relative",
        "C:\\safe\\..\\ambiguous",
        "C:\\safe\\.\\ambiguous",
        "C:\\safe\\artifact:stream",
        "\\\\server\\share\\approval",
        "C:\\safe\\trailing\\",
        "C:\\safe\nnewline",
        "C:\\safe\x1bterminal",
    ],
)
def test_noncanonical_paths_are_rejected_before_filesystem(value) -> None:
    namespace = SimpleNamespace(
        approval_dir=value,
        release_dir="C:\\release-TEST",
        pack_root="C:\\pack-TEST",
        registry_entry_id=TEST_ENTRY_ID,
        registry_id=TEST_REGISTRY_ID,
        active_from="2026-08-03",
        active_to="2026-12-31",
    )
    with pytest.raises(cli._InputError):
        cli._arguments(namespace)


@pytest.mark.parametrize(
    "value",
    [" TEST", "TEST ", "ＴＥＳＴ", "TEST\nID", "TEST\x00ID", "TEST\x1bID"],
)
def test_confusable_blank_and_control_identifiers_are_rejected(value) -> None:
    namespace = SimpleNamespace(
        approval_dir="C:\\approval-TEST",
        release_dir="C:\\release-TEST",
        pack_root="C:\\pack-TEST",
        registry_entry_id=value,
        registry_id=TEST_REGISTRY_ID,
        active_from="2026-08-03",
        active_to="2026-12-31",
    )
    with pytest.raises(cli._InputError):
        cli._arguments(namespace)


def test_active_snapshot_is_deterministic_and_interoperable(
    governed_inputs, tmp_path, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs
    code, first, error = _run(monkeypatch, capsys, _args(approval, release))
    assert (code, error, first.calls) == (0, "", 1)
    payload = first.payload
    assert payload == _canonical(json.loads(payload))
    assert not payload.startswith(b"\xef\xbb\xbf")
    assert len(payload) <= cli.MAX_STDOUT_BYTES
    registry = RulePackReleaseRegistryV1.model_validate_json(payload, strict=True)
    assert registry.schema_version == "afos.rule-pack-release-registry/v1"
    assert len(registry.entries) == 1
    entry = registry.entries[0]
    assert entry.schema_version == "afos.rule-pack-release-registry-entry/v1"
    assert entry.activation_status is RulePackReleaseActivationStatus.ACTIVE
    assert entry.active_from == date(2026, 8, 3)
    assert entry.governance_profile is GovernanceProfile.SINGLE_ACCOUNTABLE_PUBLISHER
    assert entry.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert entry.approval_status is ApprovalRecordV1Status.APPROVED
    assert entry.registry_entry_sha256 == (
        "0c7e1ba881cc2cd4a479b72de6f2765e862f2dd00b517fd5c19ecefbc6f765da"
    )
    assert registry.registry_sha256 == (
        "435e8e722c1cadf6380584a77ee7ca35355ba7183340114bd2e74bc07dbdcb94"
    )
    second_code, second, _ = _run(monkeypatch, capsys, _args(approval, release))
    assert second_code == 0
    assert second.payload == payload
    path = tmp_path / "registry-TEST.json"
    path.write_bytes(payload)
    loaded = load_governed_release_registry_json_file(path)
    assert StaticGovernedRegistryProvider(loaded)() == registry
    with pytest.raises(RegistryAdapterError):
        load_release_registry_json_file(path)
    request = RulePackReleaseResolutionRequestV1(
        measure_id=entry.measure_id,
        measure_version=entry.measure_version,
        minimum_assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
        evaluation_context=EvaluationContext(
            evaluation_id="IT.PIE.VDPMI2026.EVALUATION.TEST", as_of=date(2026, 8, 3)
        ),
    )
    assert resolve_executable_rule_pack_v1(loaded, request).status is ResolutionStatusV1.RESOLVED
    pack = entry.executable_rule_pack
    raw_facts = runtime_fact_set()
    catalog = []
    for executable in pack.entries:
        rule = executable.rule
        bindings = {
            rule.fact_path: (
                case_intake_workflow._required_value_type(rule.operator, rule.expected),
                {CaseFactRole.REQUIREMENT},
            )
        }
        if isinstance(executable.rule.applicability, PredicateApplicability):
            applicability = executable.rule.applicability
            value_type = case_intake_workflow._required_value_type(
                applicability.operator, applicability.expected
            )
            existing = bindings.get(applicability.fact_path)
            if existing is None:
                bindings[applicability.fact_path] = (
                    value_type,
                    {CaseFactRole.APPLICABILITY},
                )
            else:
                assert existing[0] is value_type
                existing[1].add(CaseFactRole.APPLICABILITY)
        for fact_path, (value_type, fact_roles) in bindings.items():
            catalog.append(
                ExpectedCaseFact(
                    rule_id=executable.rule_id,
                    rule_version=executable.rule_version,
                    fact_path=fact_path,
                    value_type=value_type,
                    fact_roles=tuple(sorted(fact_roles, key=lambda item: item.value)),
                )
            )
    expected = tuple(
        sorted(
            catalog,
            key=lambda item: (item.rule_id, item.rule_version, item.fact_path),
        )
    )
    context = EvaluationContext(
        evaluation_id="IT.PIE.VDPMI2026.CASE.TEST", as_of=date(2026, 10, 22)
    )
    expected_paths = {item.fact_path for item in expected}
    facts = type(raw_facts)(
        facts=tuple(item for item in raw_facts.facts if item.path in expected_paths)
    )
    present = tuple(item.path for item in facts.facts)
    case_values = {
        "schema_version": "afos.pre-eligibility-case-snapshot/v0",
        "contract_version": CASE_INTAKE_CONTRACT_VERSION,
        "case_id": context.evaluation_id,
        "applicant_id": "IT.PIE.VDPMI2026.APPLICANT.TEST",
        "project_id": "IT.PIE.VDPMI2026.PROJECT.TEST",
        "measure_id": pack.measure_id,
        "measure_version": pack.measure_version,
        "pack_id": pack.pack_id,
        "pack_version": pack.pack_version,
        "pack_semantic_sha256": pack.draft_pack_semantic_sha256,
        "pack_effective_from": pack.entries[0].rule.effective_from,
        "pack_effective_to": pack.entries[0].rule.effective_to,
        "as_of": context.as_of,
        "prepared_at": "2026-10-22T10:00:00Z",
        "prepared_by": "IT.PIE.VDPMI2026.PREPARER.TEST",
        "document_catalog": (),
        "facts": facts,
        "evaluation_context": context,
        "expected_fact_catalog": expected,
        "present_fact_paths": present,
        "missing_fact_paths": tuple(sorted(expected_paths - set(present))),
        "document_catalog_sha256": document_catalog_sha256(()),
        "fact_set_sha256": fact_set_sha256(facts),
    }
    case = PreEligibilityCaseSnapshot(
        **case_values,
        case_snapshot_sha256=case_snapshot_record_sha256(**case_values),
    )
    app = create_app(governed_registry=loaded)
    response = TestClient(app).post(
        "/v2/pre-eligibility/dossiers",
        json={
            "schema_version": "afos.pre-eligibility-api-request/v1",
            "snapshot": case.model_dump(mode="json"),
        },
    )
    assert response.status_code == 200
    api_payload = response.json()
    assert api_payload["status"] == "COMPLETED"
    assert api_payload["dossier"]["assurance_level"] == "HUMAN_CONFIRMED"
    assert "HUMAN_CONFIRMED" in api_payload["markdown"]


def test_inactive_is_valid_but_not_resolvable(governed_inputs, monkeypatch, capsys) -> None:
    approval, release, _ = governed_inputs
    code, output, _ = _run(
        monkeypatch,
        capsys,
        _args(approval, release, activation_status="INACTIVE"),
    )
    assert code == 0
    registry = RulePackReleaseRegistryV1.model_validate_json(output.payload, strict=True)
    entry = registry.entries[0]
    request = RulePackReleaseResolutionRequestV1(
        measure_id=entry.measure_id,
        measure_version=entry.measure_version,
        minimum_assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
        evaluation_context=EvaluationContext(
            evaluation_id="IT.PIE.VDPMI2026.EVALUATION.TEST", as_of=date(2026, 8, 3)
        ),
    )
    assert resolve_executable_rule_pack_v1(registry, request).status is ResolutionStatusV1.NOT_FOUND


def test_active_interval_and_assurance_boundaries(governed_inputs, monkeypatch, capsys) -> None:
    approval, release, _ = governed_inputs
    code, output, _ = _run(monkeypatch, capsys, _args(approval, release))
    assert code == 0
    registry = RulePackReleaseRegistryV1.model_validate_json(output.payload, strict=True)
    entry = registry.entries[0]

    def resolve(as_of: date, assurance: AssuranceLevel):
        return resolve_executable_rule_pack_v1(
            registry,
            RulePackReleaseResolutionRequestV1(
                measure_id=entry.measure_id,
                measure_version=entry.measure_version,
                minimum_assurance_level=assurance,
                evaluation_context=EvaluationContext(
                    evaluation_id=f"IT.PIE.VDPMI2026.{as_of.isoformat()}.TEST",
                    as_of=as_of,
                ),
            ),
        )

    assert (
        resolve(entry.active_from, AssuranceLevel.HUMAN_CONFIRMED).status
        is ResolutionStatusV1.RESOLVED
    )
    end = resolve(entry.active_to, AssuranceLevel.HUMAN_CONFIRMED)
    assert end.status is ResolutionStatusV1.RESOLVED
    assert end.executable_rule_pack == entry.executable_rule_pack
    assert (
        resolve(date(2026, 8, 2), AssuranceLevel.HUMAN_CONFIRMED).status
        is ResolutionStatusV1.NOT_FOUND
    )
    assert (
        resolve(date(2027, 1, 1), AssuranceLevel.HUMAN_CONFIRMED).status
        is ResolutionStatusV1.NOT_FOUND
    )
    provisional = resolve(entry.active_from, AssuranceLevel.PROVISIONAL)
    assert provisional.status is ResolutionStatusV1.RESOLVED
    assert provisional.executable_rule_pack.assurance_level is AssuranceLevel.HUMAN_CONFIRMED
    assert (
        resolve(entry.active_from, AssuranceLevel.DUAL_REVIEWED).status
        is ResolutionStatusV1.NOT_FOUND
    )


def test_inactive_all_interval_boundaries_are_not_found(
    governed_inputs, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs
    code, output, _ = _run(
        monkeypatch, capsys, _args(approval, release, activation_status="INACTIVE")
    )
    assert code == 0
    registry = RulePackReleaseRegistryV1.model_validate_json(output.payload, strict=True)
    entry = registry.entries[0]
    for as_of in (entry.active_from, date(2026, 9, 1), entry.active_to):
        request = RulePackReleaseResolutionRequestV1(
            measure_id=entry.measure_id,
            measure_version=entry.measure_version,
            minimum_assurance_level=AssuranceLevel.HUMAN_CONFIRMED,
            evaluation_context=EvaluationContext(
                evaluation_id=f"IT.PIE.VDPMI2026.{as_of.isoformat()}.TEST", as_of=as_of
            ),
        )
        assert (
            resolve_executable_rule_pack_v1(registry, request).status
            is ResolutionStatusV1.NOT_FOUND
        )


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"approval_dir": "relative"}, 1),
        ({"registry_id": ""}, 1),
        ({"registry_entry_id": "x" * 101}, 1),
        ({"active_from": "2026-8-03"}, 1),
        ({"active_from": "2026-02-30"}, 1),
        ({"active_from": "2026-08-02"}, 2),
        ({"active_from": "2026-08-04", "active_to": "2026-08-03"}, 2),
    ],
)
def test_invalid_metadata_and_dates_are_fail_closed(
    governed_inputs, monkeypatch, capsys, change, expected
) -> None:
    approval, release, _ = governed_inputs
    code, output, error = _run(monkeypatch, capsys, _args(approval, release, **change))
    assert code == expected
    assert output.payload == b""
    message = cli.STATIC_NOT_PRODUCIBLE if expected == 2 else cli.STATIC_ERROR
    assert error == message + "\n"


def test_string_subclass_and_hostile_argument_vector_are_rejected() -> None:
    class StringSubclass(str):
        pass

    with pytest.raises(cli._InputError):
        cli._bounded_argv((StringSubclass("--help"),))
    with pytest.raises(cli._InputError):
        cli._bounded_argv(tuple("x" for _ in range(cli.MAX_ARGV_ITEMS + 1)))


@pytest.mark.parametrize(
    ("root_index", "name", "mutate"),
    [
        (
            0,
            "10-approval-outcome.json",
            lambda x: x.update(schema_version="afos.approval-governance-outcome/v0"),
        ),
        (
            1,
            "01-rule-pack-release.json",
            lambda x: x.update(schema_version="afos.rule-pack-release/v0"),
        ),
        (1, "02-executable-rule-pack.json", lambda x: x.update(assurance_level="DUAL_REVIEWED")),
        (1, "03-publication-release-outcome.json", lambda x: x.update(status="BLOCKED")),
    ],
)
def test_schema_cross_version_and_tampering_are_rejected(
    governed_inputs, monkeypatch, capsys, root_index, name, mutate
) -> None:
    approval, release, _ = governed_inputs
    root = (approval, release)[root_index]
    _replace(root, name, mutate)
    code, output, error = _run(monkeypatch, capsys, _args(approval, release))
    assert code == 1
    assert output.payload == b""
    assert error == cli.STATIC_ERROR + "\n"


def test_hash_coherent_approval_tampering_is_rejected(governed_inputs, monkeypatch, capsys) -> None:
    approval, release, _ = governed_inputs
    persisted = json.loads((approval / "10-approval-outcome.json").read_bytes())
    record = release_fixture.ApprovalGovernanceOutcome.model_validate_json(
        json.dumps(persisted)
    ).approval_record
    assert record is not None
    hostile = release_fixture._rehash_record(record, recorded_by="TEST.TAMPERED.ACTOR")
    persisted["approval_record"] = hostile.model_dump(mode="json", warnings="error")
    (approval / "10-approval-outcome.json").write_bytes(_canonical(persisted))
    _manifest(approval, cli.APPROVAL_ARTIFACTS)
    code, output, error = _run(monkeypatch, capsys, _args(approval, release))
    assert (code, output.payload, error) == (1, b"", cli.STATIC_ERROR + "\n")


def test_cross_chain_approval_release_and_hybrid_children_are_rejected(
    governed_inputs, tmp_path, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs
    monkeypatch.setitem(
        release_fixture.UPSTREAM_METADATA,
        "candidate_id",
        "IT.PIE.VDPMI2026.0.2.1.PUBLICATION-CANDIDATE.OTHER.TEST",
    )
    other_approval = tmp_path / "approval-OTHER-TEST"
    other_chain = release_fixture._approval_directory(other_approval)
    other_release = tmp_path / "release-OTHER-TEST"
    other_outcome = _release_directory(other_release, other_approval, other_chain)
    assert other_outcome.rule_pack_release is not None
    assert governed_inputs[2].rule_pack_release is not None
    assert (
        other_outcome.rule_pack_release.release_id
        == governed_inputs[2].rule_pack_release.release_id
    )
    assert (
        other_outcome.rule_pack_release.release_sha256
        != governed_inputs[2].rule_pack_release.release_sha256
    )
    code, output, error = _run(monkeypatch, capsys, _args(approval, other_release))
    assert (code, output.payload, error) == (1, b"", cli.STATIC_ERROR + "\n")

    hybrid = tmp_path / "release-HYBRID-TEST"
    hybrid.mkdir()
    for name in cli.RELEASE_ARTIFACTS:
        source = other_release if name == "02-executable-rule-pack.json" else release
        (hybrid / name).write_bytes((source / name).read_bytes())
    _manifest(hybrid, cli.RELEASE_ARTIFACTS)
    code, output, error = _run(monkeypatch, capsys, _args(approval, hybrid))
    assert (code, output.payload, error) == (1, b"", cli.STATIC_ERROR + "\n")


def test_directory_replacement_after_replay_is_rejected(
    governed_inputs, tmp_path, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs
    original = cli._replay_approval

    def replacing(*args, **kwargs):
        record = original(*args, **kwargs)
        backup = tmp_path / "approval-REPLACED-TEST"
        approval.rename(backup)
        approval.mkdir()
        return record

    monkeypatch.setattr(cli, "_replay_approval", replacing)
    code, output, error = _run(monkeypatch, capsys, _args(approval, release))
    assert (code, output.payload, error) == (1, b"", cli.STATIC_ERROR + "\n")


@pytest.mark.parametrize(
    "payload",
    [
        b"\xef\xbb\xbf{}",
        b'{"schema_version":"x","schema_version":"x"}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":1e999}',
        b"{} trailing",
        b"{}{}",
    ],
)
def test_restricted_json_rejects_hostile_payloads(payload) -> None:
    with pytest.raises(cli._InputError):
        cli._restricted_json(payload)


def test_inventory_missing_extra_and_casefold_duplicate(governed_inputs) -> None:
    approval, _, _ = governed_inputs
    missing = approval / cli.APPROVAL_ARTIFACTS[0]
    missing.unlink()
    with pytest.raises(cli._InputError):
        cli._read_directory(
            approval,
            cli.APPROVAL_NAMES,
            artifacts=cli.APPROVAL_ARTIFACTS,
            cumulative_limit=cli.MAX_APPROVAL_DIRECTORY_BYTES,
        )
    missing.write_bytes(b"{}")
    (approval / "EXTRA.TEST").write_bytes(b"")
    with pytest.raises(cli._InputError):
        cli._read_directory(
            approval,
            cli.APPROVAL_NAMES,
            artifacts=cli.APPROVAL_ARTIFACTS,
            cumulative_limit=cli.MAX_APPROVAL_DIRECTORY_BYTES,
        )
    (approval / "EXTRA.TEST").unlink()
    (approval / "sha256sums.TXT").write_bytes(b"")
    with pytest.raises(cli._InputError):
        cli._read_directory(
            approval,
            cli.APPROVAL_NAMES,
            artifacts=cli.APPROVAL_ARTIFACTS,
            cumulative_limit=cli.MAX_APPROVAL_DIRECTORY_BYTES,
        )


def test_manifest_bom_and_digest_mismatch_are_rejected(governed_inputs) -> None:
    _, release, _ = governed_inputs
    manifest = release / "SHA256SUMS.txt"
    original = manifest.read_bytes()
    manifest.write_bytes(b"\xef\xbb\xbf" + original)
    with pytest.raises(cli._InputError):
        cli._read_directory(
            release,
            cli.RELEASE_NAMES,
            artifacts=cli.RELEASE_ARTIFACTS,
            cumulative_limit=cli.MAX_RELEASE_DIRECTORY_BYTES,
        )
    manifest.write_bytes(original.replace(b"a", b"b", 1))
    with pytest.raises(cli._InputError):
        cli._read_directory(
            release,
            cli.RELEASE_NAMES,
            artifacts=cli.RELEASE_ARTIFACTS,
            cumulative_limit=cli.MAX_RELEASE_DIRECTORY_BYTES,
        )


def test_manifest_rejects_mixed_line_endings_and_json_reformatting(
    governed_inputs,
) -> None:
    approval, release, _ = governed_inputs
    manifest = release / "SHA256SUMS.txt"
    lines = manifest.read_bytes().splitlines(keepends=True)
    manifest.write_bytes(lines[0].replace(b"\n", b"\r\n") + b"".join(lines[1:]))
    with pytest.raises(cli._InputError):
        cli._read_directory(
            release,
            cli.RELEASE_NAMES,
            artifacts=cli.RELEASE_ARTIFACTS,
            cumulative_limit=cli.MAX_RELEASE_DIRECTORY_BYTES,
        )
    candidate = approval / "01-publication-candidate.json"
    candidate.write_bytes(candidate.read_bytes() + b" ")
    _manifest(approval, cli.APPROVAL_ARTIFACTS)
    files, _ = cli._read_directory(
        approval,
        cli.APPROVAL_NAMES,
        artifacts=cli.APPROVAL_ARTIFACTS,
        cumulative_limit=cli.MAX_APPROVAL_DIRECTORY_BYTES,
    )
    with pytest.raises(cli._InputError):
        cli._parse_approval(files)


def test_inherited_approval_json_accepts_only_canonical_crlf_termination(
    governed_inputs,
) -> None:
    approval, _, _ = governed_inputs
    content = (approval / "01-publication-candidate.json").read_bytes()
    crlf = content[:-1] + b"\r\n"
    value = cli._model(cli.PublicationCandidate, crlf, "afos.publication-candidate/v0")
    assert cli._canonical_json(value) == content
    with pytest.raises(cli._InputError):
        cli._model(
            cli.PublicationCandidate,
            content[:-1] + b" \r\n",
            "afos.publication-candidate/v0",
        )


def test_restricted_json_rejects_partial_and_excessive_depth() -> None:
    bounded_depth_attack = b'{"x":' + b"[" * 101 + b"0" + b"]" * 101 + b"}"
    for payload in (
        b'{"x":',
        b"{" * 2_000 + b"}" * 2_000,
        bounded_depth_attack,
    ):
        with pytest.raises(cli._InputError):
            cli._restricted_json(payload)


def test_symlink_reparse_hardlink_and_identity_mismatch(
    governed_inputs, tmp_path, monkeypatch
) -> None:
    _, release, _ = governed_inputs
    target = release / cli.RELEASE_ARTIFACTS[0]
    link = tmp_path / "link.TEST"
    try:
        link.symlink_to(target)
        with pytest.raises(cli._InputError):
            cli._validate_path(link, directory=False)
    except OSError:
        pass
    metadata = target.lstat()
    monkeypatch.setattr(cli, "_is_link_or_reparse", lambda _value: True)
    with pytest.raises(cli._InputError):
        cli._validate_path(target, directory=False)
    monkeypatch.undo()
    hostile = SimpleNamespace(
        st_mode=metadata.st_mode,
        st_dev=metadata.st_dev,
        st_ino=metadata.st_ino,
        st_nlink=2,
        st_size=metadata.st_size,
        st_mtime=metadata.st_mtime,
        st_ctime=metadata.st_ctime,
    )
    monkeypatch.setattr(Path, "lstat", lambda self: hostile if self == target else os.lstat(self))
    with pytest.raises(cli._InputError):
        cli._validate_path(target, directory=False)


def test_descriptor_closed_single_open_and_race_rejected(governed_inputs, monkeypatch) -> None:
    _, release, _ = governed_inputs
    target = release / cli.RELEASE_ARTIFACTS[0]
    initial = target.lstat()
    original_open, original_close, original_fstat = os.open, os.close, os.fstat
    calls = {"open": 0, "close": 0}

    def counted_open(path, flags):
        calls["open"] += 1
        assert flags & (os.O_WRONLY | os.O_RDWR) == 0
        return original_open(path, flags)

    def counted_close(descriptor):
        calls["close"] += 1
        return original_close(descriptor)

    monkeypatch.setattr(cli.os, "open", counted_open)
    monkeypatch.setattr(cli.os, "close", counted_close)
    assert cli._read_once(target, initial, cli.MAX_JSON_BYTES)
    assert calls == {"open": 1, "close": 1}
    monkeypatch.setattr(
        cli.os,
        "fstat",
        lambda descriptor: SimpleNamespace(
            **{
                **{
                    name: getattr(original_fstat(descriptor), name)
                    for name in ("st_mode", "st_dev", "st_nlink", "st_size", "st_mtime", "st_ctime")
                },
                "st_ino": original_fstat(descriptor).st_ino + 1,
            }
        ),
    )
    with pytest.raises(cli._InputError):
        cli._read_once(target, initial, cli.MAX_JSON_BYTES)
    assert calls["close"] == 2


def test_size_limits_exact_plus_one_and_stdout_failures(
    governed_inputs, monkeypatch, capsys
) -> None:
    _, release, _ = governed_inputs
    target = release / cli.RELEASE_ARTIFACTS[0]
    initial = target.lstat()
    size = initial.st_size
    assert cli._read_once(target, initial, size)
    with pytest.raises(cli._InputError):
        cli._read_once(target, initial, size - 1)
    monkeypatch.setattr(cli, "MAX_STDOUT_BYTES", 1)
    approval = governed_inputs[0]
    code, output, error = _run(monkeypatch, capsys, _args(approval, release))
    assert (code, output.payload, error) == (1, b"", cli.STATIC_ERROR + "\n")


def test_short_or_failed_stdout_write_is_sanitized(governed_inputs, monkeypatch, capsys) -> None:
    approval, release, _ = governed_inputs
    for mode in ("short", "raise"):
        code, output, error = _run(monkeypatch, capsys, _args(approval, release), mode)
        assert code == 1
        assert output.calls == 1
        assert "SENSITIVE" not in error
        assert error == cli.STATIC_ERROR + "\n"


def test_none_write_is_failure_and_flush_is_not_an_application_boundary(
    governed_inputs, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs
    code, output, error = _run(monkeypatch, capsys, _args(approval, release), "none")
    assert code == 1
    assert output.calls == 1
    assert error == cli.STATIC_ERROR + "\n"
    code, output, error = _run(monkeypatch, capsys, _args(approval, release))
    assert (code, output.calls, output.flush_calls, error) == (0, 1, 0, "")


def test_expensive_boundaries_are_once_and_never_called_for_invalid_argv(
    governed_inputs, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs
    names = (
        "build_piemonte_publication_readiness",
        "evaluate_piemonte_publication_approval",
        "build_publication_release_v1",
    )
    calls = dict.fromkeys(names, 0)
    for name in names:
        original = getattr(cli, name)

        def counted(*args, _name=name, _original=original, **kwargs):
            calls[_name] += 1
            return _original(*args, **kwargs)

        monkeypatch.setattr(cli, name, counted)
    code, _, _ = _run(monkeypatch, capsys, ("--unknown", "SENSITIVE"))
    assert code == 1
    assert calls == dict.fromkeys(names, 0)
    code, _, _ = _run(monkeypatch, capsys, _args(approval, release))
    assert code == 0
    assert calls == dict.fromkeys(names, 1)


def test_hostile_hash_and_serializer_fail_before_stdout(
    governed_inputs, monkeypatch, capsys
) -> None:
    approval, release, _ = governed_inputs

    def hostile(*args, **kwargs):
        del args, kwargs
        raise RuntimeError("SENSITIVE HASH OR SERIALIZER")

    monkeypatch.setattr(cli, "registry_entry_v1_record_sha256", hostile)
    code, output, error = _run(monkeypatch, capsys, _args(approval, release))
    assert (code, output.payload, error) == (1, b"", cli.STATIC_ERROR + "\n")


def test_model_construct_and_hostile_objects_are_rejected() -> None:
    hostile = RulePackReleaseRegistryV1.model_construct(
        registry_id=TEST_REGISTRY_ID, entries=(), registry_sha256="0" * 64
    )
    with pytest.raises(cli._InputError):
        cli._round_trip(RulePackReleaseRegistryV1, hostile)

    class Hostile:
        @property
        def model_dump(self):
            raise AssertionError("hostile property")

    with pytest.raises(cli._InputError):
        cli._round_trip(RulePackReleaseRegistryV1, Hostile())


def test_v0_registry_is_rejected_by_governed_loader(tmp_path) -> None:
    path = tmp_path / "v0.TEST.json"
    path.write_bytes(b'{"schema_version":"afos.rule-pack-release-registry/v0"}')
    with pytest.raises(RegistryAdapterError):
        load_governed_release_registry_json_file(path)


def test_governed_fixture_bytes_match_fresh_builder_and_isolate_mutations(
    tmp_path, _governed_files
) -> None:
    approval_files, release_files, outcome_json = _governed_files
    fresh_approval, fresh_release = tmp_path / "fresh-approval", tmp_path / "fresh-release"
    chain = release_fixture._approval_directory(fresh_approval)
    fresh_outcome = _release_directory(fresh_release, fresh_approval, chain)
    assert release_fixture._snapshot_files(fresh_approval) == approval_files
    assert release_fixture._snapshot_files(fresh_release) == release_files
    assert _canonical(fresh_outcome) == outcome_json

    first_parent, second_parent = tmp_path / "first", tmp_path / "second"
    first_parent.mkdir()
    second_parent.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        first = governed_inputs.__wrapped__(first_parent, patch, _governed_files)
    assert first[2].rule_pack_release is not None
    # Even mutation bypassing a frozen model must not contaminate the next input.
    first[2].rule_pack_release.__dict__["release_id"] = "HOSTILE.MUTATION"
    (first[0] / approval_files[0][0]).write_bytes(b"hostile")
    (first[1] / "SHA256SUMS.txt").unlink()
    with pytest.MonkeyPatch.context() as patch:
        second = governed_inputs.__wrapped__(second_parent, patch, _governed_files)

    assert not (first[0] / approval_files[0][0]).samefile(second[0] / approval_files[0][0])
    assert not (first[1] / release_files[0][0]).samefile(second[1] / release_files[0][0])
    assert release_fixture._snapshot_files(second[0]) == approval_files
    assert release_fixture._snapshot_files(second[1]) == release_files
    assert second[2] is not first[2]
    assert second[2].rule_pack_release is not first[2].rule_pack_release
    assert second[2].executable_rule_pack is not first[2].executable_rule_pack
    assert _canonical(second[2]) == outcome_json == _canonical(fresh_outcome)
