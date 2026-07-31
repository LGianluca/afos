# AFOS — Agentic Finance OS

AFOS è il sistema operativo agentico per la finanza agevolata sviluppato da
Yepa Research S.r.l.

Il primo MVP è intenzionalmente circoscritto:

- un Rule Pack commerciale: Voucher Digitalizzazione PMI Piemonte 2026;
- un input documentale: preventivo/offerta tecnica PDF;
- un output vendibile: Dossier AFOS di Pre-Ammissibilità;
- un orchestratore deterministico;
- revisione umana obbligatoria prima del rilascio esterno.

## Stato

`Gate 0 — Technical spike`

La baseline iniziale comprende:

- frontend React/TypeScript;
- API FastAPI/Python;
- Rule Engine deterministico con logica a cinque stati;
- Rule Pack versionati;
- test automatici e CI;
- documentazione architetturale e decision log.

## Struttura

```text
apps/web                 interfaccia AFOS
services/api             API, dominio e Rule Engine
rule-packs               fonti, interpretazioni, regole e test normativi
evaluation               dataset e fixture di valutazione
docs                     architettura, ADR e specifiche
supabase                 migrazioni, RLS e test database
```

## Avvio rapido

Le istruzioni eseguibili saranno consolidate durante Gate 0. Non usare ancora
questa baseline in produzione o per dossier destinati a clienti.

## Proprietà

Copyright © 2026 Yepa Research S.r.l. Tutti i diritti riservati.

