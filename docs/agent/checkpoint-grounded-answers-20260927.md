# Ripresa AFOS: risposte strutturate collegate alle evidenze

Checkpoint storico del blocco precedente. Prosecuzione nel
[checkpoint della scheda dati](checkpoint-conversation-facts-20260927.md).

Data: 27 settembre 2026. Branch `feat/evidence-grounded-answers-v1`.
Base remota: `36b693b2eee5ced3699d2d8a90e46a3d7edc64e8`, candidato di selezione
del report/bando. La catena include la PR #75 aperta, non integrata, e il blocco
di selezione su branch senza PR. `main` resta alla baseline #74.

## Indicazione corrente

L'utente ha approvato questo sviluppo mantenendo il vincolo di non avviare test,
CI, lint, typecheck, build o smoke. Lavorare su un branch senza PR aperta, non
aggiornare la #75 o main. Nessun merge, deploy, intervento sul VPS o migrazione.
Le regole del workflow e le protezioni del repository restano invariate.

## Candidato preparato

- Risposte con requisiti, importi, scadenze e documenti, più chiarimenti eventuali.
- Distinzione tra informazioni dalla fonte, interpretazioni, dati mancanti e
  possibili discordanze; il controllo delle citazioni non certifica la semantica.
- Output JSON interno richiesto ai provider e validato al salvataggio, con
  confronto del contesto rispetto all'audit originale del tentativo.
- Citazioni ammesse solo se letterali in passaggi realmente forniti al modello.
- Markdown prodotto dal server, con estratti e link alle fonti salvate.
- Rifiuto di output non conforme senza pubblicazione, con retry solo manuale e
  conservazione dei metadati d'uso disponibili.

Il [contratto del candidato](../architecture/conversation-grounded-answers-v1.md)
descrive limiti, persistenza e casi ancora da verificare. Nessuna nuova migrazione
o modifica API pubblica in questo blocco; quella del blocco precedente resta
scritta ma non applicata. Nessun cambiamento a modelli, budget o credenziali.

## Verifiche e prosecuzione

Sola revisione statica dei sorgenti, degli adapter e del diff. Nessun controllo
eseguito contro applicazione, database, browser o provider. Il candidato non è
validato per merge/deploy. Non attribuire a questo codice verifiche delle versioni
precedenti. Conservarlo su branch senza aprire PR; il numero del blocco non è un
numero di PR assegnato da GitHub.

Prossimo blocco proposto: raccolta e conferma dei dati necessari ai Rule Pack
esistenti, con provenienza esplicita, prima di collegare una conversazione a una
valutazione deterministica. Non promuovere automaticamente sintesi LLM o citazioni
letteralmente valide a fatti confermati dall'utente.
