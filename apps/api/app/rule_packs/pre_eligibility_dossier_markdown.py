from __future__ import annotations

from afos_api.rule_packs.pre_eligibility_dossier_models import (
    MAX_MARKDOWN_BYTES,
    PreEligibilityDossier,
)


def render_pre_eligibility_dossier_markdown(dossier: PreEligibilityDossier) -> str:
    """Render a validated dossier without I/O, templates, clock access, or interpretation."""
    if type(dossier) is not PreEligibilityDossier:
        raise ValueError("invalid pre-eligibility dossier")
    try:
        value = PreEligibilityDossier.model_validate_json(dossier.model_dump_json())
    except Exception:
        raise ValueError("invalid pre-eligibility dossier") from None

    counts = value.counts
    lines = [
        "# AFOS — Dossier di Pre-Ammissibilità",
        "",
        "## Identificazione",
        "",
        f"- Dossier: {_inline_code(value.dossier_id)}",
        f"- Caso: {_inline_code(value.case_id)}",
        f"- Richiedente: {_inline_code(value.applicant_id)}",
        f"- Progetto: {_inline_code(value.project_id)}",
        f"- Valutazione: {_inline_code(value.evaluation_id)}",
        f"- Release: {_inline_code(value.release_id)}",
        f"- Misura: {_list(value.measure_id)} ({_list(value.measure_version)})",
        f"- Rule Pack: {_list(value.pack_id)} ({_list(value.pack_version)})",
        f"- Data di riferimento: `{value.as_of.isoformat()}`",
        f"- Preparato il: {_inline_code(value.prepared_at)}",
        "",
        "## Esito",
        "",
        f"**{value.eligibility_state.value}**",
        "",
        _plain(value.scope_and_limitations.pre_evaluation_statement),
        "",
        "## Sintesi",
        "",
        f"- Regole totali: {value.total_rules}",
        f"- PASS: {counts.passed}",
        f"- FAIL: {counts.failed}",
        f"- UNKNOWN: {counts.unknown}",
        f"- NOT_APPLICABLE: {counts.not_applicable}",
        f"- CONFLICT: {counts.conflict}",
        f"- Regole bloccanti: {_csv(value.blocking_rule_ids)}",
        f"- Evidenze disponibili: {_csv(value.available_evidence_ids)}",
        "",
        "## Requisiti",
        "",
        "| Regola | Titolo | Stato | Fase | Reason code | Classificazione | Messaggio | Evidenze |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for item in value.requirements:
        lines.append(
            "| "
            + " | ".join(
                _cell(part)
                for part in (
                    f"{item.rule_id} {item.rule_version}",
                    item.title,
                    item.state.value,
                    item.evaluation_stage.value,
                    item.reason_code.value,
                    item.operational_classification.value,
                    item.message,
                    ", ".join(item.used_evidence_ids) or "—",
                )
            )
            + " |"
        )

    lines.extend(["", "## Evidenze", ""])
    if value.evidence_inventory:
        lines.extend(
            [
                "| Evidence ID | Fact path | Fonte | Documento | Estrazione |",
                "|---|---|---|---|---|",
            ]
        )
        for item in value.evidence_inventory:
            document = (
                f"{item.document_id} {item.document_version}"
                if item.document_id is not None
                else "—"
            )
            lines.append(
                "| "
                + " | ".join(
                    _cell(part)
                    for part in (
                        item.evidence_id,
                        item.fact_path,
                        item.source_type.value,
                        document,
                        item.extraction_method.value,
                    )
                )
                + " |"
            )
    else:
        lines.append("Nessuna evidenza disponibile.")

    lines.extend(["", "## Azioni richieste", ""])
    if value.actions:
        lines.extend(
            f"- {_inline_code(item.action_type.value)} — "
            f"{_inline_code(item.rule_id)} / {_inline_code(item.fact_path)}"
            for item in value.actions
        )
    else:
        lines.append("Nessuna azione richiesta.")

    scope = value.scope_and_limitations
    lines.extend(
        [
            "",
            "## Limiti",
            "",
            f"- Dati mancanti: {_csv(scope.missing_fact_paths)}",
            f"- Aree non modellate: {_csv(scope.areas_not_modeled)}",
            f"- {_list(scope.no_administrative_decision_statement)}",
            f"- {_list(scope.human_review_statement)}",
            "",
            "## Riferimenti normativi",
            "",
        ]
    )
    references = sorted(
        {
            (reference.source_id, reference.source_version, reference.locator)
            for finding in value.requirements
            for reference in finding.normative_references
        }
    )
    lines.extend(
        f"- {_list(source_id)} / {_list(source_version)} / {_list(locator)}"
        for source_id, source_version, locator in references
    )
    lines.extend(
        [
            "",
            "## Hash di tracciabilità",
            "",
            f"- Pack semantico: `{value.pack_semantic_sha256}`",
            f"- Draft pack semantico: `{value.draft_pack_semantic_sha256}`",
            f"- Release: `{value.release_sha256}`",
            f"- Executable Rule Pack: `{value.executable_rule_pack_sha256}`",
            f"- Fact set: `{value.fact_set_sha256}`",
            f"- Case snapshot: `{value.case_snapshot_sha256}`",
            f"- Catalogo documentale: `{value.document_catalog_sha256}`",
            f"- Runtime evaluation: `{value.runtime_evaluation_sha256}`",
            f"- Pre-eligibility evaluation: `{value.pre_eligibility_evaluation_sha256}`",
            f"- Dossier: `{value.pre_eligibility_dossier_sha256}`",
        ]
    )
    rendered = "\n".join(lines).rstrip("\n") + "\n"
    if len(rendered.encode("utf-8")) > MAX_MARKDOWN_BYTES:
        raise ValueError("pre-eligibility dossier markdown limit exceeded")
    return rendered


def _escape_markdown(value: object) -> str:
    normalized = str(value).replace("\r", " ").replace("\n", " ")
    replacements = {
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        "\\": "&#92;",
        "`": "&#96;",
        "|": "&#124;",
        "[": "&#91;",
        "]": "&#93;",
        "(": "&#40;",
        ")": "&#41;",
        "*": "&#42;",
        "_": "&#95;",
        "#": "&#35;",
    }
    return "".join(replacements.get(character, character) for character in normalized)


def _plain(value: object) -> str:
    return _escape_markdown(value)


def _list(value: object) -> str:
    return _escape_markdown(value)


def _inline_code(value: object) -> str:
    return f"`{_escape_markdown(value)}`"


def _cell(value: object) -> str:
    return _escape_markdown(value)


def _csv(values: tuple[object, ...]) -> str:
    return ", ".join(_list(item) for item in values) if values else "—"
