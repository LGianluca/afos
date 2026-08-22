# Governed v2 Operational Smoke — Windows/PowerShell

## Scopo

Questo runbook verifica un bootstrap AFOS governed v2-only già configurato. La CLI
non avvia Uvicorn, non legge il registry e non scrive dossier o artifact governance.
Il registry indicato al server è sempre trattato come input esterno in sola lettura.

## Precondizioni

- branch e worktree verificati;
- Python 3.12 o superiore;
- virtual environment già creato e dipendenze API installate;
- Rule Pack locale coerente con i contratti correnti;
- registry governed v1 approvato, disponibile come regular file locale;
- porta loopback libera;
- metadata del caso e timestamp scelti esplicitamente;
- `as-of` compreso nel periodo di efficacia del Rule Pack.

Usare due terminali PowerShell aperti nella root del repository. Sostituire tutti i
placeholder; non copiare valori cliente reali nel repository o nella cronologia dei
comandi.

## Terminale 1 — server

Attivare il virtual environment e spostarsi nell'applicazione API:

```powershell
.\.venv\Scripts\Activate.ps1
Set-Location .\apps\api
```

Configurare esclusivamente il registry governed per il processo corrente:

```powershell
$env:AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH = 'C:\ABSOLUTE\PATH\registry-001\05-registry-snapshot.json'
Remove-Item Env:AFOS_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
```

Avviare la composition root configurata su loopback:

```powershell
python -m uvicorn app.main:create_configured_app --factory --host 127.0.0.1 --port 8000
```

Lasciare il processo in primo piano. Un errore di bootstrap deve essere risolto prima
di eseguire lo smoke.

## Terminale 2 — smoke

Attivare lo stesso virtual environment e spostarsi nell'applicazione API:

```powershell
.\.venv\Scripts\Activate.ps1
Set-Location .\apps\api
```

Eseguire la CLI con nove valori espliciti:

```powershell
python -m app.cli.governed_v2_operational_smoke `
  --pack-root 'C:\ABSOLUTE\PATH\afos\rule-packs\it\piemonte\voucher-digitalizzazione-pmi-2026' `
  --base-url 'http://127.0.0.1:8000' `
  --case-id 'case-operational-smoke-001' `
  --applicant-id 'applicant-operational-smoke-001' `
  --project-id 'project-operational-smoke-001' `
  --as-of '2026-11-01' `
  --prepared-at '2026-11-01T10:00:00Z' `
  --prepared-by 'operator-operational-smoke-001' `
  --timeout-seconds '10'
$smokeExit = $LASTEXITCODE
```

Un successo restituisce exit code `0` e una sola riga simile a:

```text
AFOS_GOVERNED_V2_SMOKE PASS health=OK v1=UNAVAILABLE v2_validation=OK case=READY missing_fact_paths=12 workflow=COMPLETED assurance=HUMAN_CONFIRMED
```

Il numero dei missing fact path è calcolato dal Rule Pack e può essere diverso da
12. Exit code `1` indica una failure locale o di sicurezza; exit code `2` indica che
il server è stato raggiunto ma non rispetta lo smoke contract.

## Arresto e cleanup

Nel terminale 1 premere `Ctrl+C` e attendere l'arresto di Uvicorn. Rimuovere quindi
le variabili dal terminale 1:

```powershell
Remove-Item Env:AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
Remove-Item Env:AFOS_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
```

Nel terminale 2 rimuovere eventuali variabili omonime e tornare alla root:

```powershell
Remove-Item Env:AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
Remove-Item Env:AFOS_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
Set-Location ..\..
git status --short
```

Lo smoke non deve creare file. Qualunque modifica inattesa richiede indagine prima
di procedere.

## Troubleshooting

### Porta occupata

Scegliere un'altra porta esplicita sia nel comando Uvicorn sia in `--base-url`. Non
usare host diversi da `127.0.0.1` o `[::1]`.

### Package `app` non trovato

Verificare che entrambi i terminali siano in `apps/api`, che il virtual environment
corretto sia attivo e che le dipendenze API siano installate.

### Registry non trovato o bootstrap fallito

Verificare nel terminale 1 che il path sia assoluto, punti al registry governed v1
corretto e che il file sia leggibile. La CLI non valida né legge direttamente il
registry.

### Server non raggiungibile

Verificare che Uvicorn sia ancora attivo, che host e porta coincidano con
`--base-url` e che il timeout sia sufficiente. La CLI non esegue retry.

### Exit code 1

La reason label stderr identifica una categoria locale statica: argomenti, Rule
Pack, preparazione, trasporto, timeout, sicurezza della risposta, serializzazione,
output o failure interna. Correggere la precondizione senza cercare dettagli
sensibili nell'output, che è intenzionalmente sanitizzato.

### Exit code 2

Il server ha risposto ma health, indisponibilità v1, validazione v2 o outcome
governed non sono conformi. Conservare soltanto la reason label, arrestare il server
e investigare configurazione e versione del codice senza modificare gli artifact
governance.
