# ADR-046: Authentication runtime v1

- Stato: Proposed
- Data: 2026-08-21
- Ambito: PR54
- Baseline: `c0ef7e32a1ce1c519b6d24d7c22c3a1814b19093`

> Current-path note (ADR-051): the authentication service is now
> `app.services.authentication`; its HTTP router, schema and errors are under
> `app.api.v1.routers`, `app.api.v1.schemas` and `app.api.v1.errors`. Historical
> paths below remain part of the original decision record.

## Contesto

ADR-030 ha approvato esclusivamente identità utente e credenziale password.
ADR-043, ADR-044 e ADR-045 hanno poi stabilito Unit of Work, ownership HTTP
versionata e runtime database per istanza FastAPI. PR54 introduce il primo
consumer concreto di questi boundary: registrazione, login, logout e risoluzione
della sessione corrente.

Sono state analizzate senza integrazione le branch
`origin/feat/backend-refactor` (`9d8f79c502ca73618f8a4b3dee27978c3d56f745`)
e `origin/feat/frontend-application-shell-v0`
(`2aada45e0d78d28fb4d1be06cc0c7d5e020c60b1`). Dalla prima restano validi i
principi di ownership versionata e Alembic append-only, già presenti nella
baseline. Dalla seconda sono recuperati soltanto la forma dei quattro endpoint,
il cookie server-side, la durata di 30 giorni e la policy lockout 5/15.

Il router sperimentale è escluso: importa SQLAlchemy e ORM, usa `Depends` e
`get_db`, legge environment durante la request, esegue commit diretti, usa
`HTTPException`, duplica PR51, applica una normalizzazione email non canonica,
usa i path obsoleti `app.models.*` e non governa adeguatamente race e lockout.
Reset password ed email verification sono esclusi; l'ADR sorgente contiene
inoltre marker di conflitto e non è una fonte documentale importabile.

## Decisione

La direzione delle dipendenze è:

```text
HTTP v1 -> app.application.authentication -> app.persistence
                                              ^
                                              |
                                      app.db.auth (SQLAlchemy)
```

`AuthenticationService` non importa FastAPI, Starlette, SQLAlchemy, psycopg,
`app.db` o `app.api`. Espone record immutable privi di ORM e coordina ogni
operazione tramite `unit_of_work_scope`. Il transaction port estende il lifecycle
PR51 e aggiunge soltanto le operazioni auth necessarie.

L'adapter `app.db.auth` acquisisce una nuova sessione dalla factory PR53. Query,
flush, commit, rollback e close mappano le failure SQLAlchemy in errori statici
senza causa. L'acquisizione resta `PersistenceUnavailableError`; la nuova
`PersistenceOperationError` rappresenta failure successive all'acquisizione.
Non esiste retry. La collisione nominata sull'email è l'unico conflitto previsto;
una collisione digest sessione resta errore interno.

Il login seleziona utente e credenziale con un unico `FOR UPDATE OF users,
password_credentials`. La disabilitazione dell'utente e i login concorrenti sono
quindi serializzati sulla stessa riga utente; dopo l'attesa il login osserva lo
stato committato e non crea sessioni da uno stato `ACTIVE` stale. Dopo cinque password errate
persiste `failed_login_count=5` e `locked_until=now+15 minuti`. L'errore auth è
sollevato soltanto dopo l'uscita nominale dallo scope e quindi dopo il commit.
Alla scadenza, un nuovo errore riparte da uno; un successo azzera stato e lockout
e aggiorna l'hash, se necessario, nella stessa transazione. Account inesistente,
disabilitato, bloccato o password errata producono lo stesso errore pubblico. I
percorsi non verificabili eseguono un Argon2id dummy bounded usando un hash statico
valido, non segreto e non generato all'import.

Ogni login genera almeno 256 bit con `secrets`, persiste soltanto SHA-256
lowercase hex e crea una nuova sessione con scadenza assoluta di 30 giorni.
`/me` non estende la scadenza. Sessioni assenti, sconosciute, scadute, revocate o
legate a utenti non `ACTIVE` sono invalide. Logout è POST idempotente, revoca solo
una sessione valida e cancella sempre il cookie.

Il cookie è `afos_session`, `HttpOnly`, `SameSite=Lax`, `Path=/`, privo di Domain,
con `Max-Age=2592000`. `AFOS_SESSION_COOKIE_SECURE` accetta soltanto `true` o
`false`; assente significa `true`. È letta una volta nel lifespan. Un valore
invalido rende auth e readiness indisponibili, lasciando `/health` invariata. La
policy cookie valida appartiene alla composition root e resta disponibile anche
quando la session factory o il servizio auth non lo sono; logout usa la stessa
policy per cancellare il cookie nelle risposte nominali e unavailable.

La revisione append-only `20260821_0003` aggiunge `display_name`, lockout state e
`user_sessions`. Il backfill usa deterministicamente i primi 200 caratteri
dell'email normalizzata. Constraint e relazioni sono nominati; il digest è unico,
lowercase hex e lungo 64 caratteri. Non sono introdotte tabelle future. Test
PostgreSQL governati da `AFOS_TEST_DATABASE_URL` provano il lock congiunto, il
quinto fallimento concorrente e upgrade/downgrade del backfill ai limiti
1/200/201/320, incluso il dominio IDNA canonico e la semantica per caratteri di
PostgreSQL.

## Contratto HTTP e privacy

Sono pubblicati esclusivamente:

- `POST /v1/auth/register`;
- `POST /v1/auth/login`;
- `POST /v1/auth/logout`;
- `GET /v1/auth/me`.

I DTO v1 sono strict e `extra=forbid`; il router usa il parser JSON ristretto.
Gli errori auth conservano la forma `schema_version`, `code`, `message` ma hanno
semantica v1 propria. Tutte le risposte usano `no-store` e `nosniff`. Password,
hash, raw token, digest, lockout, ID sessione, SQL, URL database e cause driver non
entrano nel wire o nei messaggi. Il raw token passa al router soltanto dopo commit
e viene scritto esclusivamente nel cookie.

## OpenAPI e compatibilità

Full e v1 aggiungono intenzionalmente il contratto auth con operation ID stabili,
request/response/error schema e dichiarazioni `Set-Cookie`. `/ready` resta privata.
Lo snapshot v2 deve restare byte-identico. I test snapshot sono read-only e lo
script governato resta l'unico writer.

Il Public Artifact Contract PR46-PR50 resta invariato: canonicalizzazione, hash,
ID, golden, reason code, ordering, cardinalità, CLI/stdout, lineage, Rule Pack,
registry e publication non dipendono da auth o ORM.

## Rinviato

Reset password e verifica email attendono un canale di consegna approvato, un
token lifecycle completo e un consumer reale. OAuth, MFA, magic link, BFF Next.js
e frontend restano fuori PR54. Organization, workspace e RBAC appartengono a
PR55; Project appartiene a PR56. Il futuro BFF potrà inoltrare il cookie HttpOnly
senza cambiare il boundary applicativo o la semantica server-side.
