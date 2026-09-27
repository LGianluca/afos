# AFOS — Agentic Finance OS

AFOS è il sistema operativo agentico per la finanza agevolata sviluppato da
Yepa Research S.r.l.

Il primo MVP è intenzionalmente circoscritto:

- un Rule Pack commerciale: Voucher Digitalizzazione PMI Piemonte 2026;
- un input documentale: preventivo/offerta tecnica PDF;
- un output vendibile: Dossier AFOS di Pre-Ammissibilità;
- un orchestratore deterministico;
- revisione umana obbligatoria prima del rilascio esterno.

## Roadmap operativa

La ricerca documentata delle opportunità è integrata, anche senza Rule Pack.
Vedi [roadmap aggiornata](docs/roadmap.md), [contratto implementato](docs/architecture/adr-opportunity-research-v0.md)
e [configurazione/smoke ricerca](docs/runbooks/opportunity-research-development-smoke.md).
Il candidato descritto sotto collega Rule Engine, prove documentali e dossier
interno con revisione umana, rilascio esplicito e copia HTML esportabile.

## Stato

Baseline remota al 27 settembre 2026: `main` a `f827cfc`, merge della PR #74
del 9 settembre. Le PR #71–#74 hanno integrato conversazioni persistenti,
generazione LLM, ricerca delle opportunità e approfondimento delle fonti salvate.
La CI della baseline è riuscita; questo stato non attesta la versione attiva sul VPS.

La PR #75 aperta migliora leggibilità della chat e navigazione delle citazioni.
Il branch `fix/conversation-flow-consolidation-v1` prosegue i candidati
`feat/research-focus-v1` e `feat/evidence-grounded-answers-v1`, basati sulla #75:
scelta del report/bando, risposte strutturate e scheda dati con conferma umana,
provenienza e storico. Aggiunge mappatura esplicita al Rule Pack governato attivo,
valutazione deterministica e snapshot interni persistenti. Collega i PDF del
dossier del progetto con pagina, estratto e valore verificati dall'utente,
conservando hash, revisione e autore della verifica. Espone il dossier interno
con requisiti, prove e limiti, e registra revisioni umane con note e storico.
La revisione interna non modifica l'esito né rilascia il dossier all'esterno.
Un comando separato registra il rilascio umano e conserva una copia HTML autonoma,
stampabile anche in PDF dal browser. Una nuova revisione blocca nuovi download
dei rilasci precedenti; i file già scaricati non sono revocabili. Nessun invio esterno.
Il consolidamento coordina la preparazione della valutazione con le modifiche note
ai dati e uniforma i controlli sul risultato salvato e sulle letture consistenti.
Stato e verifiche mancanti nel
[checkpoint corrente](docs/agent/checkpoint-conversation-flow-consolidation-20260927.md).
La [sequenza di integrazione](docs/runbooks/conversation-flow-integration.md)
riporta dipendenze, migrazioni preparate e verifiche ancora sospese.
Per indicazione dell'utente lo sviluppo prosegue senza test/CI e senza nuove PR.

La baseline comprende:

- frontend React/TypeScript;
- API FastAPI/Python;
- progetti e conversazioni persistenti, generazione LLM e report di ricerca;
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
apps/api/alembic         migrazioni PostgreSQL
```

## Avvio rapido

Per lo sviluppo conversazionale consultare il [runbook ricerca](docs/runbooks/opportunity-research-development-smoke.md)
e la [configurazione locale OpenRouter](docs/runbooks/pr74-saved-research-followup.md).
I checkpoint descrivono prove storiche: credenziali, budget, processi e versione
effettivamente avviata vanno verificati nell'ambiente interessato.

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

Nel profilo `governed` almeno uno dei due deve essere presente. Il profilo
`AFOS_RUNTIME_PROFILE=research` consente l'avvio della ricerca senza registry;
le capability deterministiche non configurate restano indisponibili.
Un bootstrap v2-only configura soltanto il
secondo; v1 resta esposta ma risponde 503 `SERVICE_UNAVAILABLE`. Analogamente, una
capability v2 non configurata risponde 503. I file vengono letti e rivalidati una
sola volta durante il bootstrap.

### Frontend e BFF

Il server Next.js richiede `AFOS_API_BASE_URL`, variabile esclusivamente server-side.
Sono accettati soltanto URL HTTP(S) senza credenziali, query string o fragment; una
configurazione assente o invalida mantiene chiusa la shell autenticata. Il browser
chiama il BFF same-origin e non riceve il valore della configurazione upstream.

Sono implementate le funzioni autenticate di tenant, progetti, upload documenti e la
valutazione governed PR65A/PR65B. Il BFF espone soltanto il form tenant-scoped
autoritativo e il comando di valutazione; accetta UUID canonici lowercase, rifiuta
query inattese, JSON ambiguo o oltre limite e non inoltra `Set-Cookie` per questi
endpoint. Il browser invia solo facts tipizzati e coordinate evidence
`document_id` + `page` di Document già appartenenti al Dossier. Registry, release,
tenant, actor, sessione, locator e hash intermedi restano server-side.

Ogni binding restituisce inoltre `evidence_mode`: `REQUIRED` richiede evidence,
`OPTIONAL` la accetta soltanto se qualificata, `FORBIDDEN` non la ammette e non
espone coppie di qualificazione. La modalità e le coppie
`source_type`/`extraction_method` sono derivate dal Rule Pack server-side e
binding incoerenti rendono la capability non disponibile.

La UI non usa mock, fallback o persistenza client dell'outcome. Mostra solo
snapshot ID/hash, misura, Rule Pack, esito, reason code e missing fact paths;
l'input è costruito esclusivamente dal `value_type` governato e fallisce chiuso su
binding non supportati.

Il frontend usa i contratti backend tenant-scoped per conversazioni, messaggi,
turni e report persistiti. Riaprire una conversazione o un report non genera nuove
risposte. L'approfondimento usa l'ultimo report precedente entro il limite di
contesto; scelta esplicita del bando e integrazione conversazionale con il Rule
Engine restano blocchi successivi. Il frontend non espone modalità demo e non
usa gli endpoint legacy di pre-eligibility.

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
