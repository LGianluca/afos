# Qualified Rule Evidence Policy v0

## Scopo

Il contratto v0 permette a una regola di dichiarare quali evidenze possono sostenere
il predicato di applicabilità e il requisito principale. La policy è deterministica,
locale alla regola e basata esclusivamente sulla provenienza già strutturata in
`EvidenceRef`. Non assegna affidabilità, priorità o confidence e non risolve conflitti.

Le due posizioni indipendenti sono:

- `applicability_evidence_policy`, ammessa soltanto con applicability `predicate`;
- `requirement_evidence_policy`, applicata al `fact_path` principale.

Entrambe sono opzionali. L'assenza conserva esattamente il comportamento legacy.

## Modello e matching

Una `QualifiedEvidencePolicy` contiene una allowlist non vuota di
`EvidenceQualification`. Ogni qualification è la coppia esatta
`(source_type, extraction_method)`. Le coppie duplicate sono vietate e la collezione
viene ordinata lessicograficamente per i due valori enum. Il matching è sulla coppia
intera: due coppie ammesse non generano il prodotto cartesiano dei rispettivi campi.

Per esempio, ammettere `(DOCUMENT, HUMAN_VERIFIED)` e
`(OFFICIAL_REGISTRY, REGISTRY_IMPORTED)` non ammette
`(DOCUMENT, REGISTRY_IMPORTED)`.

DTO editoriale e modello engine sono strict, frozen e `extra=forbid`. Gli enum restano
chiusi e non sono accettate sottoclassi di stringa come scorciatoia di coercizione.

## Semantica fail-closed

La policy si applica a tutte le osservazioni attive del fatto interessato. Se anche
una sola osservazione non corrisponde a una coppia ammessa, l'intero fatto non è
qualificato e l'engine produce `UNKNOWN / EVIDENCE_NOT_QUALIFIED`.

Lo stage è `APPLICABILITY` per la policy di applicabilità e `REQUIREMENT` per quella
del requisito. `used_evidence_ids` contiene, ordinati, gli ID di tutte le osservazioni
attive esaminate; nello stage di applicabilità gli stessi ID sono presenti anche in
`applicability_evidence_ids`. Non viene restituito un observed decisionale.

La precedenza dentro la risoluzione di un fatto è:

1. fatto assente o senza osservazioni: `MISSING_FACT`;
2. evidenza non qualificata: `EVIDENCE_NOT_QUALIFIED`;
3. almeno un valore null: `NULL_VALUE`;
4. valori discordanti: `EVIDENCE_CONFLICT`;
5. controllo del tipo e applicazione del predicato.

Una policy quindi non trasforma un fatto mancante in un errore di qualifica e non
consente a null, conflitto o type mismatch di mascherare evidenze non autorizzate.

## Separazione delle posizioni

Le due policy non si ereditano e non fanno fallback l'una sull'altra. Una policy del
requisito non limita l'applicabilità; una policy di applicabilità non limita il
requisito. `always` non consuma evidenza di applicabilità e quindi vieta una
`applicability_evidence_policy`.

## Canonicalizzazione e hash

La proiezione canonica rappresenta una policy con `allowed_qualifications`, ordinato
per coppia esatta. L'ordine dichiarativo non cambia gli hash. Aggiunta, rimozione,
modifica o scambio tra posizione applicability e requirement cambia invece le
preimage semanticamente interessate.

La policy è inclusa nella proiezione della regola DRAFT, nel candidate snapshot, nella
regola promossa, nell'executable rule entry, nel catalogo, nella release e
nell'executable pack. I campi opzionali assenti vengono omessi dalle proiezioni e dalla
serializzazione: le preimage e gli hash dei Rule Pack legacy senza policy restano
invariati.

La promozione modifica soltanto lifecycle e binding. Prima di produrre l'executable
entry confronta il dump completo della regola promossa, ripristinando quei due campi,
con il dump originale. Qualunque aggiunta, rimozione, modifica o scambio di policy
interrompe la release.

## Compatibilità e limiti

- I Rule Pack esistenti non devono dichiarare nuovi campi.
- Una modifica di policy è una modifica semantica della regola e deve seguire il
  normale governo di versionamento, test, review, approval e release.
- La policy non filtra osservazioni: una osservazione non qualificata rende unknown il
  fatto intero.
- Non sono introdotti ranking, quorum, fallback, superseding, normalizzazione o
  inferenza della provenienza.
- La validità strutturale di `EvidenceRef` resta distinta dall'idoneità stabilita dalla
  policy della singola regola.
