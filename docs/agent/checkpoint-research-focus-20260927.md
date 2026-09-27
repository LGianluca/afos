# Ripresa AFOS: scelta del report e del bando

Prosecuzione: il [checkpoint successivo](checkpoint-grounded-answers-20260927.md)
descrive il candidato delle risposte strutturate, sul branch che include questo
blocco. Restano validi i vincoli di non avviare test/CI né aprire nuove PR.

Data: 27 settembre 2026. Branch `feat/research-focus-v1`.
Base: `b2a6aa28ed2076f75f005da5b123e62dfd2681a8`, HEAD della PR #75 aperta.
`main` resta alla baseline #74; questo candidato include e dipende dalla #75.

## Indicazione operativa corrente dell'utente

Proseguire autonomamente nello sviluppo senza avviare altri test API/web o CI.
L'utente segnala la probabile quota mensile GitHub Actions esaurita. La causa non
è stata confermata: la CI della #75 risulta fallita prima di eseguire gli step.
Non rilanciarla per diagnosticarla. L'apertura della #75 aveva attivato la CI;
questa conseguenza va evitata per i blocchi successivi.

Lavorare su branch senza PR aperte. Il workflow esistente parte su push a main
e PR verso main: non aggiornare tali riferimenti e non aprire nuove PR durante
questa fase. Nessun cambiamento al workflow o alle protezioni del repository.
Solo revisione dei sorgenti/diff; nessun test, lint, typecheck, build o smoke.
Questa istruzione sostituisce il flusso di verifica proposto nel checkpoint #75.

## Modifiche preparate

- Scelta del report intero o di un'opportunità tramite pulsanti nella chat.
- Contesto visibile nel compositore, conservato nel messaggio inviato e nei retry.
- Validazione BFF/API, autorizzazione nella conversazione e fingerprint idempotente.
- Fonti collegate al bando e passaggi citati prioritari, omissioni esplicite e audit.
- Migrazione nullable `20260927_0012`, esempi di configurazione e contratti OpenAPI.

Dettagli nel [contratto del candidato](../architecture/conversation-research-focus-v1.md).
La selezione non avvia una nuova ricerca, non acquisisce documenti/allegati e non
collega la conversazione al Rule Engine. Non certifica la fedeltà semantica LLM.

## Consegna e limiti

Implementazione sottoposta a sola revisione statica. Nessuna suite, test mirato,
compilazione, generazione OpenAPI, inferenza, migrazione o CI eseguita per questo
blocco. Gli snapshot sono stati modificati come dati, senza avviare l'applicazione.
La migrazione è scritta ma non applicata. Nessun merge, deploy o intervento sul VPS.

Il candidato va conservato sul branch senza aprire la PR; “blocco 76” è solo un
riferimento di pianificazione, non un numero di PR assegnato. Non considerarlo
validato per l'integrazione: i gate restano mancanti e documentati.
Prossimo sviluppo proposto: risposte strutturate con requisiti, date e importi
ancorati alle evidenze, mantenendo l'indicazione di non avviare test/CI.
