"use client";

import { FormEvent, useEffect, useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi, type MutationErrorState } from "@/lib/api/afosApiClient";
import { createMutationController, type RetryAction } from "@/lib/api/mutationController";
import { MutationAlert } from "@/lib/components/mutationAlert/mutationAlert";
import type { GovernedEvaluationFormRead, GovernedEvaluationRead, GovernedTypedValue } from "@/lib/types/api/governedEvaluation.types";
import type { DossierView, DocumentMetadataView } from "@/lib/types/viewModels.types";

type FormValues = Record<string, string>;
const factPattern = /^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$/;
const canonicalUuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

function expected(value: unknown) { return value === null ? "—" : JSON.stringify(value); }
function evidenceMode(field: GovernedEvaluationFormRead["fields"][number]) {
  const requirements = field.bindings.flatMap((binding) => binding.evidence_requirements);
  if (requirements.some((item) => !["DOCUMENT", "HUMAN_DECLARATION", "OFFICIAL_REGISTRY"].includes(item.source_type) || !["HUMAN_DECLARED", "DOCUMENT_EXTRACTED", "HUMAN_VERIFIED", "REGISTRY_IMPORTED"].includes(item.extraction_method))) return "invalid";
  const modes = new Set(field.bindings.map((binding) => binding.evidence_mode));
  if (modes.size !== 1) return "invalid";
  const mode = modes.values().next().value;
  if (mode === "FORBIDDEN" && requirements.length) return "invalid";
  return mode === "REQUIRED" ? "required" : mode === "OPTIONAL" ? "optional" : mode === "FORBIDDEN" ? "forbidden" : "invalid";
}
function acceptsDocumentEvidence(field: GovernedEvaluationFormRead["fields"][number]) {
  return field.bindings.flatMap((binding) => binding.evidence_requirements).some(
    (item) => item.source_type === "DOCUMENT" && item.extraction_method === "HUMAN_VERIFIED",
  );
}
function typedValue(type: string, raw: string): GovernedTypedValue | null {
  if (type === "string") return { type, value: raw };
  if (type === "boolean" && (raw === "true" || raw === "false")) return { type, value: raw === "true" };
  if (type === "integer" && /^-?(?:0|[1-9]\d*)$/.test(raw)) return { type, value: Number(raw) };
  if (type === "decimal" && /^(?!^[-+.]*$)[+-]?0*\d*\.?\d*$/.test(raw)) return { type, value: raw };
  if (type === "date" && /^\d{4}-\d{2}-\d{2}$/.test(raw) && !Number.isNaN(Date.parse(`${raw}T00:00:00Z`))) return { type, value: raw };
  return null;
}

export function DossierWorkspace({ o, w, p, dossier, documents, governedForm, governedFormStatus }: {
  o: string; w: string; p: string; dossier: DossierView; documents: DocumentMetadataView[];
  governedForm?: GovernedEvaluationFormRead; governedFormStatus?: number;
}) {
  const router = useRouter(); const errorRef = useRef<HTMLDivElement>(null); const validationRef = useRef<HTMLParagraphElement>(null); const id = useId();
  const [name, setName] = useState(dossier.name); const [values, setValues] = useState<FormValues>({});
  const [busy, setBusy] = useState(false); const [error, setError] = useState<MutationErrorState | null>(null);
  const [retry, setRetry] = useState<RetryAction | null>(null); const [outcome, setOutcome] = useState<GovernedEvaluationRead | null>(null);
  const [validation, setValidation] = useState<string | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const uploadController = useRef<AbortController | null>(null);
  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);
  useEffect(() => { if (validation) validationRef.current?.focus(); }, [validation]);
  const [mutationController] = useState(() => createMutationController({
    onBusy: setBusy, onError: setError,
    onRetry: (action) => setRetry(action ? () => action : null), onUnauthorized: () => router.push("/landing"),
  }));
  const runMutation = async (action: () => Promise<void>) => mutationController.run(action);

  async function rename(event: FormEvent<HTMLFormElement>) { event.preventDefault(); await runMutation(async () => { await afosApi.intake.updateDossier(o, w, p, dossier.id, { display_name: name.trim() }); router.refresh(); }); }
  async function archiveDossier() { await runMutation(async () => { await afosApi.intake.archiveDossier(o, w, p, dossier.id); router.push(`/projects/${p}/dossiers`); router.refresh(); }); }
  async function sha256(file: File) { const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer()); return [...new Uint8Array(digest)].map((value) => value.toString(16).padStart(2, "0")).join(""); }
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const data = new FormData(event.currentTarget); const file = data.get("file");
    if (!(file instanceof File) || file.size === 0) { setValidation("Seleziona un file valido."); return; }
    await runMutation(async () => {
      setUploadProgress(0); const controller = new AbortController(); uploadController.current = controller;
      try {
        const instruction = await afosApi.intake.initializeDocumentUpload(o, w, p, dossier.id, { display_name: file.name, media_type: file.type.toLowerCase(), byte_size: file.size, sha256_digest: await sha256(file) });
        await afosApi.intake.uploadSigned(instruction.upload_url, instruction.upload_method, instruction.upload_headers, file, controller.signal, setUploadProgress);
        await afosApi.intake.completeDocumentUpload(o, w, p, dossier.id, instruction.document.document_id);
        event.currentTarget.reset(); router.refresh();
      } finally { uploadController.current = null; setUploadProgress(null); }
    });
  }
  async function archiveDocument(documentId: string) { await runMutation(async () => { await afosApi.intake.archiveDocument(o, w, p, dossier.id, documentId); router.refresh(); }); }
  async function downloadDocument(documentId: string) { await runMutation(async () => { const result = await afosApi.intake.downloadDocument(o, w, p, dossier.id, documentId); window.location.assign(result.download_url); }); }
  async function evaluate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!governedForm) return; setValidation(null); setOutcome(null);
    const facts: { fact_id: string; value: GovernedTypedValue; evidence?: { document_id: string; page: number } }[] = [];
    for (const field of governedForm.fields) {
      const mode = evidenceMode(field);
      const acceptsDocument = acceptsDocumentEvidence(field);
      if (!factPattern.test(field.fact_id) || facts.some((item) => item.fact_id === field.fact_id) || !field.bindings.length || field.bindings.some((binding) => !["REQUIREMENT", "APPLICABILITY"].includes(binding.role) || !["equals", "not_equals", "exists", "in", "gte", "lte"].includes(binding.operator)) || mode === "invalid") { setValidation("Il form governed contiene un binding non supportato."); return; }
      const value = typedValue(field.value_type, values[field.fact_id] ?? "");
      if (!value) { setValidation("Compila tutti i fatti usando il formato richiesto."); return; }
      if (mode === "required" || (mode === "optional" && acceptsDocument && (values[`${field.fact_id}:document_id`] || values[`${field.fact_id}:page`]))) {
        const documentId = values[`${field.fact_id}:document_id`] ?? ""; const page = values[`${field.fact_id}:page`] ?? "";
        if (!canonicalUuid.test(documentId) || !/^[1-9]\d{0,4}$/.test(page)) { setValidation("Per i fatti documentali seleziona un documento del dossier e una pagina valida."); return; }
        facts.push({ fact_id: field.fact_id, value, evidence: { document_id: documentId, page: Number(page) } });
      } else facts.push({ fact_id: field.fact_id, value });
    }
    await runMutation(async () => { setOutcome(await afosApi.governedEvaluation.create(o, w, p, dossier.id, { facts })); });
  }

  return <section id="main-content">
    <h1>{dossier.name}</h1><form onSubmit={rename}><label>Nome <input value={name} onChange={(event) => setName(event.target.value)} required maxLength={200} /></label><button disabled={busy}>Rinomina</button></form>
    <button type="button" onClick={archiveDossier} disabled={busy}>Archivia dossier</button><div ref={errorRef} tabIndex={-1}><MutationAlert error={error} onRetry={retry ?? undefined} /></div>
    <h2>Valutazione governed</h2>
    {governedFormStatus === 401 ? <p role="alert">La sessione è scaduta. Accedi di nuovo.</p> : null}
    {governedFormStatus === 403 ? <p role="alert">Non hai i permessi per visualizzare il form.</p> : null}
    {governedFormStatus === 404 ? <p role="status">La valutazione governed non è disponibile per questo dossier.</p> : null}
    {governedFormStatus === 503 ? <p role="alert">Il servizio governed non è disponibile. Riprova più tardi.</p> : null}
    {governedForm ? <form onSubmit={evaluate} noValidate><p>Misura: {governedForm.measure_id} {governedForm.measure_version} · Rule Pack: {governedForm.rule_pack_id} {governedForm.rule_pack_version}</p>
      {validation ? <p ref={validationRef} tabIndex={-1} role="alert">{validation}</p> : null}
      {governedForm.fields.length === 0 ? <p role="status">Non sono richiesti fatti per questa valutazione.</p> : governedForm.fields.map((field) => { const mode = evidenceMode(field); const acceptsDocument = acceptsDocumentEvidence(field); return <fieldset key={field.fact_id}><legend>{field.fact_id}</legend>
        {(["REQUIREMENT", "APPLICABILITY"] as const).map((role) => { const bindings = field.bindings.filter((binding) => binding.role === role); return bindings.length ? <div key={role}><h3>{role}</h3>{bindings.map((binding, index) => <p key={`${role}-${index}`}>Operatore: <output>{binding.operator}</output> · Valore atteso: <output>{expected(binding.expected)}</output></p>)}</div> : null; })}
        <label htmlFor={`${id}-${field.fact_id}`}>Valore ({field.value_type})</label>{field.value_type === "boolean" ? <select id={`${id}-${field.fact_id}`} value={values[field.fact_id] ?? ""} onChange={(event) => setValues((current) => ({ ...current, [field.fact_id]: event.target.value }))} disabled={busy}><option value="">Seleziona</option><option value="true">Sì</option><option value="false">No</option></select> : <input id={`${id}-${field.fact_id}`} type={field.value_type === "date" ? "date" : "text"} inputMode={field.value_type === "integer" || field.value_type === "decimal" ? "decimal" : undefined} value={values[field.fact_id] ?? ""} onChange={(event) => setValues((current) => ({ ...current, [field.fact_id]: event.target.value }))} disabled={busy} />}
        {mode === "required" || (mode === "optional" && acceptsDocument) ? <><label>Documento {mode === "optional" ? "(opzionale)" : ""}<select value={values[`${field.fact_id}:document_id`] ?? ""} onChange={(event) => setValues((current) => ({ ...current, [`${field.fact_id}:document_id`]: event.target.value }))} disabled={busy}><option value="">Seleziona documento</option>{documents.filter((document) => document.status === "AVAILABLE").map((document) => <option key={document.id} value={document.id}>{document.name}</option>)}</select></label><label>Pagina {mode === "optional" ? "(opzionale)" : ""}<input type="number" min="1" max="100000" value={values[`${field.fact_id}:page`] ?? ""} onChange={(event) => setValues((current) => ({ ...current, [`${field.fact_id}:page`]: event.target.value }))} disabled={busy} /></label></> : mode === "optional" ? <p>Evidence opzionale non acquisibile tramite questo form.</p> : mode === "forbidden" ? <p>Evidence non consentita da questo binding.</p> : <p role="alert">Binding evidence non supportato.</p>}
      </fieldset>; })}<button disabled={busy}>{busy ? "Valutazione in corso…" : "Valuta"}</button></form> : null}
    {outcome ? <section aria-live="polite"><h3>Esito: {outcome.outcome}</h3><p>Snapshot: {outcome.snapshot_id} · {outcome.snapshot_sha256}</p><p>Misura: {outcome.measure_id} {outcome.measure_version} · Rule Pack: {outcome.rule_pack_id} {outcome.rule_pack_version}</p><p>Reason code: {outcome.reason_codes.join(", ") || "—"}</p><p>Missing fact paths: {outcome.missing_fact_paths.join(", ") || "—"}</p></section> : null}
    <h2>Documenti</h2><form onSubmit={upload}><label>File <input name="file" type="file" required /></label><button disabled={busy}>{busy ? "Caricamento…" : "Carica documento"}</button>{uploadProgress !== null ? <><progress max="100" value={uploadProgress}>{uploadProgress}%</progress><span>{uploadProgress}%</span><button type="button" onClick={() => uploadController.current?.abort()}>Annulla</button></> : null}</form>
    {documents.length ? <ul>{documents.map((document) => <li key={document.id}>{document.name} · {document.mediaType} · {document.byteSize} bytes <button type="button" disabled={busy || document.status !== "AVAILABLE"} onClick={() => archiveDocument(document.id)}>Archivia</button><button type="button" disabled={busy || document.status !== "AVAILABLE"} onClick={() => downloadDocument(document.id)}>Scarica</button></li>)}</ul> : <p role="status">Non sono presenti documenti per questo dossier.</p>}
  </section>;
}
