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

### Registry server-controlled

`/v1/pre-eligibility/dossiers` e' legacy v0 e deprecated.
`/v2/pre-eligibility/dossiers` usa soltanto la catena governed v1, espone
profilo/assurance e richiede almeno `HUMAN_CONFIRMED`, senza fallback.

L'endpoint dossier richiede uno snapshot JSON del Rule Pack Release Registry
predisposto dal deployment. Il path assoluto è configurato esclusivamente tramite
`AFOS_RULE_PACK_RELEASE_REGISTRY_PATH`; il processo legge e rivalida il file una sola
volta durante il bootstrap.

Da `services/api`, avviare la composition root configurata con:

```powershell
python -m uvicorn afos_api.main:create_configured_app --factory
```

Il file deve essere un regular file locale, non un symlink, junction o reparse point.
Ownership, permessi e sostituzione atomica tra riavvii sono responsabilità del
deployment. `afos_api.main:app` resta intenzionalmente non configurata: mantiene
`/health`, ma l'endpoint dossier risponde con l'errore interno statico.

## Proprietà

Copyright © 2026 Yepa Research S.r.l. Tutti i diritti riservati.
