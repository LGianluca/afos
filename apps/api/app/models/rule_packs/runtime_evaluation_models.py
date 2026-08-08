from __future__ import annotations

import hmac
from datetime import date
from enum import StrEnum
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from afos_api.rule_packs.release_models import (
    IDENTIFIER_PATTERN,
    MAX_RULES,
    RULE_ID_PATTERN,
    SEMVER_PATTERN,
    SHA256_PATTERN,
)
from afos_api.rules import engine as rule_engine
from afos_api.rules.models import AggregateResult, EvaluationContext, RuleResult

RUNTIME_CONTRACT_VERSION = "afos.executable-rule-pack-runtime-evaluation/v0"
MAX_BLOCKING_FINDINGS = 20
MAX_RUNTIME_FACTS = 1000
MAX_RUNTIME_OBSERVATIONS = 10000
MAX_RUNTIME_EVIDENCE_IDS = 10000
EvidenceIdentifier = Annotated[str, Field(pattern=IDENTIFIER_PATTERN, min_length=1, max_length=100)]


class RuntimeEvaluationModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, strict=True, revalidate_instances="always"
    )
    __test__: ClassVar[bool] = False


class RuntimeEvaluationStatus(StrEnum):
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"


class RuntimeEvaluationBlockingReasonCode(StrEnum):
    INPUT_EXECUTABLE_RULE_PACK_INCOHERENT = "INPUT_EXECUTABLE_RULE_PACK_INCOHERENT"
    INPUT_FACT_SET_INCOHERENT = "INPUT_FACT_SET_INCOHERENT"
    INPUT_EVALUATION_CONTEXT_INCOHERENT = "INPUT_EVALUATION_CONTEXT_INCOHERENT"
    INPUT_FACT_SET_LIMIT_EXCEEDED = "INPUT_FACT_SET_LIMIT_EXCEEDED"
    EVIDENCE_ID_COLLISION = "EVIDENCE_ID_COLLISION"
    RULE_EVALUATION_FAILED = "RULE_EVALUATION_FAILED"
    RULE_RESULT_BINDING_MISMATCH = "RULE_RESULT_BINDING_MISMATCH"
    AGGREGATION_FAILED = "AGGREGATION_FAILED"
    AGGREGATE_RESULT_MISMATCH = "AGGREGATE_RESULT_MISMATCH"
    REPORT_BUILD_FAILED = "REPORT_BUILD_FAILED"


BLOCKING_MESSAGES = {
    RuntimeEvaluationBlockingReasonCode.INPUT_EXECUTABLE_RULE_PACK_INCOHERENT: (
        "executable rule pack input is not coherent"
    ),
    RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_INCOHERENT: (
        "fact set input is not coherent"
    ),
    RuntimeEvaluationBlockingReasonCode.INPUT_EVALUATION_CONTEXT_INCOHERENT: (
        "evaluation context input is not coherent"
    ),
    RuntimeEvaluationBlockingReasonCode.INPUT_FACT_SET_LIMIT_EXCEEDED: (
        "fact set input exceeds runtime limits"
    ),
    RuntimeEvaluationBlockingReasonCode.EVIDENCE_ID_COLLISION: (
        "evidence identifiers are not globally unique"
    ),
    RuntimeEvaluationBlockingReasonCode.RULE_EVALUATION_FAILED: (
        "rule evaluation did not complete"
    ),
    RuntimeEvaluationBlockingReasonCode.RULE_RESULT_BINDING_MISMATCH: (
        "rule result does not match its runtime binding"
    ),
    RuntimeEvaluationBlockingReasonCode.AGGREGATION_FAILED: (
        "rule result aggregation did not complete"
    ),
    RuntimeEvaluationBlockingReasonCode.AGGREGATE_RESULT_MISMATCH: (
        "aggregate result does not match evaluated rules"
    ),
    RuntimeEvaluationBlockingReasonCode.REPORT_BUILD_FAILED: (
        "runtime evaluation report construction did not complete"
    ),
}


class EvaluatedRuleIdentity(RuntimeEvaluationModel):
    rule_id: str = Field(pattern=RULE_ID_PATTERN, max_length=100)
    rule_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    executable_rule_sha256: str = Field(pattern=SHA256_PATTERN)


class RuntimeEvaluationReport(RuntimeEvaluationModel):
    schema_version: Literal["afos.runtime-evaluation-report/v0"] = (
        "afos.runtime-evaluation-report/v0"
    )
    runtime_contract_version: Literal[RUNTIME_CONTRACT_VERSION] = RUNTIME_CONTRACT_VERSION
    release_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    release_sha256: str = Field(pattern=SHA256_PATTERN)
    pack_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    pack_version: str = Field(pattern=SEMVER_PATTERN, max_length=100)
    measure_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    measure_version: str = Field(min_length=1, max_length=100)
    executable_catalog_sha256: str = Field(pattern=SHA256_PATTERN)
    executable_rule_pack_sha256: str = Field(pattern=SHA256_PATTERN)
    evaluation_id: str = Field(pattern=IDENTIFIER_PATTERN, max_length=100)
    as_of: date
    fact_set_sha256: str = Field(pattern=SHA256_PATTERN)
    available_evidence_ids: tuple[EvidenceIdentifier, ...] = Field(
        max_length=MAX_RUNTIME_EVIDENCE_IDS
    )
    evaluated_rules: tuple[EvaluatedRuleIdentity, ...] = Field(min_length=1, max_length=MAX_RULES)
    rule_results: tuple[RuleResult, ...] = Field(min_length=1, max_length=MAX_RULES)
    aggregate_result: AggregateResult
    runtime_evaluation_report_sha256: str = Field(pattern=SHA256_PATTERN)

    @field_validator("measure_version")
    @classmethod
    def require_non_blank_measure_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("measure version cannot be blank")
        return value

    @field_validator("available_evidence_ids")
    @classmethod
    def validate_evidence_snapshot(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if value != tuple(sorted(set(value))) or any(not item.strip() for item in value):
            raise ValueError("available evidence identifiers must be non-blank, unique, sorted")
        return value

    @model_validator(mode="after")
    def validate_report(self) -> RuntimeEvaluationReport:
        from afos_api.rule_packs.runtime_evaluation_hashes import (
            runtime_evaluation_report_sha256,
        )

        identity_keys = tuple((item.rule_id, item.rule_version) for item in self.evaluated_rules)
        result_keys = tuple((item.rule_id, item.rule_version) for item in self.rule_results)
        if identity_keys != tuple(sorted(identity_keys)) or len(set(identity_keys)) != len(
            identity_keys
        ):
            raise ValueError("evaluated rule identities must be unique and ordered")
        if len({item.rule_id for item in self.evaluated_rules}) != len(self.evaluated_rules):
            raise ValueError("evaluated rule IDs must be unique")
        if result_keys != identity_keys:
            raise ValueError("rule results must match the evaluated rule catalog")
        if any(
            item.evaluation_id != self.evaluation_id or item.as_of != self.as_of
            for item in self.rule_results
        ):
            raise ValueError("rule results must match the evaluation context")
        available = set(self.available_evidence_ids)
        if any(
            not (
                set(item.applicability_evidence_ids)
                | set(item.used_evidence_ids)
                | set(item.conflicting_evidence_ids)
            ).issubset(available)
            for item in self.rule_results
        ):
            raise ValueError("rule result evidence must be available")
        context = EvaluationContext(as_of=self.as_of, evaluation_id=self.evaluation_id)
        replayed = rule_engine.aggregate_results(self.rule_results, context)
        if replayed != self.aggregate_result:
            raise ValueError("aggregate result does not match rule results")
        # Subclasses add their own domain-separated hash contract after reusing
        # these semantic consistency checks. The v0 validator remains exact.
        if type(self) is RuntimeEvaluationReport and not hmac.compare_digest(
            runtime_evaluation_report_sha256(self), self.runtime_evaluation_report_sha256
        ):
            raise ValueError("runtime evaluation report hash mismatch")
        return self


class RuntimeEvaluationBlockingFinding(RuntimeEvaluationModel):
    reason_code: RuntimeEvaluationBlockingReasonCode
    message: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_static_message(self) -> RuntimeEvaluationBlockingFinding:
        if self.message != BLOCKING_MESSAGES[self.reason_code]:
            raise ValueError("runtime evaluation blocking message must be static")
        return self


def blocking_finding_sort_key(
    item: RuntimeEvaluationBlockingFinding,
) -> tuple[str]:
    return (item.reason_code.value,)


class RuntimeEvaluationOutcome(RuntimeEvaluationModel):
    schema_version: Literal["afos.runtime-evaluation-outcome/v0"] = (
        "afos.runtime-evaluation-outcome/v0"
    )
    status: RuntimeEvaluationStatus
    report: RuntimeEvaluationReport | None
    blocking_findings: tuple[RuntimeEvaluationBlockingFinding, ...] = Field(
        max_length=MAX_BLOCKING_FINDINGS
    )

    @model_validator(mode="after")
    def validate_outcome(self) -> RuntimeEvaluationOutcome:
        ordered = tuple(sorted(set(self.blocking_findings), key=blocking_finding_sort_key))
        if self.blocking_findings != ordered:
            raise ValueError("blocking findings must be unique and ordered")
        if self.status is RuntimeEvaluationStatus.COMPLETED:
            if self.report is None or self.blocking_findings:
                raise ValueError("completed outcome requires only a report")
        elif self.report is not None or not self.blocking_findings:
            raise ValueError("blocked outcome requires only blocking findings")
        return self
