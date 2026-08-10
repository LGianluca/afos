# ADR-030: User authentication foundation v0

## Status

Accepted.

## Decision

AFOS introduces only the identity/authentication vertical slice: UUID-backed
users, separate password credentials, revocable opaque sessions, and one-time
password-reset tokens. Organization and all application-domain persistence are
explicitly deferred.

Passwords are hashed with Argon2id through `argon2-cffi`; raw passwords and all
browser/reset token values are never stored. Sessions and reset tokens retain a
SHA-256 digest only. Password changes revoke every active server-side session.

## Consequences

- The schema is introduced as Alembic revision `20260810_0002`.
- Cookie sessions are HttpOnly and use `Secure` outside development.
- Reset request responses are intentionally generic, and no reset token is ever
  returned by the API. Delivery remains disabled pending an approved mail flow.
- No Supabase dependency, organization model, or domain entity is introduced.
