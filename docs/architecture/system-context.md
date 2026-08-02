# AFOS system context — Gate 0

## Trust boundaries

```text
Browser
  -> Domain API / authorization
    -> server-controlled registry snapshot (local bootstrap input)
    -> Modular monolith
      -> deterministic Rule Engine
      -> dossier service
      -> durable jobs
    -> PostgreSQL / RLS
    -> tenant-scoped object storage
    -> LLM gateway (scoped, budgeted, no direct tools)
    -> ingestion sandbox (quarantine, no egress)
```

## Invariante principale

Nessun output generativo può modificare lo stato di ammissibilità prodotto dal
Rule Engine. Ogni claim operativo deve essere riconducibile a un result payload,
una fonte o un'evidenza versionata.

Il registry snapshot locale è letto una sola volta prima di servire request. Il
deployment controlla path assoluto, ownership, permessi e sostituzione atomica. Gli
hash AFOS verificano integrità e binding, non autenticità della provenienza.
