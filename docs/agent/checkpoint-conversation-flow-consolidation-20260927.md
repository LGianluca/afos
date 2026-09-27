# Ripresa AFOS: consolidamento del percorso completo

Data: 27 settembre 2026. Branch `fix/conversation-flow-consolidation-v1`.
Base remota: `21a25ede5db16aa318ac3b960653feec68aa86c6`, rilascio/copia HTML.
Il candidato comprende tutta la catena dalla PR #75; main rimane `f827cfc`.

## Vincoli confermati

L'utente ha autorizzato il consolidamento tramite revisione dei sorgenti.
Restano sospesi test API/web, lint, typecheck, build, smoke, avvio/preview,
migrazioni, provider e CI. Nessuna nuova PR, aggiornamento della #75, modifica
a main, merge, deploy o accesso al VPS. Salvare con `[skip ci]` sul nuovo ramo.
Workflow e protezioni invariati; la quota Actions esaurita è un'ipotesi non verificata.

## Lavoro completato sui sorgenti

- Riletti i collegamenti tra ricerca/focus, risposta, conferma dati, mappatura
  di dichiarazioni/PDF, valutazione, dossier, revisione e rilascio.
- Coordinata la UI: variazioni note a conversazione/scheda rendono da ricaricare
  la preparazione della valutazione. Il retry incerto conserva il payload originale.
- Unificato il controllo del risultato persistito fra dettaglio, replay e dossier:
  digest artefatto, identità, sommario, risultato e riferimento allo snapshot.
- Allineati i lock delle letture consistenti con l'autorizzazione READ_PROJECT
  e il ricontrollo della sessione dopo l'attesa. Scheda e form restano consultabili
  con i permessi di lettura; il download richiede anche progetto attivo.
- Aggiunti controlli sul legame dei sommari degli storici al contesto richiesto
  e sul numero della revisione nella copia scaricata.

Nessun nuovo schema HTTP, migrazione, dipendenza o variabile ambiente. Le
proiezioni dei dossier e le copie esistenti non cambiano. Nessun dossier reale
è stato valutato, revisionato, rilasciato o trasmesso durante questo lavoro.

## Integrazione preparata

Il [piano di integrazione](../runbooks/conversation-flow-integration.md) riporta
gli 8 commit predecessori verificati, i passaggi e le responsabilità, le correzioni,
la sequenza `0011` → `0012` → `0013` → `0014` → `0015` → `0016` e la matrice
dei casi da validare. Propone una futura PR cumulativa quando l'utente riabiliterà
i gate, per evitare PR sovrapposte e ripetizioni della CI. Non è stata aperta.

Le cinque migrazioni nuove restano solo preparate. La CI verde di main e le
verifiche storiche della leggibilità non attestano questo candidato. Per questo
blocco è stata svolta soltanto revisione dei sorgenti e del diff; nessuna verifica
applicativa. Leggere Actions dopo il salvataggio senza avviare o rilanciare workflow.

Seguito proposto entro i vincoli attuali: rendere più guidata la navigazione fra
i passaggi già disponibili e migliorare i messaggi operativi, conservando
controlli umani e storico. L'integrazione eseguibile resta sospesa.
