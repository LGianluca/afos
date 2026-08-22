from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.models.rules import EvidenceQualification, QualifiedEvidencePolicy
from app.rules import (
    AlwaysApplicability,
    BindingLevel,
    BooleanValue,
    DateValue,
    DecimalValue,
    EvaluationContext,
    EvidenceRef,
    EvidenceState,
    ExtractionMethod,
    Fact,
    FactSet,
    IntegerValue,
    LifecycleStatus,
    NormativeReference,
    Observation,
    Operator,
    PredicateApplicability,
    ReasonCode,
    Rule,
    RuleEvaluationStage,
    RuleMessages,
    RuleNotExecutableError,
    RuleResult,
    RuleState,
    SourceType,
    StringValue,
    aggregate_results,
    evaluate_rule,
)

CONTEXT = EvaluationContext(as_of=date(2026, 7, 31), evaluation_id="eval-001")
MESSAGES = RuleMessages(
    pass_message="Requisito soddisfatto.",
    fail="Requisito non soddisfatto.",
    unknown="Informazioni insufficienti.",
    not_applicable="Requisito non applicabile.",
    conflict="Evidenze discordanti.",
)
NORMATIVE_REFERENCE = NormativeReference(
    source_id="official-source",
    source_version="2026-01",
    locator="art.1",
)


def string_value(value: str) -> StringValue:
    return StringValue(type="string", value=value)


def integer_value(value: int) -> IntegerValue:
    return IntegerValue(type="integer", value=value)


def decimal_value(value: str) -> DecimalValue:
    return DecimalValue(type="decimal", value=value)  # type: ignore[arg-type]


def date_value(value: str) -> DateValue:
    return DateValue(type="date", value=value)  # type: ignore[arg-type]


def evidence(evidence_id: str) -> EvidenceRef:
    return EvidenceRef(
        evidence_id=evidence_id,
        source_id=f"source-{evidence_id}",
        source_type=SourceType.HUMAN_DECLARATION,
        extraction_method=ExtractionMethod.HUMAN_DECLARED,
    )


def paired_evidence(
    evidence_id: str,
    source_type: SourceType,
    extraction_method: ExtractionMethod,
) -> EvidenceRef:
    document_fields = (
        {
            "document_id": f"document-{evidence_id}",
            "document_version": "v1",
            "page": 1,
        }
        if source_type is SourceType.DOCUMENT
        else {}
    )
    return EvidenceRef(
        evidence_id=evidence_id,
        source_id=f"source-{evidence_id}",
        source_type=source_type,
        extraction_method=extraction_method,
        **document_fields,
    )


def paired_observation(
    value: object,
    evidence_id: str,
    source_type: SourceType,
    extraction_method: ExtractionMethod,
) -> Observation:
    return Observation(
        value=value,  # type: ignore[arg-type]
        evidence=paired_evidence(evidence_id, source_type, extraction_method),
        observed_at=datetime(2026, 7, 30, 12, 0, tzinfo=UTC),
        observation_version="obs-v1",
    )


def qualified_policy(
    *pairs: tuple[SourceType, ExtractionMethod],
) -> QualifiedEvidencePolicy:
    return QualifiedEvidencePolicy(
        allowed_qualifications=tuple(
            EvidenceQualification(source_type=source, extraction_method=method)
            for source, method in pairs
        )
    )


def observation(value: object, evidence_id: str = "ev-001") -> Observation:
    return Observation(
        value=value,  # type: ignore[arg-type]
        evidence=evidence(evidence_id),
        observed_at=datetime(2026, 7, 30, 12, 0, tzinfo=UTC),
        observation_version="obs-v1",
    )


def fact(path: str, *observations: Observation) -> Fact:
    return Fact(path=path, observations=tuple(observations))


def fact_set(*facts: Fact) -> FactSet:
    return FactSet(facts=tuple(facts))


def make_rule(
    *,
    operator: Operator = Operator.EQUALS,
    expected: object = None,
    fact_path: str = "company.value",
    applicability: object | None = None,
    lifecycle_status: LifecycleStatus = LifecycleStatus.APPROVED,
    binding_level: BindingLevel = BindingLevel.VALIDATED,
    normative_references: tuple[NormativeReference, ...] = (NORMATIVE_REFERENCE,),
    effective_from: date = date(2026, 1, 1),
    effective_to: date | None = None,
    requirement_evidence_policy: QualifiedEvidencePolicy | None = None,
    applicability_evidence_policy: QualifiedEvidencePolicy | None = None,
) -> Rule:
    if expected is None and operator is not Operator.EXISTS:
        expected = string_value("expected")
    return Rule(
        id="IT.PIE.TEST.001",
        rule_version="1.0.0",
        lifecycle_status=lifecycle_status,
        binding_level=binding_level,
        title="Regola sintetica di contratto",
        fact_path=fact_path,
        operator=operator,
        expected=expected,  # type: ignore[arg-type]
        applicability=applicability or AlwaysApplicability(mode="always"),  # type: ignore[arg-type]
        requirement_evidence_policy=requirement_evidence_policy,
        applicability_evidence_policy=applicability_evidence_policy,
        messages=MESSAGES,
        normative_references=normative_references,
        effective_from=effective_from,
        effective_to=effective_to,
    )


def evaluate_value(rule: Rule, value: object):
    facts = fact_set(fact(rule.fact_path, observation(value)))
    return evaluate_rule(rule, facts, CONTEXT)


@pytest.mark.parametrize(
    ("field_name", "blank_value"),
    (
        ("pass_message", ""),
        ("fail", "   "),
        ("unknown", "\t"),
        ("not_applicable", "\n"),
        ("conflict", " \t\n "),
    ),
)
def test_rule_messages_reject_blank_values(field_name: str, blank_value: str) -> None:
    payload = MESSAGES.model_dump()
    payload[field_name] = blank_value
    with pytest.raises(ValidationError):
        RuleMessages.model_validate(payload)


def test_rule_title_rejects_blank_value() -> None:
    payload = make_rule().model_dump()
    payload["title"] = " \t\n "
    with pytest.raises(ValidationError):
        Rule.model_validate(payload)


def test_observation_version_rejects_blank_value() -> None:
    payload = observation(string_value("yes")).model_dump()
    payload["observation_version"] = " \t\n "
    with pytest.raises(ValidationError):
        Observation.model_validate(payload)


@pytest.mark.parametrize("field_name", ("source_id", "source_version", "locator"))
def test_normative_reference_rejects_blank_field(field_name: str) -> None:
    payload = NORMATIVE_REFERENCE.model_dump()
    payload[field_name] = " \t\n "
    with pytest.raises(ValidationError):
        NormativeReference.model_validate(payload)


def test_required_text_is_validated_without_normalization() -> None:
    payload = make_rule().model_dump()
    payload["title"] = "  Titolo intenzionale  "
    assert Rule.model_validate(payload).title == "  Titolo intenzionale  "


def test_evidence_state_remains_alias_of_rule_state() -> None:
    assert EvidenceState is RuleState


def test_equals_string_passes() -> None:
    result = evaluate_value(make_rule(expected=string_value("yes")), string_value("yes"))
    assert result.state is RuleState.PASS
    assert result.reason_code is ReasonCode.PREDICATE_SATISFIED


def test_equals_string_fails() -> None:
    result = evaluate_value(make_rule(expected=string_value("yes")), string_value("no"))
    assert result.state is RuleState.FAIL
    assert result.reason_code is ReasonCode.PREDICATE_NOT_SATISFIED


def test_not_equals_passes() -> None:
    rule = make_rule(operator=Operator.NOT_EQUALS, expected=string_value("blocked"))
    assert evaluate_value(rule, string_value("allowed")).state is RuleState.PASS


def test_not_equals_fails() -> None:
    rule = make_rule(operator=Operator.NOT_EQUALS, expected=string_value("blocked"))
    assert evaluate_value(rule, string_value("blocked")).state is RuleState.FAIL


def test_exists_passes_with_valid_observation() -> None:
    rule = make_rule(operator=Operator.EXISTS)
    assert evaluate_value(rule, BooleanValue(type="boolean", value=False)).state is RuleState.PASS


def test_exists_with_missing_fact_is_unknown() -> None:
    result = evaluate_rule(make_rule(operator=Operator.EXISTS), FactSet(facts=()), CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.MISSING_FACT


def test_exists_with_null_observation_is_unknown() -> None:
    result = evaluate_value(make_rule(operator=Operator.EXISTS), None)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.NULL_VALUE


def test_in_passes_for_exact_typed_member() -> None:
    rule = make_rule(
        operator=Operator.IN,
        expected=(string_value("IT-21"), string_value("IT-25")),
    )
    assert evaluate_value(rule, string_value("IT-21")).state is RuleState.PASS


def test_in_fails_when_member_is_absent() -> None:
    rule = make_rule(
        operator=Operator.IN,
        expected=(string_value("IT-21"), string_value("IT-25")),
    )
    assert evaluate_value(rule, string_value("IT-32")).state is RuleState.FAIL


def test_gte_integer_passes_at_boundary() -> None:
    rule = make_rule(operator=Operator.GTE, expected=integer_value(10))
    assert evaluate_value(rule, integer_value(10)).state is RuleState.PASS


def test_lte_decimal_passes_at_boundary() -> None:
    rule = make_rule(operator=Operator.LTE, expected=decimal_value("10.00"))
    assert evaluate_value(rule, decimal_value("10.00")).state is RuleState.PASS


def test_gte_date_passes_at_boundary() -> None:
    rule = make_rule(operator=Operator.GTE, expected=date_value("2026-07-31"))
    assert evaluate_value(rule, date_value("2026-07-31")).state is RuleState.PASS


def test_lte_integer_fails_above_boundary() -> None:
    rule = make_rule(operator=Operator.LTE, expected=integer_value(10))
    assert evaluate_value(rule, integer_value(11)).state is RuleState.FAIL


def test_missing_fact_is_unknown() -> None:
    result = evaluate_rule(make_rule(), FactSet(facts=()), CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.MISSING_FACT


def test_null_observation_is_unknown() -> None:
    result = evaluate_value(make_rule(), None)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.NULL_VALUE
    assert result.used_evidence_ids == ("ev-001",)


def test_type_mismatch_is_unknown_without_conversion() -> None:
    result = evaluate_value(make_rule(expected=integer_value(10)), string_value("10"))
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.TYPE_MISMATCH


def test_boolean_is_not_treated_as_integer() -> None:
    rule = make_rule(expected=integer_value(1))
    result = evaluate_value(rule, BooleanValue(type="boolean", value=True))
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.TYPE_MISMATCH


def test_float_is_rejected_as_integer() -> None:
    with pytest.raises(ValidationError):
        IntegerValue(type="integer", value=1.0)  # type: ignore[arg-type]


def test_float_is_rejected_as_decimal() -> None:
    with pytest.raises(ValidationError):
        DecimalValue(type="decimal", value=1.0)  # type: ignore[arg-type]


def test_invalid_decimal_is_rejected() -> None:
    with pytest.raises(ValidationError):
        decimal_value("1e3")


@pytest.mark.parametrize(
    "invalid_value",
    (1, "NaN", "Infinity", Decimal("NaN"), Decimal("Infinity")),
)
def test_decimal_rejects_integer_and_non_finite_values(invalid_value: object) -> None:
    with pytest.raises(ValidationError):
        DecimalValue(type="decimal", value=invalid_value)  # type: ignore[arg-type]


def test_decimal_value_python_round_trip() -> None:
    value = DecimalValue(type="decimal", value=Decimal("1234.50"))
    assert DecimalValue.model_validate(value.model_dump()) == value


def test_decimal_value_json_round_trip() -> None:
    value = DecimalValue(type="decimal", value=Decimal("1E+3"))
    assert DecimalValue.model_validate_json(value.model_dump_json()) == value
    assert '"1000"' in value.model_dump_json()


def test_invalid_iso_date_is_rejected() -> None:
    with pytest.raises(ValidationError):
        date_value("2026-02-30")


def test_non_iso_date_string_is_rejected() -> None:
    with pytest.raises(ValidationError):
        date_value("31/07/2026")


def test_date_value_python_round_trip() -> None:
    value = DateValue(type="date", value=date(2026, 7, 31))
    assert DateValue.model_validate(value.model_dump()) == value


def test_date_value_json_round_trip() -> None:
    value = DateValue(type="date", value=date(2026, 7, 31))
    assert DateValue.model_validate_json(value.model_dump_json()) == value


def test_date_value_rejects_datetime() -> None:
    with pytest.raises(ValidationError):
        DateValue(type="date", value=datetime(2026, 7, 31, tzinfo=UTC))


def test_empty_in_expected_list_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_rule(operator=Operator.IN, expected=())


def test_heterogeneous_in_expected_list_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_rule(operator=Operator.IN, expected=(string_value("1"), integer_value(1)))


def test_ordering_string_configuration_is_rejected() -> None:
    with pytest.raises(ValidationError):
        make_rule(operator=Operator.GTE, expected=string_value("10"))


def test_observed_list_is_rejected() -> None:
    with pytest.raises(ValidationError):
        observation([string_value("one")])


def test_concordant_evidence_does_not_conflict_and_is_traced() -> None:
    company_fact = fact(
        "company.value",
        observation(string_value("yes"), "ev-002"),
        observation(string_value("yes"), "ev-001"),
    )
    result = evaluate_rule(make_rule(expected=string_value("yes")), fact_set(company_fact), CONTEXT)
    assert result.state is RuleState.PASS
    assert result.used_evidence_ids == ("ev-001", "ev-002")
    assert result.normative_references == (NORMATIVE_REFERENCE,)


def test_discordant_evidence_produces_conflict_with_all_ids() -> None:
    company_fact = fact(
        "company.value",
        observation(string_value("yes"), "ev-002"),
        observation(string_value("no"), "ev-001"),
    )
    result = evaluate_rule(make_rule(), fact_set(company_fact), CONTEXT)
    assert result.state is RuleState.CONFLICT
    assert result.reason_code is ReasonCode.EVIDENCE_CONFLICT
    assert result.conflicting_evidence_ids == ("ev-001", "ev-002")


def test_true_applicability_evaluates_main_predicate() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    facts = fact_set(
        fact("company.active", observation(BooleanValue(type="boolean", value=True), "ev-a")),
        fact("company.value", observation(string_value("expected"), "ev-v")),
    )
    result = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT)
    assert result.state is RuleState.PASS
    assert result.evaluation_stage is RuleEvaluationStage.REQUIREMENT


def test_successful_applicability_evidence_is_preserved() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    facts = fact_set(
        fact("company.active", observation(BooleanValue(type="boolean", value=True), "ev-a")),
        fact("company.value", observation(string_value("expected"), "ev-v")),
    )
    result = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT)
    assert result.applicability_evidence_ids == ("ev-a",)
    assert result.used_evidence_ids == ("ev-a", "ev-v")


def test_false_applicability_is_not_applicable() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    facts = fact_set(fact("company.active", observation(BooleanValue(type="boolean", value=False))))
    result = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT)
    assert result.state is RuleState.NOT_APPLICABLE
    assert result.reason_code is ReasonCode.APPLICABILITY_NOT_MET
    assert result.evaluation_stage is RuleEvaluationStage.APPLICABILITY


def test_unknown_applicability_is_not_listed_as_applicable() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EXISTS,
    )
    result = evaluate_rule(make_rule(applicability=applicability), FactSet(facts=()), CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.APPLICABILITY_UNDETERMINED
    assert result.evaluation_stage is RuleEvaluationStage.APPLICABILITY
    aggregate = aggregate_results((result,), CONTEXT)
    assert aggregate.applicable_rule_ids == ()


def test_conflicting_applicability_is_not_listed_as_applicable() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    facts = fact_set(
        fact(
            "company.active",
            observation(BooleanValue(type="boolean", value=True), "ev-a"),
            observation(BooleanValue(type="boolean", value=False), "ev-b"),
        )
    )
    result = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT)
    assert result.state is RuleState.CONFLICT
    assert result.conflicting_evidence_ids == ("ev-a", "ev-b")
    assert result.evaluation_stage is RuleEvaluationStage.APPLICABILITY
    assert aggregate_results((result,), CONTEXT).applicable_rule_ids == ()


def test_main_fact_unknown_after_true_applicability_is_listed_as_applicable() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    facts = fact_set(
        fact("company.active", observation(BooleanValue(type="boolean", value=True), "ev-a"))
    )
    result = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.evaluation_stage is RuleEvaluationStage.REQUIREMENT
    assert aggregate_results((result,), CONTEXT).applicable_rule_ids == ("IT.PIE.TEST.001",)


def test_draft_rule_is_rejected_as_not_executable() -> None:
    with pytest.raises(RuleNotExecutableError):
        evaluate_rule(make_rule(lifecycle_status=LifecycleStatus.DRAFT), FactSet(facts=()), CONTEXT)


def test_unvalidated_rule_is_rejected_as_not_executable() -> None:
    with pytest.raises(RuleNotExecutableError):
        evaluate_rule(make_rule(binding_level=BindingLevel.UNVALIDATED), FactSet(facts=()), CONTEXT)


def test_incomplete_normative_reference_is_rejected_as_not_executable() -> None:
    pending = NormativeReference(source_id="PENDING", source_version="PENDING", locator="PENDING")
    with pytest.raises(RuleNotExecutableError):
        evaluate_rule(make_rule(normative_references=(pending,)), FactSet(facts=()), CONTEXT)


def test_rule_before_effective_period_is_not_applicable() -> None:
    rule = make_rule(effective_from=date(2026, 8, 1))
    result = evaluate_rule(rule, FactSet(facts=()), CONTEXT)
    assert result.state is RuleState.NOT_APPLICABLE
    assert result.reason_code is ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
    assert result.evaluation_stage is RuleEvaluationStage.TEMPORAL


def test_rule_after_effective_period_is_not_applicable() -> None:
    rule = make_rule(effective_to=date(2026, 7, 30))
    result = evaluate_rule(rule, FactSet(facts=()), CONTEXT)
    assert result.state is RuleState.NOT_APPLICABLE


def test_document_evidence_requires_document_coordinates() -> None:
    with pytest.raises(ValidationError):
        EvidenceRef(
            evidence_id="ev-doc",
            source_id="source-doc",
            source_type=SourceType.DOCUMENT,
            extraction_method=ExtractionMethod.DOCUMENT_EXTRACTED,
        )


@pytest.mark.parametrize(
    ("source_type", "extraction_method"),
    (
        (SourceType.DOCUMENT, ExtractionMethod.DOCUMENT_EXTRACTED),
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.HUMAN_DECLARED),
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.HUMAN_VERIFIED),
    ),
)
def test_source_type_accepts_only_allowed_extraction_methods(
    source_type: SourceType, extraction_method: ExtractionMethod
) -> None:
    document_fields = (
        {"document_id": "doc-001", "document_version": "v1", "page": 1}
        if source_type is SourceType.DOCUMENT
        else {"locator": "record-001"}
    )
    reference = EvidenceRef(
        evidence_id="ev-matrix",
        source_id="source-matrix",
        source_type=source_type,
        extraction_method=extraction_method,
        **document_fields,  # type: ignore[arg-type]
    )
    assert reference.source_type is source_type


@pytest.mark.parametrize(
    ("source_type", "extraction_method"),
    (
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_DECLARED),
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.REGISTRY_IMPORTED),
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.DOCUMENT_EXTRACTED),
    ),
)
def test_source_type_rejects_incompatible_extraction_methods(
    source_type: SourceType, extraction_method: ExtractionMethod
) -> None:
    document_fields = (
        {"document_id": "doc-001", "document_version": "v1", "page": 1}
        if source_type is SourceType.DOCUMENT
        else {}
    )
    with pytest.raises(ValidationError):
        EvidenceRef(
            evidence_id="ev-invalid-matrix",
            source_id="source-invalid-matrix",
            source_type=source_type,
            extraction_method=extraction_method,
            **document_fields,  # type: ignore[arg-type]
        )


def test_non_document_evidence_rejects_document_coordinates() -> None:
    with pytest.raises(ValidationError):
        EvidenceRef(
            evidence_id="ev-declaration",
            source_id="source-declaration",
            source_type=SourceType.HUMAN_DECLARATION,
            extraction_method=ExtractionMethod.HUMAN_DECLARED,
            document_id="doc-001",
            document_version="v1",
            page=1,
        )


def test_observation_requires_explicit_timezone() -> None:
    with pytest.raises(ValidationError):
        Observation(
            value=string_value("yes"),
            evidence=evidence("ev-time"),
            observed_at=datetime(2026, 7, 30, 12, 0),
            observation_version="obs-v1",
        )


def test_rule_version_accepts_simple_semver() -> None:
    assert make_rule().rule_version == "1.0.0"


@pytest.mark.parametrize("invalid_version", ("DRAFT", "1", "1.0", "v1.0.0"))
def test_rule_version_rejects_non_semver_values(invalid_version: str) -> None:
    payload = make_rule().model_dump()
    payload["rule_version"] = invalid_version
    with pytest.raises(ValidationError):
        Rule.model_validate(payload)


def valid_pass_result() -> RuleResult:
    rule = make_rule(expected=string_value("yes"))
    facts = fact_set(fact("company.value", observation(string_value("yes"))))
    return evaluate_rule(rule, facts, CONTEXT)


def valid_fail_result() -> RuleResult:
    rule = make_rule(expected=string_value("yes"))
    facts = fact_set(fact("company.value", observation(string_value("no"))))
    return evaluate_rule(rule, facts, CONTEXT)


def test_rule_result_rejects_pass_without_used_evidence_ids() -> None:
    payload = valid_pass_result().model_dump()
    payload["used_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="require used evidence"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_fail_without_used_evidence_ids() -> None:
    payload = valid_fail_result().model_dump()
    payload["used_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="require used evidence"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_missing_normative_references() -> None:
    payload = valid_pass_result().model_dump()
    payload["normative_references"] = ()
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_pending_normative_reference() -> None:
    payload = valid_pass_result().model_dump()
    payload["normative_references"] = (
        NormativeReference(
            source_id="PENDING",
            source_version="PENDING",
            locator="PENDING",
        ),
    )
    with pytest.raises(ValidationError, match="complete normative references"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_null_value_without_used_evidence() -> None:
    payload = evaluate_value(make_rule(), None).model_dump()
    payload["used_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="NULL_VALUE"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_type_mismatch_without_used_evidence() -> None:
    result = evaluate_value(make_rule(expected=integer_value(10)), string_value("10"))
    payload = result.model_dump()
    payload["used_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="TYPE_MISMATCH"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_applicability_not_met_without_evidence() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    facts = fact_set(fact("company.active", observation(BooleanValue(type="boolean", value=False))))
    payload = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT).model_dump()
    payload["applicability_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="requires applicability evidence"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_unattributed_undetermined_applicability() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EXISTS,
    )
    facts = fact_set(fact("company.active", observation(None)))
    payload = evaluate_rule(make_rule(applicability=applicability), facts, CONTEXT).model_dump()
    payload["applicability_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="only for a missing fact"):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_pass_without_observed_value() -> None:
    payload = valid_pass_result().model_dump()
    payload["observed"] = None
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_pass_outside_requirement_stage() -> None:
    payload = valid_pass_result().model_dump()
    payload["evaluation_stage"] = RuleEvaluationStage.APPLICABILITY
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_temporal_reason_in_requirement_stage() -> None:
    payload = valid_pass_result().model_dump()
    payload["state"] = RuleState.NOT_APPLICABLE
    payload["reason_code"] = ReasonCode.RULE_OUTSIDE_EFFECTIVE_PERIOD
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_conflict_with_one_evidence_id() -> None:
    payload = valid_pass_result().model_dump()
    payload["state"] = RuleState.CONFLICT
    payload["reason_code"] = ReasonCode.EVIDENCE_CONFLICT
    payload["conflicting_evidence_ids"] = ("ev-001",)
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_unordered_evidence_ids() -> None:
    payload = valid_pass_result().model_dump()
    payload["applicability_evidence_ids"] = ("ev-b", "ev-a")
    payload["used_evidence_ids"] = ("ev-001", "ev-a", "ev-b")
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_duplicate_evidence_ids() -> None:
    payload = valid_pass_result().model_dump()
    payload["used_evidence_ids"] = ("ev-001", "ev-001")
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_rule_result_rejects_blank_message() -> None:
    payload = valid_pass_result().model_dump()
    payload["message"] = "   "
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    (("rule_id", "invalid rule"), ("rule_version", "v1.0.0")),
)
def test_rule_result_rejects_invalid_rule_identity(field_name: str, invalid_value: str) -> None:
    payload = valid_pass_result().model_dump()
    payload[field_name] = invalid_value
    with pytest.raises(ValidationError):
        RuleResult.model_validate(payload)


def test_repeated_evaluation_has_identical_payload() -> None:
    rule = make_rule(expected=string_value("yes"))
    facts = fact_set(fact("company.value", observation(string_value("yes"))))
    first = evaluate_rule(rule, facts, CONTEXT)
    second = evaluate_rule(rule, facts, CONTEXT)
    assert first.model_dump(mode="json") == second.model_dump(mode="json")


QUALIFIED_DOCUMENT_POLICY = qualified_policy((SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED))


def test_qualified_evidence_policy_is_strict_frozen_and_extra_forbid() -> None:
    with pytest.raises(ValidationError):
        QualifiedEvidencePolicy(allowed_qualifications=[])  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        QualifiedEvidencePolicy.model_validate({"allowed_qualifications": (), "unexpected": True})
    with pytest.raises(ValidationError):
        QUALIFIED_DOCUMENT_POLICY.allowed_qualifications = ()  # type: ignore[misc]


def test_qualified_evidence_policy_rejects_duplicates_and_canonicalizes_order() -> None:
    pair = EvidenceQualification(
        source_type=SourceType.DOCUMENT,
        extraction_method=ExtractionMethod.HUMAN_VERIFIED,
    )
    with pytest.raises(ValidationError, match="unique"):
        QualifiedEvidencePolicy(allowed_qualifications=(pair, pair))
    reverse = qualified_policy(
        (SourceType.OFFICIAL_REGISTRY, ExtractionMethod.REGISTRY_IMPORTED),
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
    )
    assert tuple(item.key for item in reverse.allowed_qualifications) == (
        ("DOCUMENT", "HUMAN_VERIFIED"),
        ("OFFICIAL_REGISTRY", "REGISTRY_IMPORTED"),
    )


def test_qualified_evidence_policy_round_trip_is_complete() -> None:
    assert (
        QualifiedEvidencePolicy.model_validate_json(QUALIFIED_DOCUMENT_POLICY.model_dump_json())
        == QUALIFIED_DOCUMENT_POLICY
    )


def test_requirement_policy_allows_only_the_exact_declared_pair() -> None:
    rule = make_rule(
        expected=string_value("yes"),
        requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY,
    )
    allowed = fact_set(
        fact(
            rule.fact_path,
            paired_observation(
                string_value("yes"),
                "ev-qualified",
                SourceType.DOCUMENT,
                ExtractionMethod.HUMAN_VERIFIED,
            ),
        )
    )
    result = evaluate_rule(rule, allowed, CONTEXT)
    assert result.state is RuleState.PASS
    assert result.used_evidence_ids == ("ev-qualified",)
    result = evaluate_rule(
        rule,
        fact_set(fact(rule.fact_path, observation(string_value("yes")))),
        CONTEXT,
    )
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.EVIDENCE_NOT_QUALIFIED
    assert result.evaluation_stage is RuleEvaluationStage.REQUIREMENT
    assert result.used_evidence_ids == ("ev-001",)


def test_policy_does_not_authorize_the_cartesian_product_of_pair_components() -> None:
    policy = qualified_policy(
        (SourceType.DOCUMENT, ExtractionMethod.HUMAN_VERIFIED),
        (SourceType.HUMAN_DECLARATION, ExtractionMethod.HUMAN_DECLARED),
    )
    rule = make_rule(expected=string_value("yes"), requirement_evidence_policy=policy)
    cross_pair = paired_observation(
        string_value("yes"),
        "ev-cross",
        SourceType.HUMAN_DECLARATION,
        ExtractionMethod.HUMAN_VERIFIED,
    )
    result = evaluate_rule(rule, fact_set(fact(rule.fact_path, cross_pair)), CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.EVIDENCE_NOT_QUALIFIED


def test_mixed_qualified_and_unqualified_observations_fail_closed() -> None:
    rule = make_rule(
        expected=string_value("yes"),
        requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY,
    )
    facts = fact_set(
        fact(
            rule.fact_path,
            paired_observation(
                string_value("yes"),
                "ev-a-qualified",
                SourceType.DOCUMENT,
                ExtractionMethod.HUMAN_VERIFIED,
            ),
            observation(string_value("yes"), "ev-b-unqualified"),
        )
    )
    original = facts.model_dump(mode="json")
    result = evaluate_rule(rule, facts, CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.EVIDENCE_NOT_QUALIFIED
    assert result.used_evidence_ids == ("ev-a-qualified", "ev-b-unqualified")
    assert facts.model_dump(mode="json") == original


@pytest.mark.parametrize(
    ("value", "qualified_reason", "unqualified_reason"),
    (
        (None, ReasonCode.NULL_VALUE, ReasonCode.EVIDENCE_NOT_QUALIFIED),
        (integer_value(1), ReasonCode.TYPE_MISMATCH, ReasonCode.EVIDENCE_NOT_QUALIFIED),
    ),
)
def test_qualification_precedes_null_and_type_resolution(
    value: object,
    qualified_reason: ReasonCode,
    unqualified_reason: ReasonCode,
) -> None:
    rule = make_rule(
        expected=string_value("yes"),
        requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY,
    )
    qualified = paired_observation(
        value,
        "ev-qualified",
        SourceType.DOCUMENT,
        ExtractionMethod.HUMAN_VERIFIED,
    )
    unqualified = observation(value, "ev-unqualified")
    assert (
        evaluate_rule(rule, fact_set(fact(rule.fact_path, qualified)), CONTEXT).reason_code
        is qualified_reason
    )
    assert (
        evaluate_rule(rule, fact_set(fact(rule.fact_path, unqualified)), CONTEXT).reason_code
        is unqualified_reason
    )


def test_all_qualified_observations_retain_legacy_conflict_resolution() -> None:
    rule = make_rule(
        expected=string_value("yes"),
        requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY,
    )
    facts = fact_set(
        fact(
            rule.fact_path,
            paired_observation(
                string_value("yes"),
                "ev-a",
                SourceType.DOCUMENT,
                ExtractionMethod.HUMAN_VERIFIED,
            ),
            paired_observation(
                string_value("no"),
                "ev-b",
                SourceType.DOCUMENT,
                ExtractionMethod.HUMAN_VERIFIED,
            ),
        )
    )
    result = evaluate_rule(rule, facts, CONTEXT)
    assert result.state is RuleState.CONFLICT
    assert result.reason_code is ReasonCode.EVIDENCE_CONFLICT
    assert result.conflicting_evidence_ids == ("ev-a", "ev-b")


def test_policy_preserves_missing_fact_precedence() -> None:
    result = evaluate_rule(
        make_rule(requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY),
        FactSet(facts=()),
        CONTEXT,
    )
    assert result.reason_code is ReasonCode.MISSING_FACT


def test_applicability_policy_is_scoped_to_applicability_only() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    rule = make_rule(
        expected=string_value("yes"),
        applicability=applicability,
        applicability_evidence_policy=QUALIFIED_DOCUMENT_POLICY,
    )
    facts = fact_set(
        fact("company.active", observation(BooleanValue(type="boolean", value=True), "ev-app")),
        fact(rule.fact_path, observation(string_value("yes"), "ev-requirement")),
    )
    result = evaluate_rule(rule, facts, CONTEXT)
    assert result.state is RuleState.UNKNOWN
    assert result.reason_code is ReasonCode.EVIDENCE_NOT_QUALIFIED
    assert result.evaluation_stage is RuleEvaluationStage.APPLICABILITY
    assert result.applicability_evidence_ids == ("ev-app",)


def test_requirement_policy_does_not_apply_to_applicability() -> None:
    applicability = PredicateApplicability(
        mode="predicate",
        fact_path="company.active",
        operator=Operator.EQUALS,
        expected=BooleanValue(type="boolean", value=True),
    )
    rule = make_rule(
        expected=string_value("yes"),
        applicability=applicability,
        requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY,
    )
    facts = fact_set(
        fact("company.active", observation(BooleanValue(type="boolean", value=True), "ev-app")),
        fact(rule.fact_path, observation(string_value("yes"), "ev-requirement")),
    )
    result = evaluate_rule(rule, facts, CONTEXT)
    assert result.reason_code is ReasonCode.EVIDENCE_NOT_QUALIFIED
    assert result.evaluation_stage is RuleEvaluationStage.REQUIREMENT
    assert result.used_evidence_ids == ("ev-app", "ev-requirement")


def test_applicability_policy_requires_predicate_applicability() -> None:
    with pytest.raises(ValidationError, match="requires predicate"):
        make_rule(applicability_evidence_policy=QUALIFIED_DOCUMENT_POLICY)


@pytest.mark.parametrize(
    "state", (RuleState.PASS, RuleState.FAIL, RuleState.NOT_APPLICABLE, RuleState.CONFLICT)
)
def test_evidence_not_qualified_reason_is_unknown_only(state: RuleState) -> None:
    payload = valid_pass_result().model_dump()
    payload.update(
        state=state,
        reason_code=ReasonCode.EVIDENCE_NOT_QUALIFIED,
        evaluation_stage=RuleEvaluationStage.REQUIREMENT,
    )
    with pytest.raises(ValidationError, match="incompatible"):
        RuleResult.model_validate(payload)


def test_evidence_not_qualified_rejects_temporal_stage_and_missing_ids() -> None:
    result = evaluate_rule(
        make_rule(requirement_evidence_policy=QUALIFIED_DOCUMENT_POLICY),
        fact_set(fact("company.value", observation(string_value("expected")))),
        CONTEXT,
    )
    payload = result.model_dump()
    payload["evaluation_stage"] = RuleEvaluationStage.TEMPORAL
    with pytest.raises(ValidationError, match="evaluation_stage"):
        RuleResult.model_validate(payload)
    payload = result.model_dump()
    payload["used_evidence_ids"] = ()
    with pytest.raises(ValidationError, match="require used evidence"):
        RuleResult.model_validate(payload)
