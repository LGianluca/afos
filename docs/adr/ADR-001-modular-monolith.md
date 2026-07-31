# ADR-001 — Modular monolith per Gate 0

- Stato: Accepted
- Data: 2026-07-31

## Decisione

AFOS parte come modular monolith con frontend React/TypeScript, Domain API
FastAPI/Python, PostgreSQL/Supabase e worker isolati per ingestion.

## Motivazione

Il team deve ottimizzare velocità di apprendimento, transazioni, testabilità e
riduzione dei failure mode. I confini di dominio restano espliciti, così da
permettere estrazioni future quando carico o ownership lo richiederanno.

## Conseguenze

- una codebase e una pipeline di rilascio principali;
- Rule Engine Python puro, indipendente da FastAPI;
- niente microservizi prematuri;
- job e outbox persistenti prima di introdurre orchestratori distribuiti.

