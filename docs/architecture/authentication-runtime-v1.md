# Authentication Runtime v1

## Boundary e ownership

| Area | Ownership | Non può importare/conoscere |
| --- | --- | --- |
| `app.services.authentication` | policy, record immutable, port transazione, servizio | HTTP, FastAPI, SQLAlchemy, ORM, `app.db`, `app.api` |
| `app.persistence` | lifecycle UoW ed errori neutrali | adapter e trasporto |
| `app.db.auth` | query, row lock, mapping ORM e lifecycle Session | router e DTO HTTP |
| `app.db.models` | `User`, `PasswordCredential`, `UserSession` | wire contract |
| `app.api.v1.routers.auth`, `schema.auth`, `errors.auth` | parsing, DTO, cookie, error mapping e OpenAPI | SQLAlchemy, psycopg, ORM, environment |
| `app.main` | assembly per-app, configurazione e lifecycle | logica di autenticazione |

Ogni chiamata applicativa crea una transazione nuova. Lo scope PR51 è l'unico
responsabile della matrice commit/rollback/close; adapter e router non effettuano
commit manuali.

## Flussi

Registrazione normalizza l'email con la policy ADR-030, normalizza il display name
in NFC e produce Argon2id. L'adapter crea user e credenziale nella stessa
transazione. Solo il constraint `uq_users_email_normalized` diventa
`REGISTRATION_CONFLICT`.

Login acquisisce `User` e `PasswordCredential` nello stesso statement con
`SELECT FOR UPDATE OF users, password_credentials`. Lo stesso lock sulla riga
utente serializza un login con una disabilitazione concorrente, impedendo la
creazione di una sessione da uno stato utente stale. Un fallimento aggiornabile
scrive il contatore, lascia concludere lo scope e soltanto dopo restituisce
`AUTHENTICATION_FAILED`. Il quinto errore mantiene il valore cinque e attiva 15
minuti di lockout. Il successo azzera il contatore, rimuove il lockout, applica
l'eventuale rehash e inserisce una sessione nuova nella stessa transazione.

Il token raw è un exact built-in `str`, bounded prima dell'encoding, URL-safe e
generato per chiamata con 32 byte casuali. Il database conserva soltanto il digest
SHA-256 esadecimale. Il valore raw è escluso dai `repr` applicativi e dal JSON.

`/me` risolve digest, scadenza, revoca e stato `ACTIVE` senza sliding expiration.
Logout usa lo stesso controllo, non distingue sessioni assenti o non valide e
cancella il cookie anche quando una revoca richiesta incontra una failure.

## Persistenza e migration

`users.display_name` è `NOT NULL`, massimo 200 caratteri e 800 byte UTF-8, trimmed,
NFC a livello applicativo e privo di caratteri di controllo. Il backfill della
migration è deterministico e non usa environment o casualità.

`password_credentials.failed_login_count` è compreso fra zero e cinque;
`locked_until` è timezone-aware e nullable. `user_sessions` possiede UUID PK, FK
con `ON DELETE CASCADE`, digest unico, `created_at`, `expires_at` e `revoked_at`.
Non esistono indici ridondanti: l'unicità del digest fornisce il lookup necessario.

`PersistenceUnavailableError` identifica soltanto l'acquisizione; la prima
repository concreta introduce `PersistenceOperationError` per query/flush e
lifecycle successivi. Tutti i messaggi adapter sono statici, senza chaining, e
non esiste retry.

## Configurazione e lifecycle

La composition root legge `AFOS_SESSION_COOKIE_SECURE` nel lifespan insieme al
runtime database. Il default è fail-safe `true`; `infra/.env.example` usa `false`
solo per HTTP locale e Compose la passa esclusivamente ad `api`, non a migrations.
La policy cookie è separata dalla disponibilità del servizio auth: se la session
factory manca, il runtime conserva la policy e logout può cancellare il cookie
con gli stessi attributi anche nella risposta `503`.
Ogni istanza FastAPI possiede runtime indipendenti e lo shutdown database PR53
resta invariato. Readiness richiede database pronto e auth composta; health non
dipende da entrambi.

## Wire contract

`UserRead` contiene soltanto `user_id`, `email`, `display_name`, `status`,
`created_at`, `updated_at`. Login restituisce `{ "user": UserRead }` e imposta
`afos_session`; logout restituisce 204 senza body. Errori auth v1 usano envelope
statico `afos.auth-api-error/v1`. Successi ed errori impostano `Cache-Control:
no-store` e `X-Content-Type-Options: nosniff`.

Il design è compatibile con un futuro BFF Next.js che inoltri cookie e header, ma
PR54 non implementa proxy, frontend o middleware per risorse future.

## Limiti residui

Non sono disponibili reset password, email verification, delivery email,
revoca globale, MFA, OAuth o gestione tenant. Le sessioni hanno sola scadenza
assoluta e non un refresh token separato. I test PostgreSQL reali sono governati
da `AFOS_TEST_DATABASE_URL`; senza tale configurazione le certificazioni
PostgreSQL-specifiche restano esplicitamente skipped.
