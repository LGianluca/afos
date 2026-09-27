# PR74: consultazione della prova eseguita e revisione

> Nota del 27 settembre 2026: la PR #74 è integrata in main (`f827cfc`, 9 settembre).
> Questo runbook conserva la configurazione e le evidenze della prova locale;
> lo stato di processi, budget e percorsi non è stato verificato nuovamente.
> Per lo sviluppo corrente consultare il [checkpoint di ripresa](../agent/checkpoint-conversation-readability-20260927.md).

Stato autoritativo: [checkpoint consolidato](../agent/checkpoint-pr74-session-close-20260908.md).
La prova live e stata eseguita. PR aperta per revisione, non approvata e non
pronta al merge per il solo successo tecnico. Servizi locali lasciati attivi.
Questo runbook sostituisce i precedenti piani di grant, nuovo invio e retry.

## Consultazione senza generazione

1. Aprire la conversazione `28a51fd1-0237-4bb8-bad4-3f1e6aafc7ea` nel progetto
   `0f4adc34-d8c6-4c78-b8f4-8831d7a654e0` su localhost:3000.
2. La risposta di approfondimento del quarto turno e gia persistita:
   `ad2a0786-b8d1-4739-93a9-8ca6872f3d2f`, sequenza 7.
3. La checklist e l'ultima risposta, sequenza 9:
   `2631eeed-b355-45e7-9945-9206bc7318ac`, turno
   `46797f9f-c188-4e86-a6f0-d0f693a4994b`, SUCCEEDED con un tentativo.
   Cercare con Ctrl+F "Ecco la checklist breve" nella cronologia prima dei report.
   Il Markdown e attualmente mostrato come testo, non come tabella HTML.
4. Aggiorna cronologia e stato, reload e riapertura sono letture: gia verificati
   stesso ID/testo/hash, nove messaggi univoci e nessun consumo aggiuntivo.
   Non reinviare messaggi, premere retry, resettare turni o applicare grant.
5. Saldo 0 OR / 0 Exa / 0 ricerche, tre chiamate OR riconciliate con prenotazioni
   e osservazioni; nessuna prenotazione/elaborazione attiva. Il blocco UI e
   corretto. Il terzo turno storico esaurito resta preservato.

## Materiale per la revisione

- CI SUCCESS sul commit `9437c8807e2c7d56bf422f42cbe76a0203a21ca7`, run
  [34333334322](https://github.com/LGianluca/afos/actions/runs/34333334322).
  La successiva head documentale va distinta; nessuna nuova lettura CI qui.
- Il checkpoint documenta primo output troncato a 1500, sola configurazione
  privata a 2000, retry completo, checklist riuscita, persistenza e reload.
- Contesto verificato per ciascun tentativo: s1/s2 nell'approfondimento;
  s1/s3 nella checklist, s2 senza passaggi. La precedente risposta assistant
  era inclusa nella checklist. Omissioni e hash conservati nell'audit.
- Limiti da valutare: correzione semantica incompleta su ordine cronologico /
  esaurimento, formulazione del 30% consulenza+formazione, Markdown testuale.
  Successo tecnico distinto dalla correttezza/completezza del contenuto.
- Prima del merge restano decisione di revisione umana, CI richiesta sull'HEAD
  consegnato e autorizzazione esplicita. Nessun nuovo test live, grant o invio
  pianificato da questo runbook; nessun arresto servizi o deploy autorizzato.

## Ripresa riproducibile della configurazione locale (non eseguita)

Questa sezione documenta una futura ripresa autorizzata, non autorizza arresti,
grant o generazioni. La sessione attiva continua a usare il candidato 10ec674;
non applicare la nuova head ai processi esistenti durante la revisione.
La prova riuscita usava 2000 token, mentre il default pubblico resta 1500.
Ripristinare quella configurazione **non ripristina il budget**: il ledger
esistente ha saldo 0 OR / 0 Exa / 0 ricerche e deve rimanere tale.

Prerequisiti: Windows, Python 3.13 con le dipendenze API, Next gia configurato,
PostgreSQL esistente sulla porta 55439, schema gia migrato. Nessun initdb,
migrate/bootstrap, nuovo ledger o rimozione di marker/owner.lock per riprendere.
Usare lo stesso account Windows che possiede i file privati. I placeholder sotto
sono percorsi assoluti da sostituire, mai credenziali da inserire nel repository.

Il launcher `scripts/openrouter_local_api.py` legge un JSON esterno con valori
stringa, non un file .env. Nel JSON esistente verificare questi valori; se serve
prepararne una copia, conservarla e farne il backup nella directory privata con
le stesse ACL, mantenendo tutte le altre chiavi. Nessun segreto va stampato.

```text
AFOS_ENV=local
AFOS_RUNTIME_PROFILE=research
AFOS_DATABASE_URL=postgresql+psycopg://afos_openrouter_dev@127.0.0.1:55439/afos_openrouter_dev
AFOS_LLM_PROVIDER=openrouter
AFOS_LLM_MODEL=deepseek/deepseek-v4-flash
AFOS_LLM_MAX_OUTPUT_TOKENS=2000
AFOS_LLM_CONTEXT_MESSAGES=40
AFOS_LLM_CONTEXT_CHARACTERS=24000
AFOS_LLM_TIMEOUT_SECONDS=100
AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS=110
AFOS_LLM_ATTEMPT_DEADLINE_SECONDS=125
AFOS_OPENROUTER_ENDPOINT=streamlake/fp8
AFOS_OPENROUTER_STRUCTURED_OUTPUT=json_schema
AFOS_OPENROUTER_SMOKE_BUDGET=5-posts-1-search
AFOS_RESEARCH_PROVIDER=openrouter
AFOS_RESEARCH_MODEL=deepseek/deepseek-v4-flash
AFOS_RESEARCH_DISCOVERY_PROVIDER=exa
AFOS_RESEARCH_TOOL_CALLS=1
AFOS_RESEARCH_RESULTS=3
AFOS_RESEARCH_SOURCES=3
```

OPENROUTER_API_KEY ed EXA_API_KEY restano nel JSON privato esistente: il launcher
richiede entrambe per la configurazione live con discovery diretta. Nessuna
chiave di esempio e una credenziale utilizzabile. Gli altri limiti di ricerca
restano quelli del JSON preservato e non sono usati dalla modalita Conversazione.
Schema confronto v3 e prompt v0.6 sono versioni del codice, non override di avvio.
Il launcher imposta web search ospitata disabled con discovery diretta; non vi e
fallback automatico. Zero Exa/ricerche e assicurato dal ledger a saldo zero,
non dal valore TOOL_CALLS=1, che e un massimo del percorso ricerca.

Per il processo Next, i timeout server-side gia verificati sono
AFOS_BFF_ATTEMPT_TIMEOUT_SECONDS=140 e
AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS=370. Vanno presenti nell'ambiente
del processo Next al suo avvio ordinario da apps/web (`npm start`), non basta
inserirli nel JSON dell'API. Non riavviare il Next attivo per questa consegna.

Solo quando la ripresa sara autorizzata, identificare la sola API per percorso
del comando e porta, verificare zero turni/attempt attivi tramite la sessione
autenticata e riconciliare saldo/prenotazioni. Se la API e ancora in esecuzione,
arrestarla ordinatamente dal suo terminale/supervisore identificato (Ctrl+C),
lasciando Next e PostgreSQL attivi. Non riusare PID storici ne terminare processi
per il solo nome python. Poi, in un terminale dedicato:

```powershell
$pr74Root = '<WORKTREE_ASSOLUTO_DEL_CANDIDATO_SCELTO>'
$pr74Python = '<PYTHON313_VENV_ASSOLUTO>\Scripts\python.exe'
$pr74Config = '<DIRECTORY_PRIVATA_ASSOLUTA>\config.json'
$pr74Ledger = '<DIRECTORY_LEDGER_ESISTENTE_ASSOLUTA>\budget.json'
$pr74Epoch = '8e2a970ade3ed052fe09caa4090b564715cd46f0'
Set-Location -LiteralPath $pr74Root
foreach ($pr74File in @($pr74Python, $pr74Config, $pr74Ledger,
    (Join-Path (Split-Path $pr74Ledger) 'owner.lock'))) {
    if (-not (Test-Path -LiteralPath $pr74File -PathType Leaf)) { throw 'File richiesto assente' }
}
if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
    throw 'API ancora attiva: non avviare un secondo processo'
}
$pr74Before = (Get-FileHash -LiteralPath $pr74Ledger -Algorithm SHA256).Hash
& $pr74Python scripts/openrouter_local_api.py api --config $pr74Config --enable-live --ledger $pr74Ledger --epoch $pr74Epoch
```

Il processo resta in primo piano, senza reload/workers. `--ledger` e `--epoch`
sono obbligatori per questa ripresa: il launcher prende owner.lock per tutta
la vita del processo, valida l'epoch e riusa prenotazioni, osservazioni e grant.
La variabile SMOKE_BUDGET non reinizializza il saldo quando si passa quel ledger.
`--enable-live` carica i connettori ma non invoca generate; ometterlo rimuove le
chiavi dai connettori, quindi non riproduce la configurazione della prova riuscita.
Non usare `openrouter-local.ps1 -Action RestartApi -EnableLive`, che non passa
il ledger esistente, ne chiamare metodi grant_services o altre operazioni di grant.

Da un secondo terminale verificare soltanto readiness e hash (usare gli stessi
percorsi e il valore pr74Before annotato prima dell'avvio):

```powershell
(Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/ready).StatusCode
(Get-FileHash -LiteralPath '<DIRECTORY_LEDGER_ESISTENTE_ASSOLUTA>\budget.json' -Algorithm SHA256).Hash
```

Attesi 200 e hash invariato. Dalla UI autenticata usare solo Aggiorna cronologia
e stato: saldo zero implica blocco di invio/retry, messaggi e report consultabili.
Il codice legge MAX_OUTPUT_TOKENS dal JSON all'avvio; readiness non espone la
configurazione. La prova storica attesta il valore wire 2000 nell'audit: un nuovo
avvio senza inferenza non produce un nuovo audit provider. Nessun retry o invio
e necessario per verificare la ripresa, ne e autorizzato da questa procedura.
