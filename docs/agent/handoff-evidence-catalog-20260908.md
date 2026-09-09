# Handoff: catalogo di evidenze selezionabili (da implementare)

## Ripresa e Git

Aprire esattamente:
`C:\Users\lammi\Desktop\Projects\YepaResearch\afos-opportunity-research-v0\artifacts\report-validation-diagnostics`.
Branch: `feat/pr74-isolated-comparison-probe`, senza upstream configurato.
HEAD prima del commit di questo handoff:
`2b65e505976fe533631821cd898cc9494f7c528a`.
L'HEAD di consegna è il commit documentale che contiene questo file: risolverlo
con `git rev-parse HEAD` e verificare branch/status prima di qualsiasi edit.

PR [#74](https://github.com/LGianluca/afos/pull/74), verificata in sola lettura
in questa sessione: OPEN, branch remoto `feat/openrouter-provider-v0`, HEAD
`431ebdad560e46934691d6a9e05b6b33b8af5e60`.
Due commit successivi locali, non pubblicati nella PR:

- `209961e757a60c27fe8187b6c02abeac4c432a32`: risolve l'import SDK prima
  dell'installazione del trasporto di cattura sintetica; già applicato localmente.
- `2b65e505976fe533631821cd898cc9494f7c528a`: diagnosi e regressioni del
  rifiuto catturato; nessuna soluzione del comportamento del modello.

Anche questo handoff resta locale. Worktree pulito prima della sua creazione;
regressioni e fixture già committate in 2b65e505. Conservare tutti i branch e
worktree. Non effettuati polling CI, nuovi test o push in questa sessione.
L'ultimo gate verde registrato era 34230378793 su 431ebdad; non è una
certificazione dei commit locali successivi. Nessuna nuova verifica CI qui.

## Diagnosi riproducibile

Leggere [diagnosi completa](full-smoke-captured-rejection-20260908.md),
[runbook cattura](full-smoke-capture-runbook.md) e AGENTS.md.
Conversazione `3468fa9d-9e77-4d02-92a2-3a8bb87e1940`, turno
`33896189-7958-4847-9ccb-74a49e678dc0`, tentativo 1, 8 settembre
15:56:41–15:57:21 Europe/Rome. Non confondere con il progetto sidebar
`6596f6c5-2619-44ff-a1a2-47992c34b3fa`.

Profilo valido, Exa HTTP 200, tre reader HTTP 200, confronto HTTP 200/stop
e schema Comparison valido. Costruzione ResearchReport rifiutata con
`evidence_not_literal`. Primo riferimento:
`opportunities[0].claims[0].evidence[0]`, beneficiaries, s1/text:1.
Il modello ha collassato gli a capo; altri riferimenti citano s2 usando s1.
Otto riferimenti non validi individuati offline. Nessun timeout: 40,25 s
complessivi, payload 31275 byte sotto il limite. Nessun difetto dimostrato
di cattura, trasformazione o validatore. Il prompt già richiede sottostringhe
letterali e source/anchor corretti. Il vecchio rifiuto live senza cattura
resta distinto e non è stato ricostruito.

Cattura originale, fuori Git:
`C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-capture-01`.
Replay originale immutato:
`C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-replay-01`.
Contiene profilo, Exa, reader, fonti effettive, richiesta/risposta, schema,
input report e diagnostica. Report finale assente correttamente per rifiuto.
Il replay ha verificato la richiesta serializzata esatta e riprodotto il codice.
Non sovrascrivere gli artefatti, non importarli integralmente in Git.

## Proposta tecnica, non ancora implementata

Generare deterministicamente un catalogo limitato di estratti dalle sole
Source/Passage effettivamente acquisiti e conservati dopo i limiti aggregati.
Ogni voce associa un identificativo stabile nel contesto della richiesta a
source_id, anchor, quote letterale e posizione/versione necessari al replay.
La segmentazione deve preservare caratteri, spazi e a capo: usare intervalli
del testo originale, non riscrittura o normalizzazione approssimativa.
Definire esplicitamente granularità, dimensioni e copertura; dichiarare eventuali
omissioni invece di troncare citazioni. Non aggiungere chiamate LLM.

Separare lo schema di drafting del confronto dal contratto persistito:
il modello seleziona evidence_id consentiti, senza ricopiare quote/source_id.
Il server risolve tali ID usando esclusivamente il catalogo di quella richiesta,
ricostruisce Evidence(source_id, anchor, quote), quindi attraversa gli attuali
validatori ResearchReport. ID sconosciuti, duplicati ambiguamente definiti o
di un altro catalogo vanno rifiutati, senza fallback a URL/testo arbitrario.
Versionare prompt/schema/catalogo e conservare la mappa nella cattura per replay.
Preservare replay dei vecchi artefatti con schema esplicito; nessuna migrazione
silenziosa delle risposte o dei report storici.

Selezionare un estratto valido NON dimostra che sostenga semanticamente la claim.
Restano le regole SOURCE_FACT/INFERENCE/UNVERIFIED, ufficialità temporale,
stati OPEN/OFFICIALLY_ANNOUNCED/CLOSED/UNKNOWN e CONFLICT: due evidenze distinte
sono necessarie, non prova semantica di contraddizione. Mantenere limiti payload
sulla richiesta realmente serializzata prima della prenotazione/chiamata,
scadenze, cancellazione e rifiuto dei risultati tardivi.

## File e contratti da revisionare insieme

- `apps/api/app/services/research_drafting.py`: prompt e schema di drafting condivisi.
- `apps/api/app/services/opportunity_research.py`: Evidence/Claim/Comparison,
  ResearchProvider.compare, ResearchRunner, trasformazione e ResearchReport.
- `apps/api/app/adapters/openrouter_research.py` e `openai_research.py`:
  structured output/normalizzazione; preservare entrambi gli adapter.
- `apps/api/app/adapters/research_sources.py`, `research_source_worker.py`:
  Source/Passage e reader da riutilizzare, SSRF/provenienza invariati.
- `scripts/comparison_report_probe.py`, `synthetic_research_capture.py`:
  acquisizione schema/catalogo, output originale, replay senza rete.
- `apps/api/tests/test_conversation_research.py`, test degli adapter,
  `scripts/test_comparison_report_probe.py`, `test_synthetic_research_capture.py`:
  regressioni mirate dei boundary effettivamente modificati.
- `evaluation/opportunity-research/v0/captured-comparison-rejection.json`:
  fixture minimizzata dal caso reale con hash degli originali.
- Contratto persistito `afos.opportunity-research/v0`, consumo UI e JSON schema:
  preferire nessun cambiamento se la risoluzione restituisce Evidence attuali.

## Verifiche già eseguite e future

Diagnosi precedente: replay originale fallito come previsto; quattro nuovi
casi (due rifiuti reali minimizzati, due controlli positivi costruiti) più sei
regressioni diagnostiche direttamente pertinenti: 10 passed, Ruff passed.
I controlli positivi non sono replay riusciti dell'output live, né prova di
nuovo comportamento del modello. Nessun test aggiuntivo in questo handoff.

Alla futura implementazione verificare offline: determinismo e literalità del
catalogo, confini/sorgenti parziali, ID errati o di altro catalogo, risoluzione
e validator invariati, CONFLICT distinto, limite serializzato senza consumo,
compatibilità OpenAI/OpenRouter, cattura/replay nuovo e storico. Nessuna full
suite locale duplicata. Eventuale prova live successiva: solo confronto →
trasformazione → validazione con input catturati, al massimo un POST modello,
zero Exa/reader, solo dopo distinta autorizzazione; non è uno smoke completo.

## Runtime e vincoli operativi

Runtime separato:
`C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0`,
HEAD verificato `209961e757a60c27fe8187b6c02abeac4c432a32`.
Alla consegna porte in ascolto: API 127.0.0.1:8000 PID 340324,
web :3000 PID 341732, PostgreSQL :5432 PID 5780. Nessun servizio arrestato,
riavviato o riconfigurato in questa sessione; i PID sono una fotografia,
da riverificare in sola lettura alla ripresa. Ultima diagnosi: nessun turno attivo.
URL locale http://localhost:3000. Non inviare messaggi.

Residuo **0 POST OpenRouter / 0 POST Exa / 0 ricerche**. Ledger conservato:
`C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json`.
Hash verificato nella diagnosi:
`93d1d8ad025c0638bae44ad438567196b5b10b7d1657681b64115c130d767633`.
Configurazione esterna (non stampare/committare):
`C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json`.
DeepSeek V4 Flash 0423, solo StreamLake; Exa diretto, OpenRouter web search
disabled, zero fallback/retry. Limiti ricerca 100/330/340/355/370/380 s;
massimo tre fonti, confronto 4000 token. Nessuna modifica a questi valori.

Vincoli di ripresa: **nessuna inferenza, ricerca, grant/reset, modifica runtime,
merge o deploy/VPS**. Conservare messaggi, turni, audit, ledger, cattura,
configurazioni e tutti i worktree. Nessuna nuova implementazione è stata
avviata da questo incarico documentale.
