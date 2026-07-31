import pytest

from afos_api.rules import EvidenceState, Operator, Rule, evaluate_rule


@pytest.fixture
def geography_rule() -> Rule:
    return Rule(
        id="IT.PIE.VDPMI2026.ELIG.GEO.001",
        title="Unità operativa in Piemonte",
        fact_path="operating_unit.region_code",
        operator=Operator.EQUALS,
        expected="IT-21",
        message_pass="L'unità operativa risulta in Piemonte.",
        message_fail="L'unità operativa non risulta in Piemonte.",
        message_unknown="Indicare l'unità operativa interessata.",
    )


def test_rule_passes(geography_rule: Rule) -> None:
    result = evaluate_rule(geography_rule, {"operating_unit": {"region_code": "IT-21"}})
    assert result.state is EvidenceState.PASS


def test_rule_fails(geography_rule: Rule) -> None:
    result = evaluate_rule(geography_rule, {"operating_unit": {"region_code": "IT-25"}})
    assert result.state is EvidenceState.FAIL


def test_missing_fact_is_unknown(geography_rule: Rule) -> None:
    result = evaluate_rule(geography_rule, {"operating_unit": {}})
    assert result.state is EvidenceState.UNKNOWN
    assert result.observed is None

