# Draft Rule Pack Boundary v0

## Scopo

Il boundary v0 carica e valida Rule Pack editoriali locali in stato
`DRAFT / UNVALIDATED`. Non approva, non pubblica, non esegue regole e non interpreta
norme. Non usa rete, database, LLM, template o codice proveniente dai documenti.

## Layout

La root contiene `manifest.yaml`. Le regole dichiarate risiedono sotto `rules/`; i file
test previsti risiedono sotto `tests/`. `README.md` è documentale. Ogni file YAML nelle
directory controllate deve essere dichiarato nel manifest.

I path dichiarati sono relativi ASCII con separatore `/`. Sono vietati path assoluti,
drive e UNC Windows, backslash, segmenti vuoti, `.` e `..`, percent encoding, caratteri
di controllo, symlink, junction, reparse point e collisioni case-insensitive. Il path
risolto deve rimanere sotto la root risolta. La policy viene applicata ai DTO prima
dell'inventario: gli errori usano `manifest.yaml` e il field path della dichiarazione,
senza riportare il valore malevolo. Anche source file di issue, digest e record compilati
devono rispettare la stessa policy. Ogni API pubblica del loader valida autonomamente la
root, anche quando non è preceduta da `inspect_rule_pack_root`.

## Limiti

| Risorsa | Limite |
|---|---:|
| Manifest | 256 KiB |
| Singola regola | 128 KiB |
| Singolo test vector opaco | 256 KiB |
| Pack complessivo | 8 MiB |
| Regole | 100 |
| Test vector dichiarati | 500 |
| File complessivi | 603 |
| Profondità YAML | 32 |
| Nodi YAML | 50.000 |
| Issue nel report | 1.000 |

La lettura usa limite + 1 byte e l'hash è calcolato sugli stessi byte letti una sola
volta. UTF-8 con BOM e sequenze UTF-8 invalide sono rifiutati.

## Manifest e registri

Il manifest `afos.rule-pack/v0` contiene identità e versione di pack e misura, ambito
territoriale e locale, lifecycle/binding, periodo di efficacia, owner/reviewer, source
registry, interpretation registry e dichiarazioni di regole e test.

Una fonte normativa contiene `source_id`, `source_version`, titolo, `source_type`, URI
ufficiale, date di pubblicazione e recupero, stato di verifica e content SHA-256. Il
`source_type` è un identificatore uppercase ASCII, per esempio `OFFICIAL_DOCUMENT`,
`OFFICIAL_FAQ` o `OFFICIAL_NOTICE`; non determina precedenza o comportamento.

L'URI, quando presente e diverso da `PENDING`, deve essere HTTPS assoluto, con hostname,
senza credenziali o fragment. Il validator non accede alla URI. `content_sha256` è
`PENDING` oppure un digest lowercase dei byte della fonte acquisita.

Ogni interpretazione ha id e SemVer, lifecycle, fonti con locator, rationale, autore,
reviewer e decision record. Una interpretazione `APPROVED` richiede reviewer diverso
dall'autore e un decision record. Ogni interpretazione richiede almeno un source ref;
ogni regola richiede almeno un riferimento normativo e non ne ammette duplicati. Una
catena DRAFT può riferire una fonte `PENDING`, purché il collegamento strutturale sia
completo. Il validator non modifica questi dati.

## Regole e catena di provenienza

Ogni regola editoriale dichiara `interpretation_id` e `interpretation_version`. Il
validator richiede che:

1. l'interpretazione esista alla versione esatta;
2. tutte le fonti dell'interpretazione esistano alla versione esatta;
3. ogni riferimento normativo della regola esista nel source registry;
4. lo stesso riferimento, locator incluso, sia collegato dall'interpretazione.

Il DTO editoriale converte esplicitamente enum, date, Decimal, tuple, typed value e
applicability. La costruzione finale usa il modello `Rule` esistente. Soltanto regole
`DRAFT / UNVALIDATED` producono `CompiledEditorialRule`; il wrapper conserva misura,
interpretazione, path relativo e digest. Il relativo `Rule.is_executable` è sempre
false.

## Policy di evidenza qualificata

Il DTO editoriale accetta `applicability_evidence_policy` e
`requirement_evidence_policy` come allowlist opzionali non vuote di coppie esatte
`(source_type, extraction_method)`. Rifiuta coppie duplicate, enum non esatti e campi
extra, quindi ordina le coppie canonicamente prima della conversione nel modello
engine. Le due posizioni restano distinte; la policy di applicabilità richiede una
applicability `predicate`.

Le policy presenti fanno parte della proiezione semantica della regola e si propagano
in candidate, promozione e release. I campi assenti sono omessi: un Rule Pack legacy
senza policy conserva la stessa preimage e lo stesso semantic hash. Cambiare una
coppia o spostare una policy tra applicability e requirement cambia invece il
semantic hash. La semantica decisionale è descritta in
[`qualified-rule-evidence-policy-v0.md`](qualified-rule-evidence-policy-v0.md).

## Hash canonici

Il source SHA-256 usa i byte originali e cambia con line ending, commenti, whitespace,
quoting e ordine delle chiavi.

Il semantic SHA-256 usa JSON UTF-8 con chiavi ordinate, separatori compatti,
`ensure_ascii=false` e `allow_nan=false`. Date ed enum diventano stringhe; Decimal usa
notazione senza esponente preservando la scala validata. Registry e collezioni
insiemistiche sono ordinati per chiave stabile; le liste semanticamente ordinate,
inclusi i valori di `in`, conservano l'ordine.

Le mapping key devono essere già stringhe: non vengono convertite con `str`. Float
finiti e non finiti sono sempre rifiutati. I datetime sono ammessi soltanto con timezone
esplicita. Queste regole impediscono collisioni o perdite nella proiezione canonica.

La proiezione pack include identità, versioni, lifecycle/binding, periodo, metadata
misura, fonti incluso `content_sha256`, interpretazioni e regole convertite. Esclude
expected source hash, artifact digest, contenuto dei test vector e futuri metadata di
approvazione. Non genera timestamp o identificatori.

## Report

`ValidationReport` è strict e frozen. Le issue usano enum chiusi, path relativi e ordine
deterministico. I contatori devono corrispondere alle issue e
`is_structurally_valid` dipende soltanto dall'assenza di errori.
Il report contiene al massimo `max_issues` issue; in caso di troncamento include
`ISSUE_LIMIT_EXCEEDED` e conserva sempre `PUBLICATION_GATE_NOT_EVALUATED`. Ordinamento e
troncamento non dipendono dall'ordine di discovery.

Nel boundary DRAFT:

- `publication_gate_evaluated`, `is_publishable` e `is_executable` sono sempre false;
- `PUBLICATION_GATE_NOT_EVALUATED` è sempre presente come warning;
- `TEST_VECTOR_CONTENT_NOT_EVALUATED` compare solo se sono dichiarati file test.

Se è presente almeno un errore, `compiled_rules` è vuoto e
`pack_semantic_sha256` è `null`. Il modello di risultato rifiuta costruzioni manuali
incoerenti. Ogni regola compilata resta `DRAFT / UNVALIDATED` e non eseguibile.

I messaggi non contengono stack trace, sorgente, valori documentali o path assoluti.

## API interna

- `inspect_rule_pack_root(path, limits)`;
- `load_editorial_document(root, relative_path, limits)`;
- `parse_editorial_yaml(bytes, source_file, limits)`;
- `canonicalize_semantic_projection(projection)`;
- `validate_draft_rule_pack(path, limits)`.

I test vector sono byte opachi: vengono controllati soltanto path, presenza, dimensione,
inventario e source hash. Parsing, modelli, esecuzione, transizioni e publication gate
sono fuori dal v0 DRAFT.

## Handoff verso Candidate Snapshot v0

Il contratto [`test-suite-candidate-snapshot-v0.md`](test-suite-candidate-snapshot-v0.md)
rilegge la snapshot dichiarata, ricomputa i digest e interpreta esclusivamente i file
test tramite lo stesso `RestrictedSafeLoader`. La preparation rivalida autonomamente
anche dimensioni per tipo, dimensione pack e numero di documenti: non assume che gli
input siano già passati dall'helper del loader. Il Draft Boundary non cambia semantica:
continua a restituire regole `DRAFT / UNVALIDATED` e test opachi.

La candidate preparation può risolvere soltanto i warning
`PUBLICATION_GATE_NOT_EVALUATED` e `TEST_VECTOR_CONTENT_NOT_EVALUATED`; ogni altro
warning draft resta bloccante. Il candidato risultante è soltanto `READY_FOR_TEST`, non
è eseguibile e non rappresenta approvazione o pubblicazione.

## Handoff verso Pre-Eligibility Case Intake v0

Il contratto [`pre-eligibility-case-intake-v0.md`](pre-eligibility-case-intake-v0.md)
rivalida via JSON la `DraftRulePackValidation`, ricomputa il semantic hash del pack e
delle compiled rule e deriva da queste ultime l'unico catalogo di fact path e tipi
ammesso per un caso. Il Draft Boundary resta invariato: le regole consegnate sono
sempre `DRAFT / UNVALIDATED`, non vengono approvate né eseguite e i warning non vengono
rimossi. L'handoff produce esclusivamente una snapshot di input per una futura
valutazione.

## Handoff della misura

La Case Intake deriva `measure_id` e `measure_version` esclusivamente dal manifest
rivalidato. `measure_id` deve coincidere con tutte le compiled rule;
`measure_version` non viene duplicato nelle compiled rule. Il manifest accetta una
versione misura non blank di massimo 100 caratteri e ne preserva esattamente il
testo.
