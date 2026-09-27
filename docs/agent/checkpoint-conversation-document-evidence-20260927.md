# Ripresa AFOS: evidenze documentali dalla conversazione

Checkpoint storico. Il [checkpoint corrente](checkpoint-conversation-internal-dossier-20260927.md)
descrive il successivo dossier interno consultabile e la revisione umana.

Data: 27 settembre 2026. Branch `feat/conversation-document-evidence-v1`.
Base remota: `4b5792d1e13080777f3fc221cc2e7c830c713279`, valutazione governata.
La catena include scheda dati, risposte strutturate, selezione del bando e #75.
Nessuna PR aperta per questo branch; `main` resta alla baseline #74.

## Istruzione vigente

L'utente ha autorizzato il prossimo passo mantenendo la sospensione di test/API/web,
lint, typecheck, build, smoke, migrazioni, provider e CI. Sola revisione dei
sorgenti/diff. Salvare su branch dedicati senza PR, con `[skip ci]` aggiuntivo;
non aggiornare #75 o main, non integrare, distribuire o accedere al VPS.
Workflow e protezioni restano invariati. Quota Actions esaurita: ipotesi utente,
non causa verificata del fallimento precedente.

## Candidato implementato

- Selezione di dossier attivo appartenente al progetto della conversazione.
- Catalogo dei primi cento PDF AVAILABLE con storage registrato, hash e revisione.
- Mappatura alternativa alla dichiarazione: PDF, pagina, estratto, valore tipizzato
  e conferma umana, solo dove tutti i binding ammettono DOCUMENT/HUMAN_VERIFIED.
- Apertura PDF tramite download autorizzato esistente; URL temporaneo solo in memoria.
- Digest del contesto documentale, rilettura su conflitto, snapshot delle prove
  con autore/data della verifica, nome, hash e revisione del documento.
- Storico e replay precedenti compatibili per costruzione del contratto additivo;
  artefatto privato v2, nessuna nuova tabella/migrazione.

Il [contratto del blocco](../architecture/conversation-document-evidence-v1.md)
descrive flusso, confini e limiti. La verifica del PDF è umana: il server non
conta pagine, estrae testo o confronta l'estratto con i byte. Il digest registrato
non viene ricalcolato sullo storage durante la valutazione. Il nuovo flusso non
alimenta l'LLM e non produce automaticamente dossier revisionati/rilasciati.

Le migrazioni precedenti `0012`, `0013`, `0014` restano preparate e non applicate.
Snapshot OpenAPI aggiornati editorialmente, senza esecuzione di generatori o
confronti con l'applicazione. Nessuna nuova dipendenza o configurazione operativa.

## Verifiche e ripresa

Nessun test o controllo applicativo eseguito: candidato da validare prima di
merge/deploy. Leggere soltanto lo stato Actions del nuovo commit per controllare
che non siano partite esecuzioni; non avviarne o rilanciarne alcuna.

Prossimo blocco proposto: dossier interno consultabile dalla conversazione,
collegato alla valutazione e alle sue prove, con revisione umana esplicita.
Il rilascio esterno rimane successivo e supervisionato. Conservare la distinzione
tra risultati storici, stato corrente del progetto e decisioni di rilascio.
