# Database runtime and backend container stack v1

## Baseline e inventario

Prima di PR53, `app.main` esponeva a import time un'app senza accesso al DB;
`app.api.composition` componeva router v1/v2 e `/health`. `app.db.config`
leggeva esplicitamente `AFOS_DATABASE_URL`; `app.db.session` creava engine lazy,
session factory e adattava le sessioni al Unit of Work PR51. Mancavano un owner
dell'engine, startup/shutdown, dispose applicativo e readiness. Alembic leggeva
la stessa configurazione soltanto nel processo CLI e disponeva il proprio
engine. La chain terminava a `20260810_0002`. L'unica infrastruttura era
`compose.postgres.yaml`, con volume nominato e healthcheck ma credenziali di
default; non esisteva Dockerfile API.

La registry composition resta sincrona ed esplicita: se non sono configurati
artifact server-controlled, gli endpoint dossier v1/v2 restano 503. Lo stack
non genera né fabbrica registry artifact.

## Ownership e lifecycle

```text
FastAPI instance
  lifespan
    DatabaseRuntime
      SQLAlchemy Engine (lazy connections)
      sessionmaker bound to that engine
      readiness probe: one connection + SELECT 1
```

La factory è sostituibile nei test. Il runtime è salvato nello `state` della
sola app durante il lifespan; non esiste stato mutabile globale. Due app
producono due runtime. L'inizializzazione è idempotente all'interno dello stesso
lifespan, non apre connessioni e non viene ripetuta durante request.

Configurazione mancante/invalida o failure ordinaria di inizializzazione
producono un runtime non disponibile. `/health` continua a rispondere; `/ready`
risponde 503. Un engine candidato creato prima di una failure della session
factory viene disposto. Al termine, l'engine posseduto è disposto una sola
volta; senza engine non viene invocato alcun dispose. Non esistono retry.

Le eccezioni di controllo attraversano il boundary senza conversione. Se anche
il cleanup fallisce, resta primaria l'eccezione originale e viene aggiunta una
nota statica che non incorpora errori driver, URL o credenziali.

## Liveness e readiness

`GET /health` conserva path, operation ID, status, schema e body
`{"status":"ok","service":"afos-api","version":"0.1.0"}`. Non legge il
runtime e non interroga il database.

`GET /ready` è infrastrutturale e `include_in_schema=False`. Ogni request
effettua al massimo una probe, senza migration, query di business o retry. La
connessione è sempre chiusa dal context manager e la query usa autocommit, senza
creare una sessione applicativa o una transazione DBAPI esplicita.

| Stato | HTTP | Body |
| --- | ---: | --- |
| engine e probe disponibili | 200 | `{"status":"ready"}` |
| configurazione/engine/probe non disponibile | 503 | `{"status":"not_ready"}` |

Entrambe le risposte aggiungono `Cache-Control: no-store` e
`X-Content-Type-Options: nosniff`. Non espongono cause, traceback, driver o URL.

## Analisi delle branch sorgenti

La rianalisi integrale dei diff rilevanti conferma i finding di ingresso:

1. il Dockerfile sorgente installa `.[dev]`;
2. non è multi-stage;
3. Compose contiene soltanto postgres, migrate e api;
4. non esiste un container frontend;
5. l'healthcheck API interroga `/health`, non la readiness DB;
6. `app.core.runtime` importa FastAPI;
7. converte errori DB in `HTTPException`;
8. configura il database durante una request;
9. replica commit, rollback e close fuori dal boundary PR51;
10. non implementa shutdown e dispose corretti;
11. il README infrastrutturale contiene un percorso host specifico;
12. auth e migration 0003-0005 sono fuori perimetro;
13. i due commit più recenti sono esclusivamente frontend;
14. `Navbar` dipende direttamente da `mockData`;
15. il logo non è theme-aware;
16. reduced-motion può alterare la chiusura mobile;
17. alcune utility CSS hanno associazioni incoerenti;
18. sull'ultimo SHA non risultano CI/status check pertinenti.

| Elemento | Recuperare | Adattare | Escludere | Rinviare | Motivazione |
| --- | --- | --- | --- | --- | --- |
| Forma `postgres -> migrate -> api` | sì | sì | no | no | Ordering corretto, reso fail-closed e readiness-aware |
| Immagine API comune | sì | sì | no | no | Multi-stage, Python 3.13, runtime-only e non-root |
| Volume e `pg_isready` | sì | sì | no | no | Mantiene dati e rimuove default delle credenziali |
| `app.core.runtime` sorgente | no | no | sì | no | Accoppia FastAPI, HTTP e lifecycle DB |
| Commit/rollback/close sorgente | no | no | sì | no | Duplica il boundary PR51 |
| Healthcheck `/health` sorgente | no | sì | no | no | Sostituito con `/ready` |
| Auth e migration 0003-0005 | no | no | sì | sì | Fuori PR53; chain invariata |
| BFF e package Next.js | no | no | sì | sì | Futuro servizio web |
| Nuovi commit sidebar/brand/theme | no | no | sì | sì | Esclusivamente frontend |

Finding frontend confermati e non corretti: i commit
`aeb558564df34acf407e3b879f83bb17f3209e6b` e
`d2ad6594664bdb668cef43b8d508c60eca87819e` modificano soltanto frontend;
`Navbar` dipende direttamente da `mockData`; il logo non è theme-aware; la
regola reduced-motion può annullare la trasformazione che chiude la sidebar
mobile; alcune utility CSS hanno associazioni incoerenti. Sull'ultimo SHA non
risultano CI/status check pertinenti. Non esistono Dockerfile frontend o
servizio Compose `web` nella sorgente; il relativo README contieneva inoltre un
percorso host specifico, non recuperato.

## Packaging e sicurezza

`infra/Dockerfile` costruisce wheel in uno stage separato e installa soltanto
le dipendenze `[project].dependencies` nello stage finale. Non installa
`.[dev]`, pytest, Ruff o tool frontend. L'immagine base è fissata a
`python:3.13.7-slim-bookworm`; l'utente è UID/GID 10001 e non ha home scrivibile.
Alembic config e revisioni sono copiate esplicitamente per il job migration.

`pyproject.toml` richiede Python 3.13 e fissa le dipendenze runtime dirette.
`uvicorn==0.46.0` è dipendenza server reale, senza extra `standard`. Non esisteva
un lockfile preesistente; `requirements-runtime.lock` è stato quindi introdotto
per vincolare le versioni dirette e la closure transitiva Linux attesa del build.
Non contiene hash e non garantisce da solo riproducibilità byte-for-byte o
integrità supply-chain; la validazione dinamica dell'immagine resta necessaria.
Il backend di build è fissato a `setuptools==80.9.0`. Le dipendenze dev restano
fuori dal lock e dal layer runtime.
`.dockerignore` esclude VCS, environment reali, secret comuni, cache, coverage,
build output, frontend output e artifact runtime locali.

Compose applica all'API e alle migration filesystem read-only, `/tmp` limitato,
init, `no-new-privileges` e drop di tutte le capability. Le porte PostgreSQL e
API sono pubblicate soltanto su loopback. Non vengono montati sorgenti.

## Stack e configurazione

`infra/compose.yaml` è l'unico stack canonico:

1. `postgres` usa `postgres:16.14-alpine3.22`, volume nominato e `pg_isready`;
2. `migrations` usa la stessa immagine API, attende PostgreSQL healthy, esegue
   soltanto `python -m alembic upgrade head`, non fa restart e propaga l'exit;
3. `api` attende PostgreSQL healthy e migration completata con successo, poi
   usa `/ready` come healthcheck.

Database, user, password e `AFOS_DATABASE_URL` sono variabili obbligatorie
Compose con espansione `:?`; non hanno default. La URL non viene costruita
interpolando la password grezza: deve essere fornita esplicitamente con gli
eventuali caratteri riservati percent-encoded, mentre `POSTGRES_PASSWORD`
mantiene il valore letterale. `infra/.env.example` dimostra la corrispondenza
con una password contenente `@` e va copiato in un file ignorato. Il volume non
viene mai cancellato automaticamente.

### PowerShell

```powershell
Copy-Item infra/.env.example infra/.env
# Modificare password e URL coerentemente; percent-encoding solo nella URL.
docker compose --env-file infra/.env -f infra/compose.yaml up -d --wait postgres
docker compose --env-file infra/.env -f infra/compose.yaml up -d --build
docker compose --env-file infra/.env -f infra/compose.yaml down
```

Il reset dati è separato e distruttivo; usarlo soltanto intenzionalmente:

```powershell
docker compose --env-file infra/.env -f infra/compose.yaml down --volumes
```

### POSIX

```sh
cp infra/.env.example infra/.env
# Modificare password e URL coerentemente; percent-encoding solo nella URL.
docker compose --env-file infra/.env -f infra/compose.yaml up -d --wait postgres
docker compose --env-file infra/.env -f infra/compose.yaml up -d --build
docker compose --env-file infra/.env -f infra/compose.yaml down
```

Il reset dati resta un'azione separata:

```sh
docker compose --env-file infra/.env -f infra/compose.yaml down --volumes
```

## Contratti invariati e confini

La readiness non entra nell'OpenAPI pubblico. Restano invariati i tre path, i
61 component schema, i 57.901 byte canonici e SHA-256
`fbacbcf01294ff4eef9cb4ec986bdd83f440a5cb3bcbccdf069e511fb8f71427`;
gli snapshot full/v1/v2 non vengono rigenerati. Il Public Artifact Contract,
gli schema ORM e la chain Alembic non cambiano.

PR53 non aggiunge auth runtime, repository concreti, tabelle, migration,
persistenza Project/evidence/evaluation, BFF, UI o container frontend. PR54-PR56
restano fuori scope. Il servizio Next.js `web` arriverà in una futura tranche
dopo remediation e review della branch frontend.
