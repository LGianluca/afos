# PR74: diagnosi storica del candidato conversazione

La prova live successiva e stata eseguita. Stato operativo e risultati nel
[checkpoint consolidato](checkpoint-pr74-session-close-20260908.md), che prevale
su questa diagnosi storica. Nessun nuovo invio, grant o retry previsto.

Base b60c67f451bb8367ad0da9186137a44d04dc489d. Worktree:
`C:/Users/lammi/Desktop/Projects/YepaResearch/afos-opportunity-research-v0/artifacts/pr74-provider-diagnostics`.
Branch di lavoro `fix/conversation-scroll-budget-diagnosis`; pubblicazione in
`feat/openrouter-provider-v0`, head della PR #74. SHA finale e singola lettura CI
sono registrati nel checkpoint operativo pubblicato nella PR dopo il push.
Questo documento conserva la diagnosi precedente alla prova live; non costituisce
approvazione della PR o autorizzazione al merge.

## Diagnosi dai dati persistiti, senza inferenze

Conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea`.

- Primo turno `c08e7110-2511-46d4-b4cc-135cbdaf222b`, messaggio sequenza 1:
  SUCCEEDED/NEEDS_INFORMATION, un tentativo. Chiarimento assistant sequenza 2.
- Secondo turno `cc772aa6-ccea-474c-aaf1-a9dd6ef394b7`, risposta user sequenza 3:
  primo tentativo fermato al budget Exa; secondo tentativo
  `7290d799-14f1-4711-9dc6-058b2ba5d434` completato con report PARTIAL e
  assistant sequenza 4. Non e questo il turno esaurito.
- Alle 20:22:20 UTC dell'8 settembre il confronto ha inviato 45180 byte;
  risposta HTTP 200 completa, stop, 60733 ms, 12805/2680 token,
  request ID `gen-1788898940-SvEQU29BW7Tz45KryYVd`.
  Rifiuto `evidence_resolution/date_not_in_selected_evidence`, non timeout
  o mancanza di budget del confronto. Nessun indebolimento del validatore.
  Il corpo integrale di questa risposta non e catturato: non si attribuisce
  il rifiuto a una specifica data non conservata. Audit e rifiuti analoghi
  nelle catture precedenti permettono replay offline del boundary.
- Terzo turno `d03575ae-88be-4e9d-9ea5-af2c21e5b7ab`, domanda sequenza 5:
  intent persistito opportunity_research, tre tentativi FAILED/unavailable
  alle 20:24:54, 20:24:57 e 20:24:58 UTC. "Tentativi esauriti" appartiene a
  questo turno. Tre POST attempts distinti nel log BFF; nessuna nuova
  prenotazione o HTTP provider. Il codice/UI non esegue retry automatici;
  i log non attestano da soli il gesto fisico che ha originato quei POST.
- Contesto di ciascun tentativo: cinque messaggi, 824 caratteri; il profiler
  riceve i tre user in ordine, non gli assistant come dichiarazioni. Nessun
  report, fonte o estratto del secondo turno e passato al vecchio percorso.
  Anche la vecchia modalita conversation non includeva i report salvati.
- Disponibili nel DB ma assenti dall'approfondimento: fonte s1 Voucher
  Regione Piemonte READ, 9237 caratteri; s2 READ, 8766; s3 PARTIAL, 1997.
  Tre anchor text:1. Link/allegati non acquisiti non sono fonti lette.

Ultimo ciclo autorizzato: due POST OpenRouter e un POST Exa/ricerca, prenotazioni
`c60ec1db-d6a6-4e1a-bd6a-2cb8bc37469c`,
`2ee870cb-ce9b-4cac-97b3-e071514961a3`,
`5b7f589c-448d-4993-a652-c8ef6d909ac3`.
Costi OR osservati USD 0.000142548 + 0.00152586; Exa stima USD 0.007.
Il tetto operativo USD 0.10 non e un hard cap monetario implementato da AFOS.
Totali cumulativi ledger: 24 OR, 5 Exa, 8 ricerche concessi e prenotati.
Saldo alla preparazione **0 OR / 0 Exa / 0 ricerche**. I tre fallimenti del
terzo turno non consumano ulteriori prenotazioni, ma hanno consumato i tre
tentativi applicativi. Storico preservato, nessun grant aggiuntivo qui.

## Correzione circoscritta

- Nessun nuovo intent, endpoint, modello, dipendenza o schema DB. Contratto
  report v0 e schema confronto v3/v0.6 invariati. DeepSeek/StreamLake ed Exa
  diretto invariati. Due flag opzionali/default false nella risposta TurnList
  rendono esplicito il blocco budget, distinto dalla disponibilita connettori;
  error_code aggiunge budget_exhausted. Snapshot/baseline aggiornati solo per
  queste aggiunte compatibili. Nessuna nuova entita di prodotto o wallet.
- La modalita conversation legge, nella UoW tenant-scoped della claim, l'ultimo
  report SUCCEEDED della stessa conversazione precedente al nuovo input.
  Usa profilo, stato, limiti e fino a tre fonti con passaggi interi. Non cerca
  in altre conversazioni, progetti o tenant. Nessuna rete dentro la UoW.
- Report/fonti sono dati UNTRUSTED_DATA distinti dalle dichiarazioni user.
  Conservati turn_id, hash del report, hash della proiezione, hash sorgenti e
  anchor nell'audit del tentativo, anche su fallimento. Nessun testo nei log.
  Budget di contesto condiviso con i messaggi; omissioni dichiarate senza
  riscrivere o tagliare passaggi. In caso di contesto pieno il limite resta
  fail-closed. La risposta e un messaggio assistant persistito, non un nuovo
  report di ricerca ne un esito del Rule Engine.
- La UI distingue nuova ricerca da approfondimento delle fonti salvate e
  identifica temporalmente i report precedenti. Il budget insufficiente
  disabilita invio/retry e non suggerisce altri invii verso lo stesso blocco.
  La claim verifica il saldo attuale prima di iniziare/contare un tentativo;
  la prenotazione resta autoritativa e protegge anche le corse fra conversazioni.
- Consolidata la correzione scroll: contenitore limitato alla viewport,
  overflow auto e accesso da tastiera, senza scroll automatico o reset bozza.

## Verifiche e limiti

Verifiche mirate: adapter chat/OpenRouter, nuovo riuso fonti e omissioni,
disponibilita budget, HTTP e boundary contratti. Due regressioni PostgreSQL
su database separato `afos_pr74_final_tests`: report parziale -> approfondimento
salvato/riapribile, isolamento, idempotenza, turno distinto; budget senza
consumo di tentativi. Nessuna fixture distruttiva contro il DB dello smoke.
Replay delle catture precedenti conserva i rifiuti delle date senza correggerli.
Build, typecheck, mutations, regressione browser conversazioni con reload,
budget, assenza duplicati e scroll. BFF eseguito in copia temporanea per il
lock del Next dev attivo. Nessuna full suite API locale; CI completa al push.

Limiti accettati: ultimo report soltanto; nessuna nuova lettura di PDF/allegati;
nessuna garanzia di aggiornamento o completezza; nessun validatore semantico
generale della risposta libera. Date non sostenute restano rifiutate nel
confronto strutturato. Report PARTIAL e risposte che dichiarano lacune sono
esiti utili, non motivo di ulteriori ottimizzazioni in questa PR.

Proiezione offline sul caso reale iniziale: interi s1 e s2, s3 omessa esplicitamente,
payload messaggi circa 24 KB sotto il limite adapter 100000 byte. Confermata
successivamente nell'audit dei due tentativi del quarto turno. La checklist
successiva ha incluso s1/s3, omettendo il passaggio s2 per il contesto maggiore.

## Esito successivo e revisione

La prova live ha verificato riuso fonti, risposta persistita, continuita verso
una checklist e reload senza inferenza. Tre chiamate OR complessive, saldo zero,
nove messaggi univoci; quarto e quinto turno riusciti, terzo turno preservato.
Primo tentativo troncato a 1500, retry riuscito dopo sola configurazione privata
a 2000; default applicativo invariato. CI SUCCESS su 9437c880, distinta dalla
successiva head documentale. Restano limiti semantici e di rendering documentati
nel checkpoint, revisione umana e gate prima del merge. Servizi lasciati attivi;
nessun nuovo invio, grant, retry, merge, deploy o pulizia distruttiva pianificato.
