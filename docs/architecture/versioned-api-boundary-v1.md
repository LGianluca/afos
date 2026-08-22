# Versioned API Boundary v1

## Flusso operativo

```text
request
  -> versioned router
  -> versioned request DTO
  -> version-neutral application service
  -> domain workflow / persistence port
  -> application result or typed error
  -> versioned response or error mapper
  -> HTTP response
```

Il router conserva esclusivamente concern HTTP: disponibilità della dependency,
content type, limite di 1.048.576 byte, UTF-8 senza BOM, JSON senza chiavi duplicate
o numeri non finiti, validazione DTO, header, status code, serializzazione e
metadata OpenAPI. La verifica della dependency precede la lettura del body, come
nel contratto baseline.

## Ownership

| Area | V1 | V2 | Shared neutrale |
| --- | --- | --- | --- |
| Router | `app.api.v1.routers.pre_eligibility` | `app.api.v2.routers.pre_eligibility` | — |
| Request DTO | `app.api.v1.schemas.pre_eligibility` | `app.api.v2.schemas.pre_eligibility` | — |
| Response binding | `app.api.v1.schemas.pre_eligibility` | `app.api.v2.schemas.pre_eligibility` | output applicativi invariati |
| Dependency | `app.api.v1.dependencies` | `app.api.v2.dependencies` | provider protocol applicativi |
| Error mapper | `app.api.v1.errors.pre_eligibility` | `app.api.v2.errors.pre_eligibility` | envelope/rendering statico |
| Policy | `app.api.v1.policy` | `app.api.v2.policy` | — |
| Composition | — | — | `app.main` conosce entrambe |

Sono vietati import v1→v2, v2→v1, application/domain→FastAPI,
persistence/infrastructure→schema HTTP e port→adapter. I test AST applicano questi
vincoli ai package precisi, senza blacklist testuali sull'intero repository.
L'analizzatore risolve import assoluti e relativi, alias evidenti di `importlib` e
destinazioni letterali di `import_module`/`__import__`, senza eseguire il sorgente.
Non pretende di risolvere destinazioni costruite dinamicamente in modo arbitrario.

## Mapping errori

| Errore neutrale | Status | Envelope code |
| --- | ---: | --- |
| JSON invalido | 400 | `INVALID_JSON` |
| request/application validation | 400 | `INVALID_REQUEST` |
| body oltre limite | 413 | `REQUEST_TOO_LARGE` |
| media type non supportato | 415 | `UNSUPPORTED_MEDIA_TYPE` |
| capability/config/init/unavailable | 503 | `SERVICE_UNAVAILABLE` |
| persistence generico, application execution, inatteso | 500 | `INTERNAL_ERROR` |

I mapping tipizzati not found/conflict sono rinviati alla prima versione o feature
che possieda codici pubblici semanticamente corretti: nessun endpoint corrente li
produce e non vengono rappresentati falsamente come `INVALID_REQUEST`. Le
query/repository failure non sono riclassificate automaticamente. Control exception
propagano perché i boundary catturano `Exception`, mai `BaseException`.

## Contratto pubblicato

I path approvati restano esattamente:

- `GET /health`;
- `POST /v1/pre-eligibility/dossiers`;
- `POST /v2/pre-eligibility/dossiers`.

Operation ID, body, response, error body, status esistenti, header di sicurezza,
content type, parsing ristretto, OpenAPI paths e component schema sono congelati
nei golden `tests/contract_snapshots`. `full_openapi_contract.json` governa
l'intero documento, inclusi health e component non raggiungibili dai path
versionati; i golden v1/v2 governano i rispettivi sotto-contratti. Il generator
esplicito produce tutti e tre gli snapshot ordinati, UTF-8/LF e reviewable;
l'esecuzione dei test è sempre read-only e non rigenera file.

Dalla root del repository, usare PowerShell/Windows:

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

oppure POSIX:

```bash
cd apps/api
PYTHONPATH=. ../../.venv/bin/python -m scripts.generate_openapi_contract_snapshots
```

L'aggiornamento è consentito solo mediante questo comando esplicito e review del
diff risultante.

## Composition e lifecycle

`app.main.create_app` crea istanze isolate con cache OpenAPI distinta e
provider espliciti. `app.main.create_configured_app` legge i soli path registry e
delegata la composizione. Engine, session, migration e readiness non vengono
inizializzati né registrati: appartengono a PR53.

## Consumer frontend osservato

La branch frontend di consultazione prevede un BFF `/api/afos`, base URL
`AFOS_API_BASE_URL`, allowlist per health, i due dossier e future route auth. Il
client mantiene distinti `/v1/pre-eligibility/dossiers` e
`/v2/pre-eligibility/dossiers` e interpreta l'envelope errore statico. PR52 preserva
questi due consumer reali ma non importa BFF, auth, frontend, Docker o route future.
