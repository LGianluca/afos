# Ripresa AFOS: rilascio umano e copia esportabile

Checkpoint storico. Il seguito è nel
[checkpoint di consolidamento](checkpoint-conversation-flow-consolidation-20260927.md).

Data: 27 settembre 2026. Branch `feat/conversation-dossier-release-v1`.
Base remota: `e674ac9e04ad9fa75590af1f372ddeb9e4e392c2`, dossier interno.
Il branch prosegue la catena di candidati basata sulla PR #75. Nessuna nuova
PR, modifica a main/#75, integrazione, distribuzione o accesso al VPS.

## Vincoli vigenti

L'utente ha autorizzato il prossimo passo mantenendo sospesi test API/web, lint,
typecheck, build, smoke, migrazioni, avvio/preview dell'applicazione, provider e
CI. Solo lettura, editing e revisione di sorgenti/diff. Salvare su branch senza
PR e usare `[skip ci]`. Workflow e protezioni restano invariati. La quota Actions
esaurita rimane un'ipotesi dell'utente, non una causa verificata dell'errore CI.

## Candidato implementato

- Rilascio esplicito distinto dalla revisione interna, con note, conferma,
  autore/data server e legame a ultima revisione REVIEWED/digest corrente.
- Una copia per revisione, idempotenza per attore e storico paginato persistente.
- HTML autonomo con contenuto revisionato, provenienza e hash; download manuale
  verificato nel browser, stampabile anche in PDF. Nessun invio a destinatari.
- Nuova revisione o archiviazione bloccano nuovi download della copia precedente;
  i file già scaricati non sono revocabili. Lo storico resta consultabile.
- Controlli di autorizzazione, integrità e concorrenza lato server. READ_PROJECT
  per storico/download, UPDATE_PROJECT e progetto attivo per il rilascio.

Il [contratto](../architecture/conversation-dossier-release-v1.md) documenta API,
lock, persistenza, limiti e casi da verificare. Non si separano obbligatoriamente
autore/revisore/responsabile. Il rilascio conserva anche esiti negativi o non
determinabili e non attesta ammissibilità, qualifica professionale o firma digitale.
Il registry e i byte dei PDF non vengono riletti per produrre/scaricare la copia.

Migrazione `20260927_0016` preparata e **non applicata**, come `0012`–`0015`.
Nessuna dipendenza aggiunta. Snapshot OpenAPI full/v1 editati come dati JSON,
senza generatori. Nessun dossier reale è stato rilasciato o inviato.

## Stato e seguito

Sorgenti e diff rivisti; nessuna verifica applicativa eseguita, inclusa la resa
dell'HTML o la stampa. Candidato non validato per merge/deploy. Dopo il salvataggio
remoto leggere lo stato Actions del commit senza avviare/rilanciare workflow.

Prossimo blocco proposto: consolidamento del percorso conversazione → dati →
prove → valutazione → revisione → rilascio, con revisione trasversale dei sorgenti
e preparazione della sequenza di integrazione. Nessun gate eseguibile va
riattivato senza una nuova indicazione dell'utente.
