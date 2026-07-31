from enum import StrEnum
from typing import Any

from pydantic import Field

from afos_api.schemas import StrictModel


class EvidenceState(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    CONFLICT = "CONFLICT"


class Operator(StrEnum):
    EQUALS = "equals"
    GTE = "gte"
    LTE = "lte"
    EXISTS = "exists"


class Rule(StrictModel):
    id: str = Field(pattern=r"^[A-Z0-9._-]+$")
    title: str
    fact_path: str
    operator: Operator
    expected: Any | None = None
    severity: str = "HARD"
    message_pass: str
    message_fail: str
    message_unknown: str


class RuleResult(StrictModel):
    rule_id: str
    state: EvidenceState
    message: str
    observed: Any | None = None
    expected: Any | None = None

