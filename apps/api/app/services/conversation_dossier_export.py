"""Self-contained, escaped HTML export. No scripts, remote assets or provider calls."""

from html import escape


def render_dossier_export(content, review, *, release_id, released_at, released_by, notes) -> str:
    def text(value):
        return escape(str(value), quote=True)

    def paragraph(value):
        return f"<p>{text(value)}</p>"

    def items(values):
        return "<ul>" + "".join(f"<li>{text(value)}</li>" for value in values) + "</ul>"

    evaluation = content.evaluation
    outcomes = {"ELIGIBLE": "Compatibile con le regole valutate",
                "NOT_ELIGIBLE": "Requisiti non soddisfatti",
                "NOT_DETERMINABLE": "Non determinabile con questi dati"}
    actions = {"ACQUIRE_MISSING_INFORMATION": "Acquisire le informazioni mancanti",
               "RESOLVE_CONFLICTING_EVIDENCE": "Chiarire le prove in conflitto",
               "VERIFY_UNSATISFIED_REQUIREMENT": "Verificare il requisito non soddisfatto"}
    classifications = {"SATISFIED": "Soddisfatto", "NOT_SATISFIED": "Non soddisfatto",
                       "INFORMATION_REQUIRED": "Informazioni necessarie",
                       "CONFLICT_REQUIRES_REVIEW": "Conflitto da esaminare",
                       "NOT_APPLICABLE": "Non applicabile"}
    parts = ["<!doctype html><html lang=\"it\"><head><meta charset=\"utf-8\">",
             "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
             "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">",
             "<title>Dossier AFOS di pre-ammissibilità</title><style>",
             "body{font:16px/1.6 system-ui,sans-serif;color:#182a3b;background:#eef2f6;margin:0}"
             "main{max-width:980px;margin:32px auto;padding:40px;background:white}"
             "header{border-bottom:3px solid #16726d;padding-bottom:20px}"
             "h1,h2,h3{line-height:1.25}h2{margin-top:32px;color:#125b57}"
             "p,li,blockquote{overflow-wrap:anywhere;white-space:pre-wrap}"
             "article{border-top:1px solid #ccd6df;padding:16px 0}"
             "blockquote{border-left:3px solid #16726d;padding-left:16px;margin-left:0}"
             "small{color:#526477}.notice{background:#edf6f5;padding:16px}"
             "@media(max-width:640px){main{margin:0;padding:20px}}"
             "@media print{body{background:white;font-size:10pt}main{margin:0;padding:0;max-width:none}"
             "h2,h3{break-after:avoid}blockquote{break-inside:avoid}@page{margin:18mm}}",
             "</style></head><body><main><header><small>AFOS · Yepa Research</small>",
             "<h1>Dossier di pre-ammissibilità</h1>",
             paragraph(outcomes[evaluation.outcome]),
             paragraph(f"Misura: {evaluation.pack.measure_id} · {evaluation.pack.measure_version}"),
             paragraph(f"Rule Pack: {evaluation.pack.rule_pack_id} · {evaluation.pack.rule_pack_version}"),
             paragraph(f"Data di riferimento: {content.as_of}. Valutazione: {evaluation.created_at.isoformat()}"),
             "</header><section class=\"notice\"><h2>Rilascio umano</h2>",
             paragraph(f"Rilasciato da {released_by} il {released_at.isoformat()}. ID: {release_id}"),
             paragraph(f"Revisione interna {review.revision}, completata da {review.actor_display_name} il {review.created_at.isoformat()}."),
             paragraph(f"Note di revisione: {review.notes}"), paragraph(f"Note di rilascio: {notes}"),
             paragraph("Questo rilascio autorizza la copia del dossier; non è una decisione amministrativa di ammissibilità. Descrive soltanto lo snapshot e le regole indicate."),
             paragraph("Copie già scaricate possono essere superate da revisioni successive. Verificare in AFOS lo stato del rilascio prima dell'uso."),
             "</section><h2>Requisiti e fonti normative</h2>"]
    inventory = {item.evidence_id: item for item in content.evidence_inventory}
    for rule in content.requirements:
        parts += [f"<article><h3>{text(rule.title)}</h3>",
                  paragraph(f"{classifications[rule.operational_classification.value]} · {rule.state.value} · {rule.message}"),
                  paragraph(f"Regola {rule.rule_id} v{rule.rule_version}. Dato: {rule.fact_path}. Codice: {rule.reason_code.value}"),
                  items(f"{ref.source_id} · {ref.source_version} · {ref.locator}" for ref in rule.normative_references),
                  paragraph("Evidenze usate: " + (", ".join(f"{inventory[key].fact_path} [{key}]" for key in rule.used_evidence_ids) or "nessuna")),
                  paragraph("Evidenze di applicabilità: " + (", ".join(rule.applicability_evidence_ids) or "nessuna")),
                  paragraph("Evidenze in conflitto: " + (", ".join(rule.conflicting_evidence_ids) or "nessuna")), "</article>"]
    parts += ["<h2>Prove disponibili nello snapshot</h2>"]
    declarations = {item.fact_id: item for item in evaluation.mappings}
    documents = {item.fact_id: item for item in evaluation.document_mappings}
    for evidence in content.evidence_inventory:
        parts += [f"<article><h3>{text(evidence.fact_path)}</h3>", paragraph(f"ID evidenza: {evidence.evidence_id}"),
                  paragraph(f"Provenienza: {evidence.source_type.value} / {evidence.extraction_method.value}")]
        if evidence.fact_path in documents:
            mapping = documents[evidence.fact_path]
            parts += [paragraph(f"Valore utilizzato: {mapping.value}"),
                      paragraph(f"PDF: {mapping.source.display_name}. Pagina {mapping.page}. Revisione registrazione {mapping.source.revision}."),
                      f"<blockquote>{text(mapping.quote)}</blockquote>",
                      paragraph(f"Verifica dichiarata da {mapping.verified_by_name} il {mapping.verified_at.isoformat()}."),
                      paragraph(f"Documento {mapping.source.document_id}, versione contenuto {evidence.document_version}. SHA-256: {mapping.source.sha256_digest}")]
        elif evidence.fact_path in declarations:
            mapping = declarations[evidence.fact_path]
            parts += [paragraph(f"Valore utilizzato: {mapping.value}"), paragraph(f"Dichiarazione originale: {mapping.source.value}"),
                      paragraph(f"Confermata da {mapping.source.actor_display_name}, revisione {mapping.source.revision}, il {mapping.source.created_at.isoformat()}."),
                      paragraph(f"Interpretazione per la valutazione: {evaluation.actor_display_name}."),
                      paragraph(mapping.source.provenance.quote or "")]
        parts.append("</article>")
    parts += ["<h2>Punti da approfondire</h2>",
              items(f"{actions[action.action_type.value]}: {action.fact_path} ({action.rule_id})." for action in content.actions)
              if content.actions else paragraph("Il motore non segnala azioni per le regole modellate."),
              "<h3>Fatti non forniti</h3>", items(evaluation.missing_fact_paths) if evaluation.missing_fact_paths else paragraph("Nessuno nel catalogo valutato."),
              "<h2>Limiti presentati durante la revisione interna</h2>",
              paragraph("Le note seguenti descrivono la fase precedente al rilascio umano riportato in apertura."), items(content.limitations),
              "<h2>Identità e tracciabilità</h2>",
              items([f"Dossier: {content.dossier_id}", f"Progetto: {content.project_id}",
                     f"Valutazione: {evaluation.evaluation_id}", f"Revisione umana: {review.review_id}",
                     f"Hash contenuto revisionato: {review.content_sha256}",
                     f"Hash snapshot: {evaluation.snapshot_sha256}", f"Hash dossier del motore: {content.dossier_sha256}"]),
              "</main></body></html>"]
    return "".join(parts)
