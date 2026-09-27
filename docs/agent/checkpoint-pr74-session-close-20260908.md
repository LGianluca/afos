# PR74: prova live eseguita e passaggio alla revisione

> Aggiornamento repository del 27 settembre 2026: la PR #74 è stata integrata il
> 9 settembre con commit `f827cfc`; la CI di main è riuscita nel run
> [34343787262](https://github.com/LGianluca/afos/actions/runs/34343787262).
> Le indicazioni «PR aperta» sotto fotografano la fase precedente al merge.
> I limiti di contenuto documentati restano aperti; merge e CI non li risolvono.
> Per la ripresa dello sviluppo usare il [checkpoint corrente](checkpoint-conversation-readability-20260927.md).
> Nessuna nuova verifica dei servizi locali o del VPS è stata eseguita.

Stato consolidato del 9 settembre 2026. Questo checkpoint sostituisce i piani
operativi precedenti, incluso il commento di chiusura dell'8 settembre.
**Percorso tecnico live verificato; PR aperta, non approvata e non dichiarata
pronta al merge.** Restano revisione umana e valutazione dei limiti sotto.
Nessun nuovo invio, retry o grant previsto. Servizi locali lasciati attivi.

## Correzioni della revisione finale, 9 settembre 2026

Questa sezione aggiorna lo stato della consegna; le sezioni successive conservano
le evidenze storiche della prova. Base remota main e3c626051c85250d1c1ad2d16a9c87b0510c6664,
head iniziale a619cc3ea14c7a522953cf5a27daf99f1bc54005 identica al remoto, worktree
pulito prima degli edit. La nuova consegna **non e solo documentale**:

- Correzione codice/test `ea19efdf7bc8647fc671c30d5168cbe20fd3a827`:
  context_limit durante la costruzione del contesto viene persistito nella claim
  autorizzata come FAILED, senza creare attempt o prenotare budget. Il catch e
  limitato a ProviderFailure/context_limit; gli altri errori si propagano.
  Autorizzazione, idempotenza, limite dei tentativi e finalizzazione provider
  restano invariati. Nessun cambiamento a migrazioni, prompt, fonti o default.
- Riproduzione HTTP prima della correzione: configurazione context_characters=8000,
  domanda valida di 8000 caratteri e precedente report PARTIAL nella stessa
  conversazione producevano 500/INTERNAL_ERROR. L'eccezione sfuggiva al try della
  generazione perche sollevata nella claim, lasciando il turno PENDING.
- Regressione HTTP mirata
  test_full_saved_context_http_preflight_and_manual_retry: **1 passed in 2.78 s**,
  PostgreSQL isolato afos_pr74_context_20260909, tutti i provider/reader simulati.
  Primo tentativo, replay della chiave e retry con chiave distinta restituiscono
  200/FAILED/context_limit, contatore zero, nessuna riga attempt, nessuna consume
  o richiesta provider. Rilettura HTTP coerente; messaggi/report immutati.
  Solo nel test, contesto aumentato a 24000: retry sul medesimo turno riuscito,
  un attempt e una chiamata simulata, una sola assistant aggiunta, reload stabile.
  Durante la costruzione del test corretti il confronto degli istanti UTC/Rome
  e la chiave sintetica attesa dal mock; nessuna modifica applicativa per essi.
- Ruff sui due file Python modificati passato. Nessuna full suite o ripetizione
  dei quattro test CI precedenti. Nessuna connessione al DB della prova manuale.
- Runbook reso autosufficiente per la ripresa: parametri pubblici della chat a
  2000, routing StreamLake, timeout 100/110/125 e BFF 140, comando launcher con
  --ledger/--epoch e lock esistenti. Placeholder privati, nessun segreto.
  Parametri verificati offline con configuration() e llm_settings_from_env();
  blocchi PowerShell analizzati sintatticamente senza eseguirli. Ripresa a saldo
  zero distinta dalla disponibilita delle tre chiamate della prova storica.
- Descrizione PR corretta sull'intero diff: migration 20260907_0011 aggiunge
  provider_audit JSONB nullable al tentativo esistente, vincolo oggetto/65536 byte,
  downgrade rifiutato se esistono audit. Nessuna modifica alla migrazione.
- Servizi della sessione live **non riavviati ne aggiornati**: codice applicativo
  caricato della prova 10ec674, config privata 2000 token. Il nuovo codice
  pubblicato non e stato applicato a quella sessione. Saldo storico verificato
  0 OR / 0 Exa / 0 ricerche; nessun grant, inferenza o modifica dei dati live qui.
- Limiti semantici, 30% sulla somma consulenza+formazione e Markdown testuale
  sotto restano aperti all'accettazione umana, senza correzioni delle risposte.

La CI storica a619cc3 era stata osservata una volta nella revisione precedente:
run 34339916509 in_progress, web SUCCESS e API in_progress. Non riletta.
La CI della nuova head sara letta una sola volta dopo l'ultimo push; SHA/run/stato
osservato nella consegna finale. Non attribuire il verde di 9437c880 alla nuova
correzione. Restano CI completa verde sull'HEAD, revisione delle correzioni,
decisione umana sui limiti e autorizzazione distinta prima del merge.

## Versioni, correzione CI e pubblicazione documentale

- Worktree: `C:/Users/lammi/Desktop/Projects/YepaResearch/afos-opportunity-research-v0/artifacts/pr74-provider-diagnostics`.
- Branch locale: `fix/conversation-scroll-budget-diagnosis`; head PR:
  `feat/openrouter-provider-v0`, repository LGianluca/afos, PR #74.
- Candidato applicativo: `10ec674cd271e5a848fdfda50e8e8a9e60ca29bf`.
- Precedente head documentale: `fa716ec8fa2902527ccdf9013693804ae7a65f3f`.
- Correzione esclusivamente test/checkpoint:
  `9437c8807e2c7d56bf422f42cbe76a0203a21ca7`.
- **CI verificata su 9437c880**: unica lettura conclusiva in questa fase del
  [run 34333334322](https://github.com/LGianluca/afos/actions/runs/34333334322),
  COMPLETED/SUCCESS. Web SUCCESS (fine 09:13:56 UTC), API SUCCESS
  (fine 09:41:17 UTC), nessun job fallito. Verificati gli step typecheck, build,
  BFF, mutations, browser conversazioni, Ruff, harness e pytest completo con
  PostgreSQL/JUnit. Nessun polling, rilancio o full suite locale.
- Il vecchio run 34277329818 su 10ec674 aveva quattro fallimenti nella stessa
  parametrizzazione: atteso unavailable anziche budget_exhausted. La correzione
  verifica blocco prima di consume, saldo invariato, zero tentativi/righe attempt
  e nessuna sesta richiesta provider. L'audit finale e quello della ricerca,
  dopo chat e chiarimento; replay e blocco preventivo non aggiungono audit.
  Restano le asserzioni su fasi, chiamate, ricerca e contenuto dell'audit reader.
  Quattro casi passati in 7.24 s su DB isolato afos_pr74_ci_20260909; non ripetuti.
- La successiva head pubblicata con questo checkpoint cambia **solo documenti**,
  non il codice/test di 9437c880. SHA documentale nella consegna e nella descrizione
  PR; non attribuire a tale SHA il verde del run precedente. CI della nuova head
  documentale non letta in questa fase.

## Esiti persistiti della prova

Conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea`, progetto
`0f4adc34-d8c6-4c78-b8f4-8831d7a654e0`.

| Passo | Tentativo | Esito | Token input/output | Risposta |
|---|---|---|---|---|
| Quarto turno, primo tentativo | a7d553ec-ba8b-48f0-becc-e928bff26146 | FAILED/incomplete_output, HTTP 200, finish_reason=length | 7282 / 1500 | Nessuna assistant persistita |
| Quarto turno, retry utente | 12c5f70c-6ea4-4644-aa81-89a75b7cad63 | SUCCEEDED, HTTP 200, finish_reason=stop | 7282 / 1615 | ad2a0786-b8d1-4739-93a9-8ca6872f3d2f, seq. 7 |
| Quinto turno, checklist utente | 8d2ec480-7c5a-4252-ae02-cbf4121d99da | SUCCEEDED, HTTP 200, finish_reason=stop | 6965 / 790 | 2631eeed-b355-45e7-9945-9206bc7318ac, seq. 9 |

Tutti e tre i tentativi hanno una sola richiesta OpenRouter, DeepSeek V4 Flash
via StreamLake, reasoning_tokens dichiarati 0. Nessun retry automatico/fallback.

- Quarto turno `c6e69a0c-94eb-4baa-82b0-af5c8500084b`, intent conversation,
  SUCCEEDED, due tentativi. Input originale `cbf856a3-c4bc-4123-bc75-9cfc846dbdcd`,
  seq. 6, mai reinviato o duplicato. Il precedente budget_exhausted a zero
  tentativi era un blocco preventivo; non conta come chiamata live.
- Al primo tentativo il config privato esplicitava 1500 token, parametro wire
  max_tokens. Risposta HTTP completa ma generazione troncata; 5433 caratteri
  attestati dall'audit, corpo integrale non catturato: utilita del testo non
  verificabile. Nessuna accettazione di length o salvataggio del frammento.
- Su autorizzazione, sola configurazione privata AFOS_LLM_MAX_OUTPUT_TOKENS
  portata da 1500 a **2000**. Backup conservato, nessun'altra chiave cambiata;
  **default applicativo ancora 1500**, massimo ammesso 2000. Il retry riuscito
  attesta max_output_tokens=2000 nell'audit. Timeout provider/orchestratore/
  deadline 100/110/125 s e BFF 140 s invariati; messaggio massimo 8000 caratteri /
  32000 byte UTF-8. Nessun cambiamento a prompt, validatori o selezione fonti.
- Quinto turno `46797f9f-c188-4e86-a6f0-d0f693a4994b`, conversation, SUCCEEDED,
  un tentativo. Input `6e10e94c-d0ba-43aa-888f-cb4ef073960b`, seq. 8, chiede la
  checklist breve e il controllo delle affermazioni su ordine cronologico ed
  esaurimento risorse. Salvato 12:02:51 e risposta 12:03:12 Europe/Rome.
- Terzo turno `d03575ae-88be-4e9d-9ea5-af2c21e5b7ab` preservato:
  FAILED/unavailable con tre tentativi storici, mai resettato o riaperto.
- **Nove messaggi univoci**, sequenze 1-9; nessun duplicato di input o risposte.
  Reload e riapertura dalla UI verificati per entrambe le risposte riuscite:
  stesso ID/testo/hash, tabelle conversazionali e ledger invariati, zero richieste
  di generazione durante le letture. Sessione diagnostica separata da quella utente.

| Risposta | Caratteri | SHA256 del testo |
|---|---|---|
| ad2a0786-b8d1-4739-93a9-8ca6872f3d2f | 5574 | b003b5182be7b4263337b6bfa665de4c8a09c21d733a319c8ae78638a4530c1c |
| 2631eeed-b355-45e7-9945-9206bc7318ac | 2532 | cb8cb72798ab77f5d797bf9f43c6eccb4f1875047f9327fa19fc59c284798c2e |

## Contesto e fonti realmente inviati

Report PARTIAL del secondo turno `cc772aa6-ccea-474c-aaf1-a9dd6ef394b7`,
report_sha256 `bd802827835a05da9a13e40a881e941c363982d560582420a6efe61577684e85`.
La ricostruzione offline coincide con l'audit saved_research, hash e omissioni,
e con conteggi/lunghezza dei messaggi del tentativo; non e una nuova inferenza.

| Tentativi | Messaggi | Estratti interi inclusi | Omissioni | Hash proiezione |
|---|---|---|---|---|
| Quarto turno, entrambi | Seq. 1-6, 22741 caratteri con proiezione | s1 text:1 (9237 caratteri), s2 text:1 (8766) | s3 text:1 | 18d00fd323b031ba8069cca6ba8a6897724e482bac07a3af3af0fe8d9ad8d8e1 |
| Checklist, quinto turno | Seq. 1-8, 22323 caratteri con proiezione | s1 text:1 (9237), s3 text:1 (1997) | s2 text:1; restano solo i metadati di s2 | 7fd52b6a88ae0575056be6b73b3c06714a328938c42d85ea101bc006dbb830c9 |

s1: Voucher digitalizzazione PMI 2026, portale Regione Piemonte (READ).
s2: IA e Cybersicurezza Alessandria-Asti, contributiregione.it (READ).
s3: AI Match Torino 2026, Fondazione Piemonte Innova (PARTIAL).

La risposta assistant precedente **ad2a0786, seq. 7, era inclusa nel contesto
della checklist**. La maggiore cronologia ha modificato lo spazio per le fonti;
non si assume che ogni turno riceva gli stessi estratti o tutto lo storico.
Fonti/report restano UNTRUSTED_DATA; dichiarazioni assistant non sono prove.
Nessuna nuova acquisizione di PDF/allegati, Exa o ricerca in questi tre tentativi.

## Consumi e stato operativo preservato

Il precedente +1 preparato non era applicato. L'utente ha autorizzato un massimo
complessivo di 3 OR, inclusivo del +1; registrato una sola volta sotto owner.lock
il grant `pr74-c6e69a0c-total3or-once-20260909`. Storico ed epoch preservati.

| Prenotazione OR | Tentativo | Evidenza |
|---|---|---|
| ea72ddbd-feec-4cb8-9bd2-1871bc03ec5a | Quarto, primo | 1 HTTP, risposta osservata, length |
| 647605ef-05c8-4574-964a-95da5033fd3a | Quarto, secondo | 1 HTTP, risposta osservata, stop |
| 315f886e-2a1d-4c17-9200-93dc553a6008 | Quinto, primo | 1 HTTP, risposta osservata, stop |

**Tre chiamate OR effettive**, tutte con osservazione finale; saldo finale
**0 OR / 0 Exa / 0 ricerche**. Nessuna prenotazione attiva o senza osservazione,
zero turni PENDING/RUNNING e zero attempt RUNNING. Il saldo non e dedotto dai
soli messaggi: riconciliati ledger, audit e log provider. Nessun rimborso/reset.

Il blocco UI a saldo zero e corretto anche in Conversazione: API restituisce
generation_blocked_by_budget=true e research_blocked_by_budget=true. Aggiorna
cronologia e stato non consuma budget. Ultimo turno riuscito: nessun retry da
eseguire. Il piano di nuovi invii/grant e terminato; nessuna azione automatica.

- API PID **436060**, porta 8000, readiness 200; Next **420400**, porta 3000;
  PostgreSQL **416904**, porta 55439. Lasciati attivi per richiesta utente;
  non riutilizzare PID senza una nuova identificazione.
- Stack invariato: deepseek/deepseek-v4-flash, streamlake/fp8, discovery Exa
  diretto per il percorso ricerca, confronto v3/prompt v0.6. Niente Astra.
- Config privata: `C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/config.json`.
- Ledger: `C:/Users/lammi/Desktop/Projects/YepaResearch/afos-openrouter-provider-v0/artifacts/openrouter-smoke/resume-8e2a970/budget.json`.
  Epoch `8e2a970ade3ed052fe09caa4090b564715cd46f0`; owner.lock conservato.
  Hash finale `19bee04d5eb24f556a1709553c3add82fc71a4937f0fe2cdb9c473e437463157`.
- Artefatti privati sotto `C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/`:
  pr74-session-close-20260908, pr74-resume-20260909-technical-01,
  pr74-manual-total3-20260909-01, pr74-output2000-20260909-01; backup config,
  autorizzazione, snapshot, log, ledger-before, grant-result, evidenze UI.
  Conservate anche tutte le catture precedenti e gli helper ignorati del worktree.
  Nessuna credenziale, config privata, cattura o risposta completa in questo commit.

## Limiti osservati e gate per la revisione

Il successo tecnico **non dimostra correttezza o completezza dei contenuti**.
La revisione deve valutare esplicitamente questi limiti, non considerarli risolti:

1. s1 attesta solo "Procedura / Bando a sportello" e irrilevanza della data di
   precaricamento per la graduatoria. La checklist riclassifica ordine cronologico
   e chiusura anticipata come interpretazioni, ma mantiene "per la normativa FESR,
   lo sportello implica cronologico" e "conseguenza logica": affermazioni non
   dimostrate dagli estratti inviati. Correzione semantica **incompleta**.
2. s1 applica il 30% alla **somma di consulenza e formazione**; la checklist lo
   colloca accanto alla sola consulenza, con formulazione imprecisa.
3. La UI mostra il Markdown come testo, inclusi i separatori della tabella.
   La checklist e visibile come ultima risposta prima dei report, ma non viene
   resa come tabella HTML. Nessuna modifica di rendering in questa fase.
4. Solo ultimo report e passaggi entro budget; allegati non letti, fonte s3
   parziale, nessuna attestazione di aggiornamento o ammissibilita. Gli audit
   provano provenienza/proiezione, non un validatore semantico generale.

Gate AGENTS.md ancora da soddisfare prima di dichiarare Done/merge:

- "CI completa verde sull'HEAD consegnato": verificata su 9437c880; il successivo
  commit solo documentale non ha una CI verificata qui. Non equiparare gli SHA.
- "Merge e deploy richiedono autorizzazione esplicita e gate/revisione umana":
  nessuna approvazione di revisione attestata; serve la decisione umana sul diff
  e sui limiti osservati, poi eventuale autorizzazione distinta al merge.
- "Un dossier esterno deve essere revisionato e rilasciato da una persona":
  nessun dossier esterno rilasciato; la prova di conversazione non sostituisce
  tale controllo ne una valutazione deterministica di ammissibilita.

La verifica tecnica live richiesta e stata eseguita; la correzione semantica
completa chiesta nell'ultimo messaggio non e dimostrata. Nessuna approvazione
implicita dei limiti, modifica di risposte/prompt/validatori/fonti/rendering,
ottimizzazione aggiuntiva, merge o deploy durante questa documentazione.
