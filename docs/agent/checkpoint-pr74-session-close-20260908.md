# PR74: chiusura sessione e ripresa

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
