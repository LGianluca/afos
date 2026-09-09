# PR74: chiusura sessione e ripresa

## Ripresa tecnica del 9 settembre 2026

Questo aggiornamento descrive lo stato corrente; la chiusura dell'8
settembre sotto resta storica. Letti AGENTS.md del repository e del worktree,
guida harness, runbook, checkpoint candidato e
[commento definitivo](https://github.com/LGianluca/afos/pull/74#issuecomment-5591909610).
PR **non conclusa**. Nessun grant, inferenza, invio, retry, merge o deploy.

### Git e correzione CI circoscritta

- Percorso e branch verificati: worktree esatto indicato sotto,
  `fix/conversation-scroll-budget-diagnosis`.
- Precedente head documentale `fa716ec8fa2902527ccdf9013693804ae7a65f3f`; candidato applicativo
  `10ec674cd271e5a848fdfda50e8e8a9e60ca29bf`. Fra i due SHA cambiano soltanto
  questo checkpoint e il runbook (207 inserimenti, 59 rimozioni). Git inizialmente
  pulito. Il commit di correzione contiene soltanto il test e questo checkpoint;
  il codice applicativo resta quello del candidato. Prima della pubblicazione,
  head PR e ls-remote confermano entrambi fa716ec8, uguale alla base locale:
  nessuna divergenza. Destinazione esplicita HEAD:feat/openrouter-provider-v0,
  senza force-push; il branch locale non ha upstream configurato.
- Esito run `34277329818` assunto dalla lettura conclusa del coordinatore:
  web SUCCESS; API FAILURE, 4 failed / 3903 passed / 2 skipped. Nessuna nuova
  lettura dello stato, nessun polling; check della head documentale non letti.
- Causa confermata nel codice: la claim controlla il budget prima di creare
  attempt e restituisce FAILED/budget_exhausted. Il test parametrizzato
  `test_configured_app_chat_clarification_research_reload_and_private_audit`
  attendeva ancora unavailable e indicizzava gli audit contando il tentativo
  preventivamente rifiutato, che ora non esiste.
- Solo test modificato: atteso budget_exhausted, attempt_count zero, nessuna
  riga attempt del turno rifiutato, consume mai invocato e saldo invariato;
  conservata l'asserzione di cinque sole chiamate provider simulate. Tre audit
  effettivi, verifica del report sull'ultimo audit. Identita verificata dal flusso:
  chat, chiarimento e ricerca vengono eseguiti sequenzialmente; gli audit sono
  ordinati per created_at. Il replay SUCCEEDED non aggiunge attempt e il turno
  budget-blocked non ne crea. Quindi l'ultimo dei tre e la ricerca, non il
  chiarimento. Restano le asserzioni sulle quattro fasi profile/discovery/
  source_acquisition/comparison, tre richieste provider, una ricerca web e
  contenuto completo dell'audit reader (stato, HTTP, durata, caratteri).
  Nessun comportamento applicativo modificato, nessun ulteriore edit del test.
- Eseguiti esclusivamente i quattro casi parametrizzati: **4 passed in 7.24s**,
  zero skip, provider HTTP simulati e credenziali sintetiche. PostgreSQL dedicato
  `afos_pr74_ci_20260909`, creato sul cluster locale; mai usato il database manuale
  per le fixture downgrade/upgrade. Ambiente del test ripulito da credenziali
  provider ereditate. JUnit ignorato: `artifacts/pr74-ci-targeted-20260909.xml`.
  Ruff sul solo file modificato e git diff --check passati. Nessuna full suite
  locale o ripetizione dei gate web. Test e Ruff non ripetuti alla pubblicazione:
  file test invariato. Solo diff-check ripetuto per gli aggiornamenti documentali.
  Una sola lettura CI prevista sul nuovo SHA dopo il push, senza attesa o polling;
  SHA/run/stato osservato saranno nella consegna, senza un commit autoreferenziale
  per incorporare l'esito CI. Nessun verde finale anticipato.

### Servizi, preservazione e UI verificata

- All'ingresso API/web senza listener; anche il cluster storico 55439 era fermo
  (`pg_ctl status`: no server running), contrariamente allo stato dell'8 settembre.
  Riavviato esclusivamente il cluster originale sotto
  `afos-openrouter-provider-v0/artifacts/openrouter-smoke/data`, senza initdb,
  migrazioni o bootstrap del DB manuale. Poi usati i comandi API/web del checkpoint
  con configurazione, ledger ed epoch originali, enable-live e nessun capture-dir.
- Listener finali: PostgreSQL **416904**, `127.0.0.1:55439`; API **425076**,
  `127.0.0.1:8000`, GET /ready 200; web launcher **288104**, Next **420400**,
  porta 3000. Servizi lasciati avviati per il percorso manuale.
- Nuove evidenze private, senza sovrascrivere lo storico:
  `C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/pr74-resume-20260909-technical-01/`:
  before.json, after.json, final.json, no-consumption.json, ui-readiness.json,
  ui-retry.png, services-start.json e log nuovi API/web/PostgreSQL.
  Helper ignorati nel worktree: artifacts/pr74_resume_read.py e pr74_resume_ui.cjs.
- Hash prima/dopo e rispetto alla chiusura precedente identici per configurazione,
  ledger e tutte le righe di conversations/messages/turns/attempts, report e audit
  inclusi: 11/14/10/16. Ledger SHA256 resta
  `cadbb38c7a6ab3d78cd40ca6b66d0f38bef5c33b16c398584152aa5de8d2ad81`.
  Saldo **0 OpenRouter / 0 Exa / 0 ricerche**. Zero turni PENDING/RUNNING,
  zero attempt RUNNING; zero eventi openrouter_call, exa_discovery_call e
  conversation_attempt_started nei nuovi log API. Nessuna nuova prenotazione.
- Sessione browser diagnostica autenticata tramite normale login UI, poi chiusa;
  nessuna sostituzione della sessione browser dell'utente. Consentiti GET/HEAD
  locali e soltanto POST login. Nessun POST turns/attempts o accesso a fonti esterne.
  Tre richieste diagnostiche Next dev /__nextjs_original-stack-frames bloccate
  nel controllo finale; nessun pageerror. Helper corretto per selettori/attese
  e confronto Unicode, senza modifiche applicative.
- Report del secondo turno **PARTIAL**, fonti s1/s2/s3 leggibili dalla UI con
  estratti espansi di 9237/8766/1997 caratteri; report identico dopo reload.
  Quarto messaggio presente una sola volta anche dopo reload. Terzo turno
  d03575ae resta FAILED/unavailable con tre tentativi, immutato.
- Quarto turno c6e69a0c resta ultimo, intent **conversation**,
  **FAILED/budget_exhausted**, attempt_count **0**, zero righe attempt,
  nessuna prenotazione o risposta assistant. Testo effettivo salvato (manca
  soltanto il punto finale rispetto alla domanda prevista; non modificato):

  > Riprendi la mia domanda precedente sul Voucher digitalizzazione PMI 2026 usando le fonti salvate. Distingui documenti, tempi, intensità e informazioni non disponibili

- UI iniziale: **Conversazione · approfondisci le fonti salvate**; un solo
  pulsante **Riprova risposta**, visibile ma disabilitato per budget, invio
  disabilitato. **Aggiorna cronologia e stato** e reload verificati senza inferenza.
  Dopo un futuro grant autorizzato separatamente di +1 OR, zero Exa/ricerche,
  usare Aggiorna cronologia e stato, verificare che il quarto turno sia ancora
  ultimo e premere Riprova risposta una sola volta, esclusivamente a cura utente.
  L'abilitazione dopo grant deriva dal codice di disponibilita corrente: non
  simulata sul DB reale e non verificata live in questa sessione.
- Stack verificato invariato: deepseek/deepseek-v4-flash, endpoint streamlake/fp8,
  discovery Exa diretto, plugin web OpenRouter disabilitato, confronto v3 e
  prompt v0.6. Il percorso conversation chiama una sola complete, senza discovery
  o acquisizioni; trasporto senza retry automatici/redirect e allow_fallbacks false.
  Nessuna integrazione Astra o modifica prompt. Il futuro +1 OR e compatibile
  con tale percorso; non e stato concesso.
- Resta da accertare live, dopo autorizzazione esplicita e retry dell'utente:
  risposta sulle fonti salvate e relativo audit saved_research, persistenza,
  reload senza inferenza, assenza duplicati e consumi esatti 1 OR / 0 Exa /
  0 acquisizioni / 0 ricerche. Restano la prova live e i gate CI finali.

### Grant preparato, NON autorizzato e NON eseguito

Preflight read-only ripetuto prima della pubblicazione: saldo 0 OR / 0 Exa /
0 ricerche; quarto turno e hash preservati; /ready 200 e listener invariati.
La procedura locale ignorata `artifacts/pr74_grant_turn4.py` e pronta; eseguita
soltanto senza argomenti (applied=false). Non usa configurazione con segreti,
non scrive nel DB e non invoca provider. Non rieseguire il vecchio helper del
secondo turno: contiene altre quantita e PID storici.

Solo DOPO una nuova autorizzazione esplicita, dalla root di questo worktree:

1. Ricontrollare identita/PID dell'API, zero elaborazioni attive e quarto turno
   invariato. Arrestare ordinatamente solo l'API, attualmente PID 425076, tramite
   helper console gia conservato; non riutilizzare il PID senza verifica:

   ```powershell
   C:/Python313/python.exe artifacts/local_console_signal.py 425076 --send
   ```

   Attestare shutdown completo, processo uscito e porta 8000 libera. Web e
   PostgreSQL restano avviati. Nessun arresto e stato eseguito nella preparazione.
2. Applicare una sola volta il comando pronto:

   ```powershell
   C:/Python313/python.exe artifacts/pr74_grant_turn4.py --apply
   ```

   Il comando acquisisce l'owner.lock originale, altrimenti fallisce: non puo
   scrivere mentre l'API ne e proprietaria. Sotto lock carica il ledger esatto
   indicato sotto con epoch `8e2a970ade3ed052fe09caa4090b564715cd46f0` e usa:

   ```python
   budget.grant_services(
       "pr74-c6e69a0c-plus1or-once-20260909",
       openrouter_posts=1, exa_posts=0, searches=0,
   )
   ```

   ID fisso: se gia presente con le stesse quantita, restituisce no-op anche se
   il credito e stato successivamente consumato; quantita discordanti bloccano
   l'operazione. Non cambiare ID per ripetere il comando. Il lock interprocesso
   evita corse fra due esecuzioni, oltre all'idempotenza di grant_services.
   Per il primo inserimento richiede hash ledger originale e saldo 0/0/0,
   quarto turno ultimo con zero tentativi e nessuna elaborazione attiva.
   Dopo il grant verifica saldo 1/0/0 e ledger identico rimuovendo solo il nuovo
   grant dal confronto: epoch, storico, prenotazioni e osservazioni conservati.
   Hash delle quattro tabelle conversazionali verificati invariati; nessun reset.
3. Riavviare soltanto l'API con il comando del checkpoint e nuova directory log,
   stesso config/ledger/epoch. Verificare /ready e saldo 1/0/0. L'avvio non
   esegue inferenze. Dalla UI usare Aggiorna cronologia e stato; il retry sul
   quarto turno resta esclusivamente manuale, a cura utente.

Preparazione e pubblicazione non autorizzano questa procedura. Il blocco della
UI resta attivo a saldo zero; PR aperta e non conclusa.

## Chiusura storica dell'8 settembre 2026

Sessione dell'8 settembre 2026. PR aperta, **non conclusa**. Nessun nuovo grant,
inferenza, retry, test, merge o deploy durante questa chiusura.
Questo checkpoint sostituisce le istruzioni operative precedenti; la diagnosi
storica resta in [checkpoint candidato](checkpoint-pr74-conversation-candidate.md).

## Candidato, Git e CI

- Candidato applicativo: `10ec674cd271e5a848fdfda50e8e8a9e60ca29bf`.
- Branch locale: `fix/conversation-scroll-budget-diagnosis`.
- PR [#74](https://github.com/LGianluca/afos/pull/74), branch remoto
  `feat/openrouter-provider-v0`; HEAD verificata uguale al candidato prima
  della pubblicazione di questo aggiornamento esclusivamente documentale.
- Worktree esatto:
  `C:/Users/lammi/Desktop/Projects/YepaResearch/afos-opportunity-research-v0/artifacts/pr74-provider-diagnostics`.
- Git pulito sul candidato prima degli edit documentali. Nessuna modifica
  applicativa locale da consolidare: scroll e prosecuzione inclusi nel candidato.
  SHA documentale distinto pubblicato nel commento finale della PR e nella
  consegna; non cambia il codice del candidato.
- Unica lettura CI di questa chiusura: run
  [34277329818](https://github.com/LGianluca/afos/actions/runs/34277329818),
  SHA `10ec674cd271e5a848fdfda50e8e8a9e60ca29bf`.
  Web SUCCESS (20:52:39-20:54:47 UTC); API IN_PROGRESS (inizio 20:52:35 UTC).
  Nessuna attesa o polling successivo. La CI dell'aggiornamento documentale
  non viene riletta in questa sessione. Non e attestato il verde completo.

## Ultimo blocco effettivamente persistito

Conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea`, progetto
`0f4adc34-d8c6-4c78-b8f4-8831d7a654e0`.

| Turno | Input | Stato verificato |
|---|---|---|
| `c08e7110-2511-46d4-b4cc-135cbdaf222b` | seq. 1 | SUCCEEDED, chiarimento NEEDS_INFORMATION |
| `cc772aa6-ccea-474c-aaf1-a9dd6ef394b7` | seq. 3 | SUCCEEDED, report PARTIAL con fonti, 2 tentativi |
| `d03575ae-88be-4e9d-9ea5-af2c21e5b7ab` | seq. 5 | FAILED/unavailable, 3 tentativi esauriti, opportunity_research |
| `c6e69a0c-94eb-4baa-82b0-af5c8500084b` | seq. 6 | FAILED/budget_exhausted, **0 tentativi**, conversation |

Il quarto messaggio **e stato salvato**, non e soltanto una bozza:
`cbf856a3-c4bc-4123-bc75-9cfc846dbdcd`, 8 settembre 22:57:07.168485
Europe/Rome (20:57:07 UTC). Il turno lo collega mediante input_message_id.
Log API/BFF: POST turns 201, POST attempts 200; quest'ultimo e un rifiuto
applicativo preventivo, senza creare righe attempt. Nessuna risposta assistant
del quarto turno. Intent persistito `conversation`: il gesto fisico sul
selettore non e ricostruibile dai soli log, il percorso backend si.

Saldo effettivo letto dal ledger: **0 POST OpenRouter / 0 POST Exa / 0 ricerche**.
Totali storici concessi e prenotati: 24 OR / 5 Exa / 8 ricerche. Ultima
prenotazione `5b7f589c-448d-4993-a652-c8ef6d909ac3` del confronto del secondo
turno (20:22:20.442594 UTC). Nessuna prenotazione per il quarto turno; ledger
identico alla preparazione precedente. Nessuna autorizzazione per nuovo budget.
Il limite monetario operativo precedente non rappresenta credito residuo.

Il report visibile PARTIAL resta del secondo turno; il confronto ha ricevuto
HTTP 200 completo ma e stato rifiutato a
`evidence_resolution/date_not_in_selected_evidence`. La specifica data non
e ricostruibile: manca la cattura integrale di quella risposta. Il vecchio
"Tentativi esauriti" appartiene al terzo turno, non al quarto.

## Verificato e ancora da verificare

Gia verificato offline, senza ripetizioni in questa chiusura: regressioni
mirate contesto/fonti/limiti/provenienza e isolamento tenant; replay dei rifiuti
date; budget prima del conteggio tentativi; PostgreSQL su DB di test separato
per risposta salvata, riapertura e idempotenza; browser per ciclo conversazionale,
reload, assenza duplicati, blocco budget e scroll. Build/typecheck, BFF,
mutations e Ruff gia eseguiti, dettagli nel checkpoint candidato.

Scroll: correzione inclusa; verificate in precedenza rotella/gesti wheel,
tastiera, viewport ridotta, report espansi, inizio cronologia e composer,
conservazione bozza e lettura senza autoscroll. La simulazione wheel non
certifica ogni periferica trackpad fisica. Nessun nuovo browser o invio oggi.

Manca live: il quarto turno in Conversazione deve ricevere le fonti salvate,
produrre una risposta, salvarla e riaprirla via GET senza nuova inferenza.
Non esiste ancora un tentativo del quarto turno, quindi neppure un audit
live che attesti la proiezione delle fonti per quel turno. Offline sul caso
reale entrano s1 e s2 intere, s3 e omessa esplicitamente entro il limite.

Limiti semantici invariati: ultimo report precedente soltanto, fonti salvate
UNTRUSTED_DATA, niente PDF/allegati non acquisiti o aggiornamento implicito.
Report PARTIAL e lacune esplicite accettati; validatori non indeboliti.
Sede legale/operativa non dimostrano sede investimento. Risposta libera non
equivale a valutazione deterministica di ammissibilita. DeepSeek via StreamLake,
Exa diretto, modello e contratto invariati.

## Percorsi conservati e servizi

Configurazione privata:
`C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/config.json`.
Non stamparne i valori o copiarli nel repository.

Ledger esatto:
`C:/Users/lammi/Desktop/Projects/YepaResearch/afos-openrouter-provider-v0/artifacts/openrouter-smoke/resume-8e2a970/budget.json`.
Epoch `8e2a970ade3ed052fe09caa4090b564715cd46f0`, non sostituirlo con lo SHA
del candidato; conservare anche owner.lock. SHA256 ledger
`cadbb38c7a6ab3d78cd40ca6b66d0f38bef5c33b16c398584152aa5de8d2ad81`.

Artefatti privati sotto `C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/`:

- `pr74-session-close-20260908/`: last-block.json, preservation-before.json,
  preservation-after.json, services.json e copia helper locali.
- `pr74-conversation-candidate-01/`: runtime.json, readiness.json, log API
  stdout/stderr e snapshot precedenti, conservati senza sovrascrittura.
- `manual-ui-b60c67f-01/`: log web stdout/stderr e vecchio log API;
  research-capture e manifest storici (prima ricerca di altra conversazione,
  non cattura integrale del confronto del secondo turno qui esaminato).
- `conversation-28a51fd1-resume-grant-01/`: autorizzazione e registrazione
  storiche; non rieseguire la registrazione.

Gli script diagnostici ignorati in `artifacts/` del worktree restano locali,
inclusi local_console_signal.py, pr74_close_snapshot.py, pr74_close_read.py,
pr74_runtime_snapshot.py e inspect_conversation_ui.cjs. Dati e catture ignorati
non sono inclusi nel commit; conservare questo worktree e le directory private.

Prima dello shutdown: zero turni PENDING/RUNNING e zero attempt RUNNING su
tutto il DB. Arresto tramite Ctrl+C alle console identificate, senza kill
forzato: API PID 380780 ha registrato Application shutdown complete;
web launcher 392596, Next 392572/394020 e worker usciti. Il launcher Python
web registra KeyboardInterrupt e cmd il prompt batch dopo il segnale;
nessun processo della catena e rimasto. Porte 8000 e 3000 senza listener.

PostgreSQL preservato, PID 297128 su `127.0.0.1:55439`, DB
`afos_openrouter_dev`, utente locale `afos_openrouter_dev`. Connessione read-only
riuscita dopo lo shutdown. Snapshot prima/dopo identici per configurazione,
ledger e tutte le righe delle quattro tabelle conversazionali, inclusi
report/audit: 11 conversazioni, 14 messaggi, 10 turni, 16 tentativi.
Nessuna pulizia, migrazione o reset.

## Ripresa nella prossima sessione

Leggere AGENTS.md, questo checkpoint e il runbook aggiornato. Verificare Git,
CI corrente e saldo in sola lettura, preservando autorizzazioni e dati.
Non rieseguire suite gia passate; non avviare grant/inferenze dalla preparazione.

Comandi di avvio gia utilizzati e verificati sullo smoke, dalla root del
worktree (PowerShell; nuova directory log per non sovrascrivere lo storico):

```powershell
$repo = 'C:/Users/lammi/Desktop/Projects/YepaResearch/afos-opportunity-research-v0/artifacts/pr74-provider-diagnostics'
$cfg = 'C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/config.json'
$ledger = 'C:/Users/lammi/Desktop/Projects/YepaResearch/afos-openrouter-provider-v0/artifacts/openrouter-smoke/resume-8e2a970/budget.json'
$ops = 'C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/pr74-resume-' + (Get-Date -Format yyyyMMdd-HHmmss)
New-Item -ItemType Directory -Path $ops -ErrorAction Stop
Start-Process C:/Python313/python.exe -WorkingDirectory $repo -WindowStyle Hidden -ArgumentList @('scripts/openrouter_local_api.py','api','--config',$cfg,'--ledger',$ledger,'--epoch','8e2a970ade3ed052fe09caa4090b564715cd46f0','--enable-live') -RedirectStandardOutput "$ops/api.stdout.log" -RedirectStandardError "$ops/api.stderr.log" -PassThru
Start-Process C:/Python313/python.exe -WorkingDirectory $repo -WindowStyle Hidden -ArgumentList @('scripts/smoke_b_web.py','--config',$cfg,'--start-web') -RedirectStandardOutput "$ops/web.stdout.log" -RedirectStandardError "$ops/web.stderr.log" -PassThru
```

Avvio senza grant o inferenze: il flag enable-live mantiene il provider
configurato, non autorizza invii. Non ripassare capture-dir storico, non
inizializzare il ledger. Il launcher web imposta API localhost:8000 e timeout
BFF 140/370 secondi; esegue npm start (Next dev). Non reinstallare dipendenze.
PostgreSQL e gia attivo: non avviare un secondo cluster.

Aprire
`http://localhost:3000/projects/0f4adc34-d8c6-4c78-b8f4-8831d7a654e0/conversations/28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea`.
Il messaggio seq. 6 esiste: **non reinviarlo**. Il piano futuro, solo dopo
una nuova autorizzazione esplicita, richiede +1 POST OR, zero Exa/ricerche;
nessun grant e richiesto o registrato adesso. Dopo aggiornamento saldo l'utente
potra premere Riprova risposta una sola volta sul quarto turno c6e69a0c,
che ha zero tentativi. Non riaprire il terzo turno esaurito. Prima del gesto
ricontrollare che il quarto sia ancora l'ultimo e che il retry sia disponibile.
Dopo il gesto utente verificare risposta, audit saved_research e prenotazione,
poi riapertura senza provider. Senza questa prova live la PR resta incompleta.
