# Ripresa AFOS: scheda dati confermati

Checkpoint del blocco precedente. Prosecuzione nel
[checkpoint della valutazione](checkpoint-conversation-evaluation-20260927.md).

Data: 27 settembre 2026. Branch `feat/conversation-confirmed-facts-v1`.
Base remota: `6cf9943b89592dbbcdeab0431ae07bad69e15411`.
La catena include risposte strutturate, selezione report/bando e PR #75 aperta;
nessuno dei tre candidati successivi alla #75 ha una PR. `main` resta alla
baseline #74. Un numero di blocco proposto non è un numero di PR GitHub.

## Indicazione corrente dell'utente

Proseguire autonomamente senza avviare test locali/API/web, lint, typecheck,
build, smoke, CI, provider o migrazioni. Salvare su branch senza PR aperta;
non aprire PR, aggiornare la #75, scrivere main, integrare o distribuire.
Il sospetto di quota Actions esaurita non è una diagnosi confermata.
Nessuna modifica a workflow, protezioni, credenziali o ambiente PC/VPS.

## Implementazione candidata

- Scheda di undici dati della conversazione, compilabile anche senza report.
- Proposte dai profili dei cinque report più recenti, con citazione verificata
  nel messaggio utente e provenienza visibile; nessuna nuova chiamata LLM.
- Conferma esplicita, correzione e revoca per campo; storico con autore e data.
- Revisione e sequenza dei messaggi controllate al salvataggio, idempotenza,
  retry manuale identico in caso di esito di rete incerto.
- Campi mancanti e proposte diverse segnalati; nessuna valutazione semantica
  completa delle contraddizioni o verifica documentale.
- API, adapter DB, BFF, client e interfaccia collegati; importi come stringhe
  decimali, sedi distinte e nessuna promozione automatica delle inferenze.

Dettagli nel [contratto della scheda](../architecture/conversation-confirmed-facts-v1.md).
Migrazione `20260927_0013` dopo `0012` preparata, **non applicata**. Anche la
`0012` resta da applicare nell'ambiente autorizzato. Esempi ambiente aggiornati;
snapshot OpenAPI modificati editorialmente, senza generazione o confronto eseguito
contro l'applicazione. Nessuna nuova dipendenza.

## Stato delle verifiche e prosecuzione

Sola lettura dei sorgenti e del diff; nessun test o controllo applicativo.
Il candidato richiede ancora validazione prima di merge/deploy. Le prove delle
versioni precedenti non attestano queste modifiche. Il salvataggio remoto deve
restare sul branch dedicato, con messaggio `[skip ci]` come precauzione aggiuntiva,
senza apertura PR né avvio manuale di workflow.

Prossimo passo: collegamento esplicito a un Rule Pack approvato/versionato,
mappatura nei fatti tipizzati e snapshot delle revisioni confermate. La scheda
non alimenta ancora il motore, i dossier governati o il contesto delle risposte LLM.
Non trasferire automaticamente tra conversazioni le dichiarazioni raccolte.
