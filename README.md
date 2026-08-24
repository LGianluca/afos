# AFOS — Agentic Finance OS

AFOS è il sistema operativo agentico per la finanza agevolata sviluppato da
Yepa Research S.r.l.

Il primo MVP è intenzionalmente circoscritto:

- un Rule Pack commerciale: Voucher Digitalizzazione PMI Piemonte 2026;
- un input documentale: preventivo/offerta tecnica PDF;
- un output vendibile: Dossier AFOS di Pre-Ammissibilità;
- un orchestratore deterministico;
- revisione umana obbligatoria prima del rilascio esterno.

## Stato

`Gate 0 — Technical spike`

La baseline iniziale comprende:

- frontend React/TypeScript;
- API FastAPI/Python;
- Rule Engine deterministico con logica a cinque stati;
- Rule Pack versionati;
- test automatici e CI;
- documentazione architetturale e decision log.

## Struttura

```text
apps/web                 interfaccia AFOS
apps/api                 API, dominio e Rule Engine (namespace Python `app`)
rule-packs               fonti, interpretazioni, regole e test normativi
evaluation               dataset e fixture di valutazione
docs                     architettura, ADR e specifiche
supabase                 migrazioni, RLS e test database
```

## Avvio rapido

Le istruzioni eseguibili saranno consolidate durante Gate 0. Non usare ancora
questa baseline in produzione o per dossier destinati a clienti.

### API e registry server-controlled

`/v1/pre-eligibility/dossiers` è legacy v0 e deprecated.
`/v2/pre-eligibility/dossiers` usa soltanto la catena governed v1, espone
profilo/assurance e richiede almeno `HUMAN_CONFIRMED`, senza fallback.

Attivare il virtual environment dalla root del repository, quindi entrare
nell'applicazione API:

```powershell
.\.venv\Scripts\Activate.ps1
Set-Location .\apps\api
```

Il deployment configura path assoluti distinti:

- `AFOS_RULE_PACK_RELEASE_REGISTRY_PATH` per il registry legacy v0;
- `AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH` per il registry governed v1.

Almeno uno dei due deve essere presente. Un bootstrap v2-only configura soltanto il
secondo; v1 resta esposta ma risponde 503 `SERVICE_UNAVAILABLE`. Analogamente, una
capability v2 non configurata risponde 503. I file vengono letti e rivalidati una
sola volta durante il bootstrap.

### Frontend e BFF

Il server Next.js richiede `AFOS_API_BASE_URL`, variabile esclusivamente server-side.
Sono accettati soltanto URL HTTP(S) senza credenziali, query string o fragment; una
configurazione assente o invalida mantiene chiusa la shell autenticata. Il browser
chiama il BFF same-origin e non riceve il valore della configurazione upstream.

Sono operative le funzioni autenticate di tenant, progetti e intake metadati. La UI
di valutazione governed resta intenzionalmente indisponibile: `/v2` richiede uno
snapshot autoritativo completo, ma la baseline non espone ancora un endpoint di
preparazione che, a partire dai soli fatti utente, fornisca identità e versione della
misura e del Rule Pack, catalogo dei fatti attesi, provenienze, versioni documentali e
hash server-controlled. Nessuno di questi valori viene richiesto o costruito nel
browser.

Il frontend non espone modalità demo, sorgenti mock o dati operativi locali. Le
conversazioni e le cartelle operative restano non disponibili finché non esisterà un
contratto backend tenant-scoped. Il BFF non espone gli endpoint di pre-eligibility:
la valutazione governed frontend è rinviata a PR65A, che dovrà introdurre un endpoint
tenant-scoped capace di costruire ed eseguire server-side lo snapshot autoritativo.

Da `apps/api`, avviare la composition root configurata con:

```powershell
python -m uvicorn app.main:create_configured_app --factory
```

Ogni registry deve essere un regular file locale, non un symlink, junction o reparse
point. Ownership, permessi e sostituzione atomica tra riavvii sono responsabilità
del deployment. `app.main:app` resta intenzionalmente non configurata: mantiene
`/health`, mentre le capability dossier rispondono 503 `SERVICE_UNAVAILABLE`.

### Governed v2 operational smoke

Con il server già attivo su loopback, da `apps/api`:

```powershell
python -m app.cli.governed_v2_operational_smoke --pack-root ABSOLUTE_PATH --base-url http://127.0.0.1:8000 --case-id EXPLICIT_ID --applicant-id EXPLICIT_ID --project-id EXPLICIT_ID --as-of YYYY-MM-DD --prepared-at YYYY-MM-DDTHH:MM:SSZ --prepared-by EXPLICIT_ID --timeout-seconds INTEGER
```

La procedura completa, inclusi arresto, cleanup e troubleshooting, è nel
[runbook Windows governed v2](docs/runbooks/governed-v2-operational-smoke-windows.md).

## Proprietà

Copyright © 2026 Yepa Research S.r.l. Tutti i diritti riservati.
