# ADR-013 — Dossier di Pre-Ammissibilità v0

## Stato

Accettata.

## Contesto

La valutazione di pre-ammissibilità produce già un esito deterministico e hash-bound. Serve
un artifact leggibile e verificabile che lo rappresenti senza decidere nuovamente, ampliare
il Rule Pack o introdurre testo generativo.

## Decisione

Introduciamo `PreEligibilityDossier` e il boundary
`build_pre_eligibility_dossier(snapshot, executable_rule_pack, evaluation_outcome)`.
Il boundary accetta soltanto i tre tipi pubblici esatti, li rivalida separatamente con un
round-trip JSON e verifica gli hash autonomamente. Dopo i controlli preliminari richiama una
sola volta `evaluate_pre_eligibility_case`; non richiama Rule Engine, `evaluate_rule` o
`aggregate_results`. L'outcome fornito deve coincidere integralmente con il replay.

Il dossier è una proiezione completa dei `RuleResult`. Le classificazioni operative sono
chiuse: `SATISFIED`, `NOT_SATISFIED`, `INFORMATION_REQUIRED`,
`CONFLICT_REQUIRES_REVIEW` e `NOT_APPLICABLE`. La checklist è una mappatura deterministica
di stato e reason code; non contiene consigli normativi inventati.

La state machine ha soltanto `COMPLETED` e `BLOCKED`. `COMPLETED` contiene il dossier e
nessun finding bloccante; `BLOCKED` non contiene mai artifact parziali. Gli esiti
`NOT_ELIGIBLE` e `NOT_DETERMINABLE` restano risultati validi, non errori strutturali.

Il digest usa una proiezione esplicita, JSON canonico AFOS UTF-8, SHA-256 e separazione di
dominio `pre-eligibility-dossier`. Tutti i campi del dossier sono semantici, salvo il campo
digest che è escluso per evitare autoriferimento. Il confronto usa `hmac.compare_digest`.

Il renderer Markdown è puro e rivalida il dossier. Esegue escaping dei dati in tabella,
ha un limite UTF-8 di 200.000 byte e non usa filesystem, rete, clock, environment, database
o template engine.

La provenienza completa del caso è propagata nel dossier: `applicant_id`, `project_id`,
`release_id`, `case_snapshot_sha256` e `document_catalog_sha256` si aggiungono agli altri
binding e sono inclusi nella proiezione hash.

I modelli rifiutano contraddizioni autonomamente verificabili anche con digest ricalcolato:
ID dossier non deterministico, relazione incoerente tra esito e conteggi, scope o periodo
divergenti, più versioni dello stesso rule ID, tuple non canoniche e inventari evidenza non
coincidenti con gli ID dichiarati disponibili. Gli ID referenziati devono esserne un
sottoinsieme. Gli evidence ID sono globalmente unici e la matrice source/document/extraction
coincide con il contratto Evidence upstream.

La neutralizzazione Markdown è contestuale per testo, list item, inline code e celle. CR/LF
diventano spazi; HTML e caratteri Markdown strutturali diventano entità, impedendo heading,
quote, link, tabelle, HTML e code fence iniettati.

Il dossier distingue le evidenze disponibili da quelle effettivamente usate. Gli ID
disponibili provengono dal runtime report rivalidato, coincidono con l'inventario completo
del Case Snapshot e includono come sottoinsieme tutti gli ID referenziati dai finding. Il
limite di 1.000 observation coincide con il massimo rappresentabile dal Case Snapshot ed è
verificato, dopo il round-trip JSON, prima del replay. Un artifact costruito fuori contratto
con 1.001 observation fallisce la rivalidazione upstream. Il limite azioni è 100, una per
ciascuna regola massima.

Un hash coerente dimostra integrità della proiezione, non autenticità esterna. Quest'ultima
dipende dalla custodia server-side di snapshot, release e digest; il boundary garantisce che
i valori del dossier provengano esclusivamente dagli artifact rivalidati.

## Conseguenze

Il dossier è riproducibile e verificabile a partire dagli artifact del caso. L'inventario
evidenze conserva solo identificatore, fact path, tipo fonte, eventuale identità/versione
documento e metodo di estrazione: non conserva documento, OCR o binari. I testi dei limiti
sono statici e versionati.

Il v0 non persiste, non espone endpoint, non genera PDF e non rilascia automaticamente un
dossier. Questi passaggi richiederanno contratti successivi per persistenza/API, rendering
PDF e workflow di revisione e rilascio umano.
