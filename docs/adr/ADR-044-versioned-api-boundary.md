# ADR-044: Versioned API Boundary

- Stato: Accepted
- Data: 2026-08-20
- Ambito: PR52 logica

> Current-path note (ADR-051): package names below preserve the historical PR52
> decision. Current routers, schemas and errors live in their versioned
> `routers`, `schema` and `errors` subpackages; shared HTTP code is in
> `app.api.lib`, services are in `app.services`, and composition is in `app.main`.

## Contesto

La baseline PR51 espone `GET /health`, il legacy
`POST /v1/pre-eligibility/dossiers` e il governed
`POST /v2/pre-eligibility/dossiers`. I due endpoint versionati condividono oggi
alcune regole di trasporto e lo stesso envelope di errore, ma request DTO, router,
dependency e policy di compatibilità devono poter evolvere senza dipendenze fra
versioni. I modelli deterministici e i port di persistenza non devono conoscere
FastAPI o i contratti HTTP.

## Decisione

La direzione delle dipendenze è:

```text
HTTP v1 ─┐
         ├─> app.application -> domain/workflows/persistence ports
HTTP v2 ─┘

app.db/adapters -> port o application boundary neutrale
```

`app.api.composition` assembla FastAPI, router v1 e v2, dependency concrete,
metadata OpenAPI e l'endpoint system preesistente. Le versioni non importano il
composition root. `app.main` conserva soltanto la configurazione dei registry e
l'entry point ASGI approvato; non crea engine o connessioni database.

Ogni versione possiede:

- router e operation metadata;
- request schema e alias esplicito del response model applicativo;
- dependency module;
- mapper degli errori neutrali;
- prefisso, stato di deprecazione e compatibility policy.

V1 e v2 non si importano reciprocamente. Entrambe hanno policy
`frozen-wire-contract`: ogni modifica intenzionale richiede una decisione esplicita
e l'aggiornamento reviewato del relativo snapshot. V1 resta deprecated; v2 resta
non deprecated.

Il response model coincide ancora con l'output applicativo deterministico. Il
modulo schema di ciascuna versione ne dichiara esplicitamente l'uso come wire
response senza copiare o trasformare l'artifact. Questo preserva serializzazione,
hash e lineage. I request envelope, invece, sono DTO HTTP e vivono soltanto nella
versione proprietaria.

`app.api.shared` contiene esclusivamente primitive realmente neutrali e governate:
parsing JSON limitato, policy UTF-8/content type, security header, envelope errore
`afos.api-error/v0` e rendering della response. La condivisione dell'envelope è
esplicita perché il suo wire contract è identico nelle due versioni; nessuna
versione ne è proprietaria implicita.

`app.application.pre_eligibility` è il boundary consumato realmente dai due router.
Riceve DTO già validati, dipende da modelli/workflow e provider neutrali, non
conosce FastAPI, URL, status code o envelope HTTP. Propaga errori applicativi e
persistence tipizzati; non cattura `BaseException`, non esegue retry e non applica
fallback fail-open.

I mapper v1 e v2 convertono separatamente validation, capability unavailable,
configuration/initialization/unavailability persistence, errore persistence non
classificato ed errore inatteso. Status e code sono espliciti; i messaggi pubblici
provengono dall'envelope statico condiviso. Dettagli SQLAlchemy, psycopg, URL,
credenziali e cause infrastrutturali non entrano nel body. Il mapping PR51 resta
limitato alle failure già classificate: PR52 non dichiara classificate query o
repository failure rinviate. I mapping tipizzati 404/409 sono rinviati alla prima
versione o feature dotata di codici pubblici semanticamente corretti; non vengono
anticipati come `INVALID_REQUEST`.

## Governance OpenAPI

I contratti pre-PR52 sono stati generati dalla baseline `f1602a88` prima del
refactor. Il golden `full_openapi_contract.json` è l'autorità dell'intero OpenAPI,
inclusi health e tutti i component schema; i golden v1 e v2 sono le autorità dei
rispettivi sotto-contratti version-specific. I test confrontano il contenuto
integrale, verificano path e operation ID univoci, stabilità fra istanze, ownership
dei request schema e assenza di endpoint futuri. I test non aggiornano snapshot.

La rigenerazione intenzionale dalla root del repository, in PowerShell/Windows, è:

```powershell
Set-Location apps/api
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = "."
    & "..\..\.venv\Scripts\python.exe" -m scripts.generate_openapi_contract_snapshots
}
finally {
    $env:PYTHONPATH = $previousPythonPath
}
```

In ambiente POSIX:

```bash
cd apps/api
PYTHONPATH=. ../../.venv/bin/python -m scripts.generate_openapi_contract_snapshots
```

Il comando esplicito produce tutti e tre i file in UTF-8 senza BOM, con newline LF
deterministico e finale singola. Ogni aggiornamento richiede review del diff.

Un aggiornamento del golden non rende compatibile un cambio: serve prima una
decisione sul contratto. Per introdurre una nuova versione devono esistere un
consumer e un'incompatibilità dimostrabile non gestibile in modo additivo; la nuova
versione deve possedere router, schema, mapper, dependency, policy e snapshot senza
importare versioni precedenti.

La deprecazione richiede policy documentata, consumer migration path e un periodo
di osservazione approvato. PR52 non rimuove v1 né definisce una data di sunset.

## Public Artifact Contract e PR51

Restano invariati modelli, canonicalizzazione, serializzazione, SHA-256, content
ID, evaluation ID, golden, reason code, ordering, cardinalità, CLI, stdout e
lineage:

```text
Evidence Snapshot -> projection(as_of) -> FactSet/exclusions -> RuleResult
-> aggregate -> eligibility -> completeness -> evaluation ID -> snapshot SHA
```

Il port `app.persistence`, `close_resets_only=False`, `acquire_session`, tassonomia
errori, assenza di retry, confinamento ORM e catena Alembic di PR51 restano
invariati. Il nuovo mapping HTTP dipende dagli errori del port; il port non dipende
dall'API.

## Alternative considerate

- Fare importare a v2 schema e mapper v1: respinto perché crea ownership implicita
  e blocca l'evoluzione indipendente.
- Duplicare l'envelope errore identico: respinto perché sarebbe duplicazione
  decorativa; il contratto comune è invece esplicitamente neutrale.
- Anticipare 404/409 come `INVALID_REQUEST`: respinto perché comunicherebbe un
  significato pubblico falso senza consumer o codici corretti nel contratto.
- Lasciare i request DTO nei modelli/workflow: respinto perché contaminerebbe il
  boundary applicativo con semantica HTTP.
- Importare la branch backend-refactor: respinto perché parte da una baseline
  diversa, rimuove artifact PR50/PR51 e introduce dipendenze v2 verso v1.

## Rinviato

- PR53: Docker, PostgreSQL locale, migration container, lifecycle engine,
  health/readiness runtime.
- PR54: runtime e persistenza auth.
- PR55: organization, workspace, tenant authorization e RBAC.
- PR56: Project e successive API applicative.
- BFF/Next.js, upload, evidence/evaluation persistence, billing, crediti, cost
  ledger e agent orchestration restano fuori perimetro.
