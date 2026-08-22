from __future__ import annotations

import argparse
import codecs
import http.client
import json
import math
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

from pydantic import BaseModel

from app.api.lib.errors import API_ERROR_MESSAGES, ApiError, ApiErrorCode
from app.api.schemas.system import HealthResponse
from app.api.v2.schemas.pre_eligibility import GovernedPreEligibilityApiRequest
from app.models.approval_governance import AssuranceLevel
from app.models.case_intake import (
    CasePreparationStatus,
    PreEligibilityCaseIntakeV0,
    PreEligibilityCaseSnapshot,
)
from app.models.registry_backed_pre_eligibility import RegistryBackedPreEligibilityStatus
from app.models.rule_packs import IDENTIFIER_PATTERN
from app.rule_packs.case_intake import prepare_pre_eligibility_case
from app.rule_packs.case_intake_hashes import case_snapshot_sha256
from app.rule_packs.pre_eligibility_governance import (
    PreEligibilityDossierV1,
    PreEligibilityEvaluationV1,
    pre_eligibility_dossier_v1_sha256,
    pre_eligibility_evaluation_v1_sha256,
    render_pre_eligibility_dossier_markdown_v1,
)
from app.rule_packs.release_registry_governance import (
    RulePackReleaseResolutionRecordV1,
    resolution_v1_record_sha256,
)
from app.rule_packs.runtime_evaluation_governance import (
    runtime_evaluation_report_v1_sha256,
)
from app.rule_packs.validator import validate_draft_rule_pack
from app.services.workflows.governed_pre_eligibility import GovernedPreEligibilityOutcome

MAX_ARGV_ITEMS = 18
MAX_ARGUMENT_CHARS = 2_048
MAX_PATH_CHARS = 1_024
MAX_IDENTIFIER_CHARS = 100
MAX_REQUEST_BYTES = 1_048_576
MAX_RESPONSE_BYTES = 1_048_576
MAX_JSON_DEPTH = 100
MAX_JSON_NODES = 100_000
MAX_MARKDOWN_BYTES = 200_000
MAX_STDOUT_BYTES = 512

_SUCCESS_TEMPLATE = (
    "AFOS_GOVERNED_V2_SMOKE PASS health=OK v1=UNAVAILABLE "
    "v2_validation=OK case=READY missing_fact_paths={missing} "
    "workflow=COMPLETED assurance=HUMAN_CONFIRMED\n"
)
_ERRORS = {
    "ARGUMENTS": "AFOS_GOVERNED_V2_SMOKE ERROR ARGUMENTS",
    "RULE_PACK": "AFOS_GOVERNED_V2_SMOKE ERROR RULE_PACK",
    "CASE_PREPARATION": "AFOS_GOVERNED_V2_SMOKE ERROR CASE_PREPARATION",
    "TRANSPORT": "AFOS_GOVERNED_V2_SMOKE ERROR TRANSPORT",
    "TIMEOUT": "AFOS_GOVERNED_V2_SMOKE ERROR TIMEOUT",
    "RESPONSE_SECURITY": "AFOS_GOVERNED_V2_SMOKE ERROR RESPONSE_SECURITY",
    "SERIALIZATION": "AFOS_GOVERNED_V2_SMOKE ERROR SERIALIZATION",
    "OUTPUT": "AFOS_GOVERNED_V2_SMOKE ERROR OUTPUT",
    "INTERNAL": "AFOS_GOVERNED_V2_SMOKE ERROR INTERNAL",
    "AFOS_CONTRACT": "AFOS_GOVERNED_V2_SMOKE ERROR AFOS_CONTRACT",
}


class _LocalFailure(Exception):
    def __init__(self, reason: str):
        self.reason = reason


class _ContractFailure(Exception):
    pass


class _DuplicateKeyError(ValueError):
    pass


class _StaticArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        del message
        raise _LocalFailure("ARGUMENTS")


@dataclass(frozen=True, slots=True)
class _Origin:
    host: str
    port: int


@dataclass(frozen=True, slots=True)
class _Arguments:
    pack_root: Path
    origin: _Origin
    case_id: str
    applicant_id: str
    project_id: str
    as_of: date
    prepared_at: str
    prepared_by: str
    timeout_seconds: int


@dataclass(frozen=True, slots=True)
class _HttpResponse:
    status: int
    body: bytes


def _parser() -> argparse.ArgumentParser:
    parser = _StaticArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--applicant-id", required=True)
    parser.add_argument("--project-id", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--prepared-at", required=True)
    parser.add_argument("--prepared-by", required=True)
    parser.add_argument("--timeout-seconds", required=True)
    return parser


def _bounded_argv(argv: tuple[str, ...] | None) -> tuple[str, ...]:
    supplied: object = tuple(sys.argv[1:]) if argv is None else argv
    if type(supplied) is not tuple or len(supplied) != MAX_ARGV_ITEMS:
        raise _LocalFailure("ARGUMENTS")
    if any(
        type(item) is not str
        or not item
        or len(item) > MAX_ARGUMENT_CHARS
        or item != item.strip()
        or any(ord(character) < 32 or ord(character) == 127 for character in item)
        for item in supplied
    ):
        raise _LocalFailure("ARGUMENTS")
    flags = supplied[::2]
    if any(not item.startswith("--") for item in flags) or len(set(flags)) != len(flags):
        raise _LocalFailure("ARGUMENTS")
    return supplied


def _arguments(argv: tuple[str, ...] | None) -> _Arguments:
    supplied = _bounded_argv(argv)
    try:
        parsed = _parser().parse_args(supplied)
        identifiers = (parsed.case_id, parsed.applicant_id, parsed.project_id, parsed.prepared_by)
        if any(
            type(value) is not str or not 1 <= len(value) <= MAX_IDENTIFIER_CHARS
            for value in identifiers
        ):
            raise ValueError
        if type(parsed.pack_root) is not str or not 1 <= len(parsed.pack_root) <= MAX_PATH_CHARS:
            raise ValueError
        pack_root = Path(parsed.pack_root)
        if not pack_root.is_absolute():
            raise ValueError
        as_of = date.fromisoformat(parsed.as_of)
        if as_of.isoformat() != parsed.as_of:
            raise ValueError
        timeout = int(parsed.timeout_seconds)
        if str(timeout) != parsed.timeout_seconds or not 1 <= timeout <= 30:
            raise ValueError
        if any(re.fullmatch(IDENTIFIER_PATTERN, value) is None for value in identifiers):
            raise ValueError
        prepared = datetime.fromisoformat(parsed.prepared_at.replace("Z", "+00:00"))
        if (
            prepared.utcoffset() is None
            or prepared.utcoffset().total_seconds() != 0
            or prepared.strftime("%Y-%m-%dT%H:%M:%SZ") != parsed.prepared_at
        ):
            raise ValueError
        return _Arguments(
            pack_root=pack_root,
            origin=_origin(parsed.base_url),
            case_id=parsed.case_id,
            applicant_id=parsed.applicant_id,
            project_id=parsed.project_id,
            as_of=as_of,
            prepared_at=parsed.prepared_at,
            prepared_by=parsed.prepared_by,
            timeout_seconds=timeout,
        )
    except _LocalFailure:
        raise
    except Exception:
        raise _LocalFailure("ARGUMENTS") from None


def _origin(value: object) -> _Origin:
    if (
        type(value) is not str
        or not value
        or value != value.strip()
        or not value.isascii()
        or "%" in value
        or "\\" in value
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise _LocalFailure("ARGUMENTS")
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "http"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.path
            or parsed.hostname not in {"127.0.0.1", "::1"}
            or parsed.port is None
            or not 1 <= parsed.port <= 65_535
        ):
            raise ValueError
        expected = (
            f"http://127.0.0.1:{parsed.port}"
            if parsed.hostname == "127.0.0.1"
            else f"http://[::1]:{parsed.port}"
        )
        if value != expected:
            raise ValueError
        return _Origin(host=parsed.hostname, port=parsed.port)
    except Exception:
        raise _LocalFailure("ARGUMENTS") from None


def _prepare_case(args: _Arguments) -> PreEligibilityCaseSnapshot:
    try:
        draft = validate_draft_rule_pack(args.pack_root)
    except Exception:
        raise _LocalFailure("RULE_PACK") from None
    manifest = draft.manifest
    digest = draft.report.pack_semantic_sha256
    if (
        manifest is None
        or digest is None
        or not draft.report.is_structurally_valid
        or draft.report.error_count != 0
    ):
        raise _LocalFailure("RULE_PACK")
    try:
        intake = PreEligibilityCaseIntakeV0(
            case_id=args.case_id,
            applicant_id=args.applicant_id,
            project_id=args.project_id,
            pack_id=manifest.pack_id,
            pack_version=manifest.pack_version,
            pack_semantic_sha256=digest,
            as_of=args.as_of,
            prepared_at=args.prepared_at,
            prepared_by=args.prepared_by,
            documents=(),
            facts=(),
        )
        outcome = prepare_pre_eligibility_case(draft, intake)
    except Exception:
        raise _LocalFailure("CASE_PREPARATION") from None
    if outcome.status is not CasePreparationStatus.READY or outcome.snapshot is None:
        raise _LocalFailure("CASE_PREPARATION")
    try:
        snapshot = PreEligibilityCaseSnapshot.model_validate_json(
            outcome.snapshot.model_dump_json(), strict=True
        )
    except Exception:
        raise _LocalFailure("CASE_PREPARATION") from None
    return snapshot


def _json_bytes(value: object) -> bytes:
    try:
        content = json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8", errors="strict")
    except Exception:
        raise _LocalFailure("SERIALIZATION") from None
    if len(content) > MAX_REQUEST_BYTES:
        raise _LocalFailure("SERIALIZATION")
    return content


def _request(
    args: _Arguments,
    method: str,
    path: str,
    body: bytes | None = None,
) -> _HttpResponse:
    connection: http.client.HTTPConnection | None = None
    try:
        connection = http.client.HTTPConnection(
            args.origin.host,
            args.origin.port,
            timeout=args.timeout_seconds,
        )
        headers = {"Accept": "application/json", "Connection": "close"}
        if body is not None:
            if len(body) > MAX_REQUEST_BYTES:
                raise _LocalFailure("SERIALIZATION")
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        if 300 <= response.status <= 399:
            raise _LocalFailure("RESPONSE_SECURITY")
        headers_list = response.getheaders()
        content_types = [value for name, value in headers_list if name.lower() == "content-type"]
        lengths = [value for name, value in headers_list if name.lower() == "content-length"]
        transfer_encodings = [
            value for name, value in headers_list if name.lower() == "transfer-encoding"
        ]
        if len(content_types) != 1 or not _json_content_type(content_types[0]):
            raise _LocalFailure("RESPONSE_SECURITY")
        if transfer_encodings and (
            len(transfer_encodings) != 1
            or transfer_encodings[0].strip().lower() != "chunked"
            or lengths
        ):
            raise _LocalFailure("RESPONSE_SECURITY")
        declared_length: int | None = None
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdecimal():
                raise _LocalFailure("RESPONSE_SECURITY")
            declared_length = int(lengths[0])
            if declared_length > MAX_RESPONSE_BYTES:
                raise _LocalFailure("RESPONSE_SECURITY")
        content = response.read(MAX_RESPONSE_BYTES + 1)
        if len(content) > MAX_RESPONSE_BYTES or (
            declared_length is not None and declared_length != len(content)
        ):
            raise _LocalFailure("RESPONSE_SECURITY")
        return _HttpResponse(status=response.status, body=content)
    except _LocalFailure:
        raise
    except TimeoutError:
        raise _LocalFailure("TIMEOUT") from None
    except (OSError, http.client.HTTPException):
        raise _LocalFailure("TRANSPORT") from None
    except Exception:
        raise _LocalFailure("INTERNAL") from None
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def _json_content_type(value: object) -> bool:
    if type(value) is not str:
        return False
    parts = value.split(";")
    if parts[0].strip().lower() != "application/json":
        return False
    if len(parts) == 1:
        return True
    if len(parts) != 2 or "=" not in parts[1]:
        return False
    name, charset = parts[1].split("=", 1)
    return name.strip().lower() == "charset" and charset.strip().lower() == "utf-8"


def _unique_object(pairs: Iterable[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if type(key) is not str or key in result:
            raise _DuplicateKeyError
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    del value
    raise ValueError("non-finite number")


def _finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite number")
    return parsed


def _restricted_json(content: bytes) -> str:
    if content.startswith(codecs.BOM_UTF8):
        raise _LocalFailure("RESPONSE_SECURITY")
    try:
        text = content.decode("utf-8", errors="strict")
        parsed = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
        )
        if type(parsed) is not dict:
            raise ValueError
        pending: list[tuple[object, int]] = [(parsed, 0)]
        visited = 0
        while pending:
            value, depth = pending.pop()
            visited += 1
            if visited > MAX_JSON_NODES or depth > MAX_JSON_DEPTH:
                raise ValueError
            if type(value) is dict:
                pending.extend((item, depth + 1) for item in value.values())
            elif type(value) is list:
                pending.extend((item, depth + 1) for item in value)
        return text
    except Exception:
        raise _LocalFailure("RESPONSE_SECURITY") from None


def _model(model_type: type[BaseModel], response: _HttpResponse) -> BaseModel:
    text = _restricted_json(response.body)
    try:
        value = model_type.model_validate_json(text, strict=True)
        if type(value) is not model_type:
            raise TypeError
        rebuilt = model_type.model_validate_json(
            value.model_dump_json(warnings="error"), strict=True
        )
        if type(rebuilt) is not model_type or rebuilt != value:
            raise TypeError
        return value
    except Exception:
        raise _ContractFailure from None


def _require_error(response: _HttpResponse, status: int, code: ApiErrorCode) -> None:
    if response.status != status:
        raise _ContractFailure
    value = _model(ApiError, response)
    if value != ApiError(code=code, message=API_ERROR_MESSAGES[code]):
        raise _ContractFailure


def _verify_outcome(
    response: _HttpResponse,
    snapshot: PreEligibilityCaseSnapshot,
) -> GovernedPreEligibilityOutcome:
    if response.status != 200:
        raise _ContractFailure
    value = _model(GovernedPreEligibilityOutcome, response)
    if type(value) is not GovernedPreEligibilityOutcome:
        raise _ContractFailure
    outcome = value
    resolution = outcome.resolution_record
    evaluation = outcome.evaluation
    dossier = outcome.dossier
    markdown = outcome.markdown
    if (
        outcome.status is not RegistryBackedPreEligibilityStatus.COMPLETED
        or outcome.minimum_assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
        or type(resolution) is not RulePackReleaseResolutionRecordV1
        or type(evaluation) is not PreEligibilityEvaluationV1
        or type(dossier) is not PreEligibilityDossierV1
        or type(markdown) is not str
        or not markdown
        or outcome.not_found_record is not None
        or outcome.blocking_reason is not None
        or dossier.assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
    ):
        raise _ContractFailure
    try:
        resolution_values = resolution.model_dump(mode="python", exclude={"resolution_sha256"})
        if (
            resolution.resolution_sha256 != resolution_v1_record_sha256(**resolution_values)
            or evaluation.pre_eligibility_evaluation_sha256
            != pre_eligibility_evaluation_v1_sha256(evaluation)
            or evaluation.runtime_evaluation_report.runtime_evaluation_report_sha256
            != runtime_evaluation_report_v1_sha256(evaluation.runtime_evaluation_report)
            or dossier.pre_eligibility_dossier_sha256 != pre_eligibility_dossier_v1_sha256(dossier)
            or snapshot.case_snapshot_sha256 != case_snapshot_sha256(snapshot)
        ):
            raise ValueError
        snapshot_binding = (
            snapshot.case_id,
            snapshot.applicant_id,
            snapshot.project_id,
            snapshot.measure_id,
            snapshot.measure_version,
            snapshot.pack_id,
            snapshot.pack_version,
            snapshot.pack_semantic_sha256,
            snapshot.as_of,
            snapshot.prepared_at,
            snapshot.case_snapshot_sha256,
            snapshot.fact_set_sha256,
            snapshot.document_catalog_sha256,
        )
        evaluation_binding = (
            evaluation.case_id,
            evaluation.applicant_id,
            evaluation.project_id,
            evaluation.measure_id,
            evaluation.measure_version,
            evaluation.pack_id,
            evaluation.pack_version,
            evaluation.draft_pack_semantic_sha256,
            evaluation.as_of,
            evaluation.prepared_at,
            evaluation.case_snapshot_sha256,
            evaluation.runtime_evaluation_report.fact_set_sha256,
            dossier.document_catalog_sha256,
        )
        if snapshot_binding != evaluation_binding:
            raise ValueError
        if (
            evaluation.missing_fact_paths != snapshot.missing_fact_paths
            or evaluation.runtime_evaluation_report.evaluation_id != snapshot.case_id
            or resolution.evaluation_id != snapshot.case_id
            or resolution.as_of != snapshot.as_of
            or resolution.measure_id != snapshot.measure_id
            or resolution.measure_version != snapshot.measure_version
            or resolution.minimum_assurance_level is not AssuranceLevel.HUMAN_CONFIRMED
            or (
                resolution.pack_id,
                resolution.pack_version,
                resolution.draft_pack_semantic_sha256,
                resolution.release_id,
                resolution.release_sha256,
                resolution.executable_rule_pack_sha256,
                resolution.governance_profile,
                resolution.assurance_level,
                resolution.approval_status,
            )
            != (
                evaluation.pack_id,
                evaluation.pack_version,
                evaluation.draft_pack_semantic_sha256,
                evaluation.release_id,
                evaluation.release_sha256,
                evaluation.executable_rule_pack_sha256,
                evaluation.governance_profile,
                evaluation.assurance_level,
                evaluation.approval_status,
            )
            or (
                dossier.case_id,
                dossier.applicant_id,
                dossier.project_id,
                dossier.evaluation_id,
                dossier.measure_id,
                dossier.measure_version,
                dossier.pack_id,
                dossier.pack_version,
                dossier.release_id,
                dossier.prepared_at,
                dossier.as_of,
                dossier.pack_semantic_sha256,
                dossier.draft_pack_semantic_sha256,
                dossier.release_sha256,
                dossier.executable_rule_pack_sha256,
                dossier.fact_set_sha256,
                dossier.case_snapshot_sha256,
                dossier.pre_eligibility_evaluation_sha256,
                dossier.governance_profile,
                dossier.assurance_level,
                dossier.approval_status,
            )
            != (
                evaluation.case_id,
                evaluation.applicant_id,
                evaluation.project_id,
                evaluation.runtime_evaluation_report.evaluation_id,
                evaluation.measure_id,
                evaluation.measure_version,
                evaluation.pack_id,
                evaluation.pack_version,
                evaluation.release_id,
                evaluation.prepared_at,
                evaluation.as_of,
                snapshot.pack_semantic_sha256,
                evaluation.draft_pack_semantic_sha256,
                evaluation.release_sha256,
                evaluation.executable_rule_pack_sha256,
                evaluation.runtime_evaluation_report.fact_set_sha256,
                evaluation.case_snapshot_sha256,
                evaluation.pre_eligibility_evaluation_sha256,
                evaluation.governance_profile,
                evaluation.assurance_level,
                evaluation.approval_status,
            )
        ):
            raise ValueError
        encoded_markdown = markdown.encode("utf-8", errors="strict")
        if len(
            encoded_markdown
        ) > MAX_MARKDOWN_BYTES or markdown != render_pre_eligibility_dossier_markdown_v1(dossier):
            raise ValueError
    except Exception:
        raise _ContractFailure from None
    return outcome


def _execute(args: _Arguments, snapshot: PreEligibilityCaseSnapshot) -> str:
    health = _request(args, "GET", "/health")
    if health.status != 200:
        raise _ContractFailure
    _model(HealthResponse, health)

    legacy = _request(
        args,
        "POST",
        "/v1/pre-eligibility/dossiers",
        _json_bytes({}),
    )
    _require_error(legacy, 503, ApiErrorCode.SERVICE_UNAVAILABLE)

    invalid_v2 = _request(
        args,
        "POST",
        "/v2/pre-eligibility/dossiers",
        _json_bytes(
            {
                "schema_version": "afos.pre-eligibility-api-request/v1",
                "snapshot": {},
            }
        ),
    )
    _require_error(invalid_v2, 400, ApiErrorCode.INVALID_REQUEST)

    envelope = GovernedPreEligibilityApiRequest(snapshot=snapshot)
    valid_v2 = _request(
        args,
        "POST",
        "/v2/pre-eligibility/dossiers",
        _json_bytes(envelope.model_dump(mode="json", warnings="error")),
    )
    _verify_outcome(valid_v2, snapshot)
    return _SUCCESS_TEMPLATE.format(missing=len(snapshot.missing_fact_paths))


def _write_stdout(message: str) -> None:
    try:
        content = message.encode("utf-8", errors="strict")
        if len(content) > MAX_STDOUT_BYTES:
            raise ValueError
        stream = getattr(sys.stdout, "buffer", None)
        if stream is None:
            raise ValueError
        written = stream.write(content)
        if type(written) is not int or written != len(content):
            raise ValueError
    except Exception:
        raise _LocalFailure("OUTPUT") from None


def _write_error(reason: str) -> None:
    message = _ERRORS.get(reason, _ERRORS["INTERNAL"])
    try:
        sys.stderr.write(message + "\n")
    except Exception:
        pass


def main(argv: tuple[str, ...] | None = None) -> int:
    try:
        args = _arguments(argv)
        snapshot = _prepare_case(args)
        output = _execute(args, snapshot)
        _write_stdout(output)
        return 0
    except _ContractFailure:
        _write_error("AFOS_CONTRACT")
        return 2
    except _LocalFailure as error:
        _write_error(error.reason)
        return 1
    except Exception:
        _write_error("INTERNAL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
