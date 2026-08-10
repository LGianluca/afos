# ADR-030: User and password persistence foundation v0

## Status

Accepted.

## Decision

AFOS introduces only the persistent identity foundation: a UUID-backed user
and its optional one-to-one password credential. Alembic revision
`20260810_0002` owns these two tables. There is no HTTP authentication,
registration, login, logout, session, cookie, password-reset, lockout, role,
authorization, or organization contract in this decision.

Email identity uses a documented application and database policy. Surrounding
Unicode whitespace is trimmed, input is normalized to NFC, the local part must
be ASCII, internationalized domains are converted to IDNA ASCII, and the whole
identity is lowercase because AFOS treats it as case-insensitive. Validation
never performs DNS checks. PostgreSQL enforces ASCII, lowercase, trimmed,
whitespace-free, unique stored identities.

Passwords are never normalized. Exact built-in strings are bounded by
character and UTF-8 byte length before Argon2id hashing. Argon2id parameters
and acceptable encoded-hash resource limits are declared in code. Only encoded
hashes are persisted; verification fails closed, and explicit needs-rehash and
rehash operations support a future authentication service.

## Consequences

- The HTTP composition root does not import or configure this persistence
  foundation.
- Database environment, engine, and session lifecycle remain owned by the
  pre-existing `app.db` infrastructure and Alembic composition boundary.
- PostgreSQL tests prove migration reversibility, one-to-one lifecycle, cascade
  deletion, and database-level email uniqueness when a real test database is
  available.
- No Supabase hosted data or service is accessed, migrated, changed, or
  decommissioned.
- HTTP authentication, email verification, sessions, password reset, roles,
  tenant authorization, and any hosted-data migration require later decisions.
