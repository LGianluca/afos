from __future__ import annotations

import hashlib

import pytest
from pre_eligibility_dossier_builders import completed_dossier, rebound_dossier

import afos_api.rule_packs.pre_eligibility_dossier_markdown as markdown_module
from afos_api.rule_packs.pre_eligibility_dossier_markdown import (
    render_pre_eligibility_dossier_markdown,
)
from afos_api.rule_packs.pre_eligibility_dossier_models import PreEligibilityDossier


@pytest.mark.parametrize("value", ["IT-21", "IT-99", None])
def test_markdown_distinguishes_states_and_has_all_sections(value):
    dossier = completed_dossier(value=value)
    rendered = render_pre_eligibility_dossier_markdown(dossier)
    assert f"**{dossier.eligibility_state.value}**" in rendered
    for heading in (
        "Identificazione",
        "Esito",
        "Sintesi",
        "Requisiti",
        "Evidenze",
        "Azioni richieste",
        "Limiti",
        "Riferimenti normativi",
        "Hash di tracciabilità",
    ):
        assert f"## {heading}" in rendered
    assert rendered.endswith("\n") and not rendered.endswith("\n\n")
    assert "ocr" not in rendered.lower()


def test_markdown_is_deterministic_and_has_golden_digest():
    dossier = completed_dossier()
    first = render_pre_eligibility_dossier_markdown(dossier)
    assert render_pre_eligibility_dossier_markdown(dossier) == first
    assert hashlib.sha256(first.encode()).hexdigest() == (
        "f0d0054b235ea75038053f1dcdb6d661b4f9903058b7c8d0c41e41cb6ff80702"
    )


def test_markdown_escapes_table_metacharacters():
    dossier = completed_dossier()
    finding = dossier.requirements[0]
    changed_finding = finding.model_copy(update={"title": "unsafe | `heading`"})
    changed = rebound_dossier(dossier, requirements=(changed_finding,))
    rendered = render_pre_eligibility_dossier_markdown(changed)
    assert "unsafe &#124; &#96;heading&#96;" in rendered


@pytest.mark.parametrize(
    ("malicious", "escaped"),
    [
        ("<script>alert(1)</script>", "&lt;script&gt;alert&#40;1&#41;&lt;/script&gt;"),
        ("[click](https://evil.example)", "&#91;click&#93;&#40;https://evil.example&#41;"),
        ("# forged heading", "&#35; forged heading"),
        ("> forged quote", "&gt; forged quote"),
        ("```forged```", "&#96;&#96;&#96;forged&#96;&#96;&#96;"),
        (
            "first\n## Esito\n**ELIGIBLE**",
            "first &#35;&#35; Esito &#42;&#42;ELIGIBLE&#42;&#42;",
        ),
        ("*bold* _italic_ \\ escape", "&#42;bold&#42; &#95;italic&#95; &#92; escape"),
    ],
)
def test_markdown_neutralizes_each_injection_context(malicious, escaped):
    dossier = completed_dossier()
    changed = dossier.requirements[0].model_copy(update={"title": malicious})
    rendered = render_pre_eligibility_dossier_markdown(
        rebound_dossier(dossier, requirements=(changed,))
    )
    assert escaped in rendered
    assert "\n## Esito\n" in rendered
    assert rendered.count("\n## Esito\n") == 1
    assert "<script" not in rendered


def test_markdown_limit_is_exact_and_fail_closed(monkeypatch):
    dossier = completed_dossier()
    rendered = render_pre_eligibility_dossier_markdown(dossier)
    size = len(rendered.encode("utf-8"))
    monkeypatch.setattr(markdown_module, "MAX_MARKDOWN_BYTES", size)
    assert render_pre_eligibility_dossier_markdown(dossier) == rendered
    monkeypatch.setattr(markdown_module, "MAX_MARKDOWN_BYTES", size - 1)
    with pytest.raises(ValueError, match="markdown limit exceeded"):
        render_pre_eligibility_dossier_markdown(dossier)


def test_renderer_rejects_foreign_and_constructed_artifacts():
    dossier = completed_dossier()
    with pytest.raises(ValueError, match="invalid pre-eligibility dossier"):
        render_pre_eligibility_dossier_markdown(object())  # type: ignore[arg-type]
    invalid = PreEligibilityDossier.model_construct(
        **{**dossier.__dict__, "pre_eligibility_dossier_sha256": "0" * 64}
    )
    with pytest.raises(ValueError, match="invalid pre-eligibility dossier"):
        render_pre_eligibility_dossier_markdown(invalid)


def test_renderer_discards_sensitive_validation_exception_cause(monkeypatch):
    dossier = completed_dossier()
    marker = "C:/customer/private-sensitive-document.pdf"

    def explode(*_args, **_kwargs):
        raise RuntimeError(marker)

    monkeypatch.setattr(PreEligibilityDossier, "model_dump_json", explode)
    with pytest.raises(ValueError, match="^invalid pre-eligibility dossier$") as captured:
        render_pre_eligibility_dossier_markdown(dossier)
    assert marker not in str(captured.value)
    assert captured.value.__cause__ is None
