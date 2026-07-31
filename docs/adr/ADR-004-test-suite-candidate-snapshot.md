# ADR-004 — Test Suite Contract & Candidate Snapshot

- Stato: Accepted
- Data: 2026-07-31

## Contesto

Il Draft Rule Pack Boundary conserva i test dichiarati come byte opachi. Prima di
eseguire regole è necessario un confine separato che validi il contratto dei test,
verifichi readiness normativa e leghi semantica ed esatti byte in una snapshot non
eseguibile.

## Decisione

AFOS introduce suite versionate rule e aggregate con DTO editoriali distinti dai
modelli Rule Engine. Le conversioni sono esplicite e il parser resta il
`RestrictedSafeLoader` esistente.

Gli input Pydantic attraversano un round-trip JSON realmente rivalidante. I documenti
caricati sono non fidati: path, contenuto, digest e inventario vengono ricontrollati.
`prepare_candidate` rivalida anche i limiti per tipo di artifact, pack complessivo e
numero di file prima del parsing, indipendentemente dall'helper che li ha caricati.

I casi, facts, observations, riferimenti ed evidence ID sono set-like e vengono ordinati
solo dopo la deduplica. I valori `in` mantengono l'ordine. Il candidato lega sia i
semantic hash sia i source hash, quindi una permutazione editoriale conserva la
semantica della suite ma cambia artifact-set e candidate hash.

Il case hash di deduplica esclude i tre ID di correlazione (`test_case_id` e i due
`evaluation_id`), che devono comunque coincidere nel DTO. Il suite semantic hash li
include integralmente: deduplica del caso e identità completa della suite sono contratti
separati.

La `PublicationCandidate` usa lo stato di boundary `READY_FOR_TEST`, conserva regole
`DRAFT / UNVALIDATED` e non rappresenta lifecycle, approvazione o release. Include
identità e versione della misura nel record hash-bound. Una sola validazione condivisa
impone le invarianti cross-pack, cross-target, expected/evidence e aggregate rule-set sia
durante la preparation sia nella costruzione diretta del modello pubblico.

## Conseguenze

- un test YAML non entra direttamente nei modelli decisionali;
- expected result incompleti o incoerenti vengono respinti prima del runner;
- copie rinominate dello stesso caso non simulano test distinti;
- candidati hash-coerenti non possono mescolare pack, misure, target o expected;
- una modifica dei byte invalida la snapshot anche a semantica invariata;
- report pubblici non riflettono contenuti non fidati;
- esecuzione, coverage, approval e release restano incrementi autonomi;
- nessuna nuova dipendenza è necessaria.
