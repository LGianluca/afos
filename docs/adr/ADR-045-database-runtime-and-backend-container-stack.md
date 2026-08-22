# ADR-045: database runtime e backend container stack

- Stato: Proposed
- Data: 2026-08-20
- Ambito: PR53

> Current-path note (ADR-051): `app.main` now owns application composition while
> `app.db.runtime` continues to own engine, session-factory, readiness and disposal
> lifecycle details. Historical paths below are retained as decision context.

## Contesto

La baseline `max` dispone del port version-neutral `app.persistence`, dell'adapter
SQLAlchemy in `app.db`, di due revisioni Alembic append-only e di un Compose per
il solo PostgreSQL. Non dispone però di ownership applicativa dell'engine,
shutdown governato o readiness distinta dalla liveness.

Le branch sorgenti sono state lette come materiale di analisi, non integrate.
`origin/feat/backend-refactor` è a
`9d8f79c502ca73618f8a4b3dee27978c3d56f745`; la branch frontend è a
`d2ad6594664bdb668cef43b8d508c60eca87819e`. La seconda propone uno stack
PostgreSQL/migrate/API utile come forma, ma il suo runtime importa FastAPI,
traduce errori in `HTTPException`, inizializza il DB durante una request,
duplica commit/rollback/close e non governa lo shutdown.

## Decisione

Ogni istanza FastAPI crea nel proprio lifespan un solo `DatabaseRuntime`. Il
runtime possiede engine, session factory e probe, ma non importa FastAPI o
Starlette. Legge `AFOS_DATABASE_URL` solo all'avvio del lifespan. Una
configurazione assente o invalida e una failure ordinaria d'inizializzazione
non impediscono liveness e startup: lasciano il runtime non disponibile.

`GET /health` resta indipendente dal database. `GET /ready`, escluso dallo
schema OpenAPI, esegue una sola `SELECT 1` su una connessione circoscritta alla
request in autocommit, senza sessione applicativa. Non sono previsti retry. La
risposta espone soltanto `ready` o
`not_ready`, con header statici anti-cache e `nosniff`.

Lo stack canonico diventa `infra/compose.yaml` e sostituisce
`compose.postgres.yaml`: PostgreSQL healthy abilita il job one-shot
`migrations`; soltanto il suo completamento con successo abilita `api`.
L'API non esegue migration. L'immagine comune è multi-stage, Python 3.13,
non-root e priva di extra dev.
Compose richiede separatamente le credenziali PostgreSQL e
`AFOS_DATABASE_URL`; la URL esplicita evita di interpolare una password grezza
e documenta il percent-encoding dei caratteri riservati.

## Conseguenze

- Il pool SQLAlchemy resta lazy: creare l'engine non apre una connessione.
- Lo shutdown dispone una sola volta l'engine posseduto; startup parziali
  rilasciano l'eventuale candidato.
- Le eccezioni di controllo non sono classificate come indisponibilità e
  conservano identità; un secondo errore di cleanup aggiunge soltanto una nota
  statica.
- Sessioni e transazioni continuano a usare `app.db.session` e il boundary
  `app.persistence.unit_of_work`; PR53 non introduce repository concreti.
- Alembic resta un processo separato e la chain `0001 -> 0002` non cambia.
- Le versioni runtime dirette e la closure transitiva Linux attesa sono
  vincolate tramite `requirements-runtime.lock`; il file non contiene hash e
  non viene presentato come manifest supply-chain byte-riproducibile.
  `uvicorn` resta runtime ma perde l'extra `standard`, non necessario allo
  stack e più ampio del server minimo.

## Alternative escluse

- Engine globale o inizializzato all'import.
- Connessione obbligatoria durante startup.
- Migration nel processo API.
- Runtime in `app.core` dipendente dal trasporto.
- Readiness basata su query di business o repository futuri.
- Retry impliciti e fallback a URL alternativi.
- Container frontend Vite o Next.js in PR53.

## Confini rinviati

PR54-PR56 restano responsabili delle evoluzioni applicative successive,
inclusi repository concreti approvati, auth runtime e ulteriori integrazioni.
Il servizio `web` sarà progettato nella tranche della shell Next.js soltanto
dopo remediation e review della branch frontend.
