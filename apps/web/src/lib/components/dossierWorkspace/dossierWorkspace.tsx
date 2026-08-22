"use client";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { afosApi } from "@/lib/api/afosApiClient";
import type { DossierView, DocumentMetadataView } from "@/lib/types/viewModels.types";

export function DossierWorkspace({ o, w, p, dossier, documents }: { o: string; w: string; p: string; dossier: DossierView; documents: DocumentMetadataView[] }) {
  const router = useRouter(); const [name, setName] = useState(dossier.name); const [busy, setBusy] = useState(false);
  async function rename(e: FormEvent) { e.preventDefault(); setBusy(true); try { await afosApi.intake.updateDossier(o,w,p,dossier.id,{display_name:name.trim()}); router.refresh(); } finally { setBusy(false); } }
  async function archiveDossier() { setBusy(true); try { await afosApi.intake.archiveDossier(o,w,p,dossier.id); router.push(`/projects/${p}/dossiers`); router.refresh(); } finally { setBusy(false); } }
  async function register(e: FormEvent<HTMLFormElement>) { e.preventDefault(); const data = new FormData(e.currentTarget); setBusy(true); try { await afosApi.intake.registerDocument(o,w,p,dossier.id,{display_name:String(data.get("name")),media_type:String(data.get("mediaType")),byte_size:Number(data.get("byteSize")),sha256_digest:String(data.get("sha256"))}); e.currentTarget.reset(); router.refresh(); } finally { setBusy(false); } }
  return <section id="main-content"><h1>{dossier.name}</h1><form onSubmit={rename}><label>Nome <input value={name} onChange={e=>setName(e.target.value)} required maxLength={200}/></label><button disabled={busy}>Rinomina</button></form><button type="button" onClick={archiveDossier} disabled={busy}>Archivia dossier</button><h2>Metadati documenti</h2><form onSubmit={register}><label>Nome <input name="name" required maxLength={200}/></label><label>Media type <input name="mediaType" required/></label><label>Byte <input name="byteSize" type="number" min="0" required/></label><label>SHA-256 <input name="sha256" pattern="[0-9a-f]{64}" required/></label><button disabled={busy}>Registra metadati</button></form><ul>{documents.map(document=><li key={document.id}>{document.name} · {document.mediaType} · {document.byteSize} bytes <button type="button" disabled={busy} onClick={async()=>{setBusy(true);try{await afosApi.intake.archiveDocument(o,w,p,dossier.id,document.id);router.refresh();}finally{setBusy(false)}}}>Archivia</button></li>)}</ul></section>;
}
