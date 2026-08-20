# ADR-042: Governed Evaluation Snapshot v1

- Stato: Accepted
- Data: 2026-08-20
- Ambito: PR50

## Contesto

PR49 seleziona e autorizza temporalmente un `ExecutableRulePackV1`, ma non valuta
evidence di caso. Il runtime evaluation v0 usa il vecchio pack, conserva soltanto gli
evidence ID e ricalcola l'aggregato durante la validazione. Non può quindi costituire
lo snapshot autonomo richiesto da PR50.

## Decisione

Introduciamo primitive generiche per evidence, projection, valutazione e snapshot,
più un boundary autorizzativo Iperammortamento e una CLI serialized-first. La CLI
riceve esclusivamente l'authorized resolution outcome PR49 e il governed evidence
snapshot. `as_of`, identità della misura, release, catalogo e pack derivano soltanto
dall'outcome `RESOLVED`; non esistono duplicati caller-owned.

L'identità della valutazione è content-addressed:

```text
GEV1:SHA256(domain,
  resolution_record_sha256 + evidence_snapshot_sha256)
```

Il boundary richiede sette anchor esterni espliciti: activation record, activated
registry, activated entry, resolution record, release, catalogo e pack. Ogni digest
autorevole è confrontato individualmente con `hmac.compare_digest`. Il boundary non
richiama activation o resolver, estrae il pack una volta, chiama il core una volta e
tratta l'outcome core come ostile.

L'authorized outcome PR49 non incorpora l'intero activation record, ma ne conserva
identità e fingerprint. PR50 incorpora quindi l'activation proof disponibile
(`activation_record_id` e SHA-256), il resolution record completo, i binding di
registry/entry e il pack selezionato completo. Non incorpora il registry.

## Evidence e selezione

Ogni item separa fact assertion, source, provenance e verification. Qualification
non è persistita: resta una decisione rule-specific del Rule Engine. Verification
stabilisce invece se l'item entra nel FactSet.

Gli intervalli sono half-open. Pending, rejected, non ancora validi, scaduti, non
ancora efficaci o non più efficaci restano nello snapshot ma sono esclusi dal
FactSet con reason code deterministici. Le evidence non qualificate non sono
pre-filtrate. Assertion ammissibili contraddittorie restano disponibili e producono
`CONFLICT`. Non esiste selezione implicita dell'observation più recente.

La disponibilità è valutata all'istante UTC `resolution_record.as_of`: un item con
`observed_at > as_of` o `verified_at > as_of` è escluso rispettivamente con
`EVIDENCE_OBSERVED_AFTER_AS_OF` o `EVIDENCE_VERIFIED_AFTER_AS_OF`. L'uguaglianza
all'istante limite è ammessa. Per evidence `VERIFIED` vale inoltre
`observed_at <= verified_at`; gli status non verificati non possono dichiarare
`verified_at`. Validità ed efficacia restano intervalli half-open indipendenti.

Tutti i datetime sono strict, UTC-aware, a secondi interi e serializzati con `Z`.
Il `date` del `EvaluationContext` è derivato da `resolution_record.as_of.date()`.

Il validator finale ripete la projection canonica partendo dall'Evidence Snapshot
incorporato e dall'istante `resolution_record.as_of`. FactSet ed excluded evidence
presentati devono coincidere esattamente, inclusi cardinalità, ordine, fact path,
typed value, evidence/source/provenance binding e reason di esclusione. I loro
self-hash non sostituiscono questo binding. Anche la funzione pubblica di projection
rivalida exact type, nested type, strict JSON round-trip, relazioni temporali,
ordinamento e hash; gli oggetti prodotti con `model_construct` falliscono chiuso.

## Exactly-once e trust boundary

Il core chiama `evaluate_rule` una volta per entry e `aggregate_results` una volta.
Non usa il runtime v0 e i validator non rigiocano engine o aggregazione. Un oracle
semantico production indipendente ricostruisce da Rule, FactSet e context il
`RuleResult` autorevole, inclusi stato, reason, observed, stage, requirement/evidence
binding e messaggio, senza richiamare `evaluate_rule`. Il confronto legge
direttamente e nominativamente tutti i campi del risultato ricevuto e dell'atteso;
non usa hash, projection di serializzazione o normalizzazioni dell'output ostile.
Un test di classificazione fallisce se `RuleResult` acquisisce un campo non
classificato. Un secondo oracle strutturale
ricostruisce conteggi, insiemi di rule ID e precedenza aggregata senza chiamare
`aggregate_results`.

Exact type, strict JSON round-trip, uguaglianza completa, binding e hash sono
verificati prima dell'uso. `KeyboardInterrupt`, `SystemExit` e `MemoryError`
propagano; le eccezioni ordinarie sono mappate una volta, senza retry. Un outcome
bloccato non contiene snapshot parziali.

Ogni confronto tra digest autorevoli nei moduli PR50 usa `hmac.compare_digest`,
incluse tutte le copie del content-addressed `evaluation_id`. Il guard-map test-only
censisce i cinque file production mediante la chiave stabile file, funzione e
ordinale nella funzione. Ogni sito classifica phase, guard, digest kind, failure
osservabile e conteggi core/rule/aggregate; siti nuovi o rimossi fanno fallire il
test. Un audit AST separato respinge `==` e `!=` applicati a SHA, fingerprint, hash,
content ID o evaluation ID autorevoli. Il controllo dinamico attraversa il boundary
pubblico, osserva actual/expected reali e delega sempre al comparatore originale
senza sostituirne l'esito.

## Eligibility e completeness

Legal eligibility riusa `ELIGIBLE`, `NOT_ELIGIBLE` e `NOT_DETERMINABLE` senza
reinterpretazione. Evidence completeness è separata e usa `COMPLETE`, `INCOMPLETE`
e `NOT_REQUIRED`.

Combinazioni ammesse:

| Legal eligibility | Evidence completeness |
| --- | --- |
| `ELIGIBLE` | `COMPLETE` |
| `NOT_ELIGIBLE` | `COMPLETE` |
| `NOT_ELIGIBLE` | `INCOMPLETE` |
| `NOT_DETERMINABLE` | `INCOMPLETE` |
| `NOT_DETERMINABLE` | `NOT_REQUIRED` |

`NOT_DETERMINABLE/COMPLETE` è vietato. Evidence extra esclusa non rende una regola
incompleta se evidence ammissibili sufficienti producono già PASS o FAIL.
La completeness attesa è ricostruita da RuleResult autorevoli, regole ed excluded
evidence autorevoli e deve coincidere esattamente per stato, reason, evidence ID,
binding, cardinalità e ordine. Reason estranei o mancanti non sono normalizzati.

## Hash e limiti

Evidence snapshot, content identity, evaluated FactSet e snapshot finale usano
projection esplicite, envelope `afos.sha256/v0`, domain separation, JSON canonico
UTF-8, chiavi ordinate, separator compatti, Decimal canonici e datetime `Z`.

La CLI applica 4 MiB a stdin e stdout, depth 32, 100.000 nodi, interi di 100 cifre,
14 elementi argv e 1.024 caratteri per token. Il payload nominale è 46.211 byte in
input e 75.230 byte in output, con headroom rispettivamente di 4.148.093 e 4.119.074
byte. Il byte limit domina la cardinalità defense-in-depth di 10.000 evidence item.

Exit `0` significa snapshot completato per qualunque coppia decisionale valida;
exit `1` segnala argv, transport, JSON, schema o anchor presentato invalido; exit `2`
segnala resolution non risolta/non autorizzata, core fault, outcome ostile/bloccato o
output failure. Missing, expired, pending, rejected, unqualified e conflict sono
risultati validi con exit `0`.

Lo stesso vale per evidence osservata o verificata dopo `as_of`: resta osservabile
fra le evidence escluse e produce un outcome di dominio, non un errore CLI.

Le suite specifiche PR46-PR49 restano responsabili degli oracle semantici upstream.
Lo smoke PR50 non li replica: per approval, release, registry, activation, NOT_FOUND,
RESOLVED e evaluation verifica esecuzione serialized-first, return code, stderr,
JSON canonico singolo, modello esatto, strict round-trip, binding con lo step
precedente e SHA-256 letterale dell'intero stdout. Per PR50 gli oracle test-only
indipendenti costruiscono Evidence Snapshot, FactSet e i digest di evidence, FactSet,
content ID e snapshot finale con `json.dumps`, `hashlib.sha256` e domain separation,
senza projection production. RuleResult e aggregate non sono costruiti nello smoke
con `evaluate_rule` o `aggregate_results`: la loro coerenza è imposta dal validator
autonomo dello snapshot e l'intero payload è fissato dal golden stdout.

Lo smoke avvia con `-S` l'interprete verificato che esegue pytest: la `.venv` locale
su Windows oppure l'interprete predisposto da `actions/setup-python` nel runner CI.
Il test acquisisce `sys.executable` prima della sanitizzazione; `repository_root` è
derivata da `Path(__file__)`, indipendentemente dall'interprete selezionato. Copia in
una directory temporanea soltanto `app` e le dipendenze Python indispensabili e usa
un bootstrap temporaneo che, prima di `runpy`, sostituisce l'identità osservabile di
executable, base executable, prefix e base prefix con valori sintetici sotto la root
controllata. Sys.path, argv, orig_argv, cwd, environment, PATH, PYTHONPATH e
`__file__` sono verificati come privi della root repository; anche
`LD_LIBRARY_PATH`, quando presente, è conservato soltanto dopo un filtro
segment-by-segment che esclude riferimenti alla repository. Il Rule Pack operativo
resta assente.

La CLI esercita inoltre evidence osservata dopo `as_of`, evidence verificata dopo
`as_of` e il limite esatto di entrambi i timestamp. I primi due sono outcome di
dominio completati con exclusion e completeness coerenti; il limite esatto è
ammesso. Ogni scenario usa una sola chiamata boundary, una write e una flush.

## Conseguenze e scope

Lo snapshot incorpora pack, evidence, FactSet, esclusioni, risultati e aggregato e
può essere validato senza filesystem, registry corrente o Rule Pack operativo.
Organization e Project restano a PR51, eligibility orchestration a PR52 e dossier a
PR53. PR50 non introduce persistenza, API, frontend, auth, tenant, agenti, LLM,
retrieval, scoring economico, ranking, Optimization Engine o workflow pratica.
