# Verifica locale: scroll e prosecuzione della conversazione

Nota storica: la successiva integrazione delle fonti salvate e la distinzione
budget nella UI sono nel [checkpoint candidato PR74](checkpoint-pr74-conversation-candidate.md).

La conversazione deve essere scorrevole dentro AppShell, che vincola il main
alla viewport e ne nasconde l'overflow. Senza un contenitore interno scorrevole,
la cronologia cresce oltre il main e il composer non e raggiungibile con la
rotella. Playwright puo nascondere il difetto: scrollIntoView e focus possono
muovere anche un contenitore con overflow hidden.

La correzione limita ConversationWorkspace all'altezza disponibile, abilita
overflow-y auto, impedisce la compressione verticale dei figli e rende la
regione raggiungibile da tastiera. Non aggiunge scroll automatico, non rimonta
il composer e non cambia il layout delle altre pagine.

## Verifica mirata

- `npm run test:conversations`: backend sintetico, invio e chiarimento,
  prosecuzione, report persistenti, riapertura senza generazione. Il controllo
  condiviso `tests/conversation-scroll.mjs` usa rotella, incrementi in pixel
  assimilabili a un gesto trackpad, PageDown, Ctrl+Home e Ctrl+End. Verifica
  viewport 1365x800 e 390x560, report espansi, estremi raggiungibili, bozza e
  posizione di lettura conservate dopo refresh GET. Non attesta hardware fisico.
- `test_conversation_research_continuation.py`: estrazione sintetica attraverso
  il serializzatore di produzione. I messaggi utente conservano ordine, testo
  e identificativi; gli assistant non diventano dichiarazioni. Un territorio
  INFERRED richiede un ulteriore chiarimento normale, con dati precedenti
  conservati. Dopo conferma esplicita si prosegue verso discovery simulata.
  Questo test non attesta la correttezza semantica di un output LLM storico.
- Eseguiti 72 test nei file continuation, research, exa e smoke_ledger, Ruff,
  typecheck, build e test browser delle conversazioni. Nessuna full suite locale.
  Il primo build sandbox non poteva scaricare i font; il build con accesso ai
  font configurati e passato. Nessuna modifica alle dipendenze.
- Controllo aggiuntivo nello stack locale autenticato sui messaggi gia salvati,
  con invio/tentativi e richieste esterne bloccati nel browser di verifica.
  Il processo Next dev ha acquisito la correzione senza riavviare API o database.

## Limiti della diagnosi della prosecuzione

Un report salvato appartiene al turno indicato dal suo endpoint GET, non al
messaggio piu recente. Un turno fallito non sostituisce i report precedenti.
La disponibilita dei connettori esposta alla UI non certifica il residuo del
ledger operativo locale, condiviso fra conversazioni e probe.

Prima di un retry occorre correlare audit del tentativo, log attivi e ledger:
il successo della fase profile non implica che discovery disponga di budget.
Exa puo fallire con unavailable e zero HTTP alla prenotazione locale. Non
trattare quel caso come errore di parsing, timeout o rifiuto remoto, e non
modificare il backend per eludere un budget esaurito.

Conservare distinti contesto ricostruito offline e payload storico acquisito.
Se il secondo profilo non e stato conservato, non certificare la sua semantica:
la provenienza letterale non prova che una sede aziendale sia la sede
dell'investimento. Campi assenti, inferiti o con piu valori non confermati
producono domande; lo schema non conserva una ragione distinta per ogni lacuna.

Nessun messaggio, report, audit o ledger operativo e stato modificato. Nessun
grant, retry, inferenza, merge o deploy. BFF/mutations e full API PostgreSQL non
rieseguiti per questo diff UI; CI completa sull'HEAD da consegnare ancora da
eseguire. Gli identificativi e la correlazione della sessione restano nel
resoconto operativo locale, fuori dai file versionati.
