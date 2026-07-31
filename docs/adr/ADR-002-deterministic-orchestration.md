# ADR-002 — Orchestrazione deterministica

- Stato: Accepted
- Data: 2026-07-31

## Decisione

Il workflow MVP è una state machine deterministica. Gli LLM sono componenti
stretti per estrazione, composizione e critique; non pianificano liberamente e
non dispongono di tool o accesso diretto ai dati.

## Conseguenze

- transizioni riproducibili e idempotenti;
- autorizzazione server-side a ogni comando;
- costo e retry controllabili;
- architettura target dei dieci agenti differita ai gate successivi.

