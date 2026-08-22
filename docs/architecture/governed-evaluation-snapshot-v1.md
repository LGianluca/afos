# Governed Evaluation Snapshot v1

## Flusso

```text
IperammortamentoAuthorizedResolutionOutcomeV1 (RESOLVED)
  + GovernedEvidenceSnapshotV1
  + sette anchor esterni
  -> boundary Iperammortamento
  -> GovernedResolutionProofV1
  -> core generico, una volta
     -> evidence filtering e FactSet projection
     -> evaluate_rule, una volta per entry
     -> oracle semantico indipendente del RuleResult
     -> aggregate_results, una volta
     -> oracle aggregato strutturale indipendente
  -> GovernedEvaluationSnapshotV1
```

Nessun modulo production legge filesystem, environment, rete, database, clock,
UUID, random o stato globale. Soltanto la CLI usa gli stream standard.

## Firme pubbliche

```python
def evaluate_governed_resolved_pack(
    resolution_proof: GovernedResolutionProofV1,
    evidence_snapshot: GovernedEvidenceSnapshotV1,
) -> GovernedEvaluationOutcomeV1
```

```python
def project_governed_evidence(
    evidence_snapshot: GovernedEvidenceSnapshotV1,
    *,
    as_of: datetime,
) -> tuple[FactSet, tuple[ExcludedEvidenceV1, ...]]
```

```python
def evaluate_iperammortamento_governed_snapshot(
    value: IperammortamentoGovernedEvaluationInputV1,
    *,
    expected_activation_record_sha256: str,
    expected_activated_registry_sha256: str,
    expected_activated_registry_entry_sha256: str,
    expected_resolution_record_sha256: str,
    expected_release_sha256: str,
    expected_executable_catalog_sha256: str,
    expected_executable_rule_pack_sha256: str,
) -> IperammortamentoGovernedEvaluationOutcomeV1
```

Sono pubbliche anche le funzioni hash per evidence snapshot, content identity,
evaluated FactSet e final snapshot.

## Modelli

```text
GovernedEvidenceSnapshotV1
└── GovernedEvidenceItemV1[]
    ├── EvidenceFactAssertionV1
    ├── EvidenceSourceV1
    ├── EvidenceProvenanceV1
    └── EvidenceVerificationV1

GovernedEvaluationSnapshotV1
├── evaluation_id content-addressed
├── GovernedResolutionProofV1
│   ├── activation proof id/hash
│   ├── registry/entry identity e hash
│   ├── RulePackReleaseResolutionRecordV2
│   └── ExecutableRulePackV1 completo
├── GovernedEvaluationContextV1
├── GovernedEvidenceSnapshotV1 completo
├── FactSet completo e hash
├── ExcludedEvidenceV1[]
├── RuleResult[]
├── AggregateResult
├── legal_eligibility
├── EvidenceCompletenessV1
└── governed_evaluation_snapshot_sha256
```

Tutti i modelli sono strict, frozen, extra-forbid e revalidate-instances. Gli
evidence item sono normalizzati per `fact_path,evidence_id`; gli ID sono globalmente
unici. Facts e observations sono ordinati deterministicamente.

`GovernedEvaluationSnapshotV1` non tratta FactSet ed exclusions come payload
caller-owned. Durante ogni validazione ricostruisce entrambi mediante la projection
canonica dell'Evidence Snapshot incorporato all'istante autorevole e richiede
uguaglianza completa. Solo dopo questo binding verifica RuleResult, aggregate,
eligibility, completeness e snapshot hash. Una sostituzione coordinata e rihashata
di FactSet e outcome non può quindi cambiare la decisione conservando le evidence.

## Evidence semantics

Verification status:

- `VERIFIED`: richiede `verified_at` e può entrare nel FactSet;
- `PENDING`: esclusa con `VERIFICATION_PENDING`;
- `REJECTED`: esclusa con `VERIFICATION_REJECTED`.

Ulteriori esclusioni sono `EVIDENCE_NOT_YET_VALID`, `EVIDENCE_EXPIRED`,
`ASSERTION_NOT_YET_EFFECTIVE`, `ASSERTION_EXPIRED`,
`EVIDENCE_OBSERVED_AFTER_AS_OF` e `EVIDENCE_VERIFIED_AFTER_AS_OF`. Un item può
conservare più reason, sempre unici e ordinati. Intervalli di validità ed efficacia
sono half-open; `observed_at == as_of` e `verified_at == as_of` sono ammessi, mentre
il limite più un secondo è escluso. `VERIFIED` impone `observed_at <= verified_at`;
gli altri status vietano `verified_at`.

Qualification usa esclusivamente le policy e le coppie `source_type` più
`extraction_method` già definite dal Rule Engine. Nessun campo `qualified` è
persistito.

## Completeness

Ogni rule assessment conserva rule ID/versione, stato, reason ed evidence ID usati.
PASS e FAIL sono `COMPLETE`; unknown e conflict sono `INCOMPLETE`; temporal o
applicability not-applicable sono `NOT_REQUIRED`. L'overall è:

1. `INCOMPLETE` se almeno una regola è incomplete;
2. altrimenti `COMPLETE` se almeno una regola richiede evidence;
3. altrimenti `NOT_REQUIRED`.

Reason code evidence: `FACT_MISSING`, `VALUE_NULL`, `TYPE_MISMATCH`,
`EVIDENCE_NOT_QUALIFIED`, `EVIDENCE_CONFLICT`, gli otto reason di esclusione,
`RULE_NOT_APPLICABLE` e `RULE_OUTSIDE_EFFECTIVE_PERIOD`.

La completeness è un exact-match ricostruito da entry, RuleResult ed exclusions
autorevoli. Stato, reason, evidence ID, binding, ordine e cardinalità devono
coincidere; una causa è presente se e solo se deriva da questi input.

## Failure taxonomy e reachability

Core:

- input resolution/evidence incoerente: exact-type o strict round-trip fallito;
- limite: tuple evidence oltre il guard pre-validation;
- pack binding mismatch: proof e record/pack integri ma non corrispondenti;
- engine failure: eccezione ordinaria di evaluation o aggregation;
- rule result incoerente: tipo, round-trip o campi autorevoli ostili rispetto
  all'oracle indipendente costruito esclusivamente da Rule, FactSet e context;
- aggregate mismatch: aggregate ostile rispetto all'oracle indipendente;
- snapshot build failure: costruzione, hash o strict round-trip finale fallito.

Boundary:

- wrapper incoerente;
- anchor presentato invalido;
- resolution non `RESOLVED`;
- resolution integra ma non autorizzata dagli anchor deliberati;
- core exception;
- core `BLOCKED`;
- core outcome ostile o non legato agli input.

Ogni percorso è esercitato attraverso le funzioni pubbliche. Le eccezioni di
controllo propagano e ogni invocazione è priva di retry.

L'oracle semantico non richiama `evaluate_rule` né `aggregate_results`; verifica
direttamente tutti i campi nominativamente classificati, inclusi stato, reason,
observed, stage, identità rule/requirement, evidence binding e messaggio. Non usa la
projection hash/serialization del risultato ricevuto e fallisce chiuso per operatori
futuri. Gli snapshot ricostruiti e coerentemente rihashati sono sottoposti allo
stesso controllo autonomo. Tutti i digest autorevoli e tutte le copie del content ID
sono confrontati tramite `hmac.compare_digest`. Il guard-map statico dei cinque file
production associa ogni sito alla chiave stabile file/funzione/ordinale e classifica
phase, guard, digest kind, failure e conteggi. Un audit AST respinge confronti
ordinari `==`/`!=` sui digest autorevoli; il controllo dinamico attraversa API
pubbliche, osserva actual/expected e delega al comparatore originale.

## CLI e riproducibilità

La CLI accetta esattamente due chiavi stdin:

```json
{
  "authorized_resolution_outcome": {},
  "evidence_snapshot": {}
}
```

Vieta BOM, UTF-8 invalido, duplicate key, float/esponenti, costanti non finite,
trailing JSON, flag duplicati/sconosciuti e abbreviazioni. Prepara l'intero output
prima di una sola write e una sola flush; short-write e flush failure non sono
ritentati.

Il nominale usa 46.211/4.194.304 byte stdin e 75.230/4.194.304 byte stdout. Sono
testati valore esatto e `+1` per bytes, depth, nodi, cifre intere, argv e token.

I golden letterali coprono evidence snapshot, evaluation ID, evaluated FactSet,
snapshot e stdout PR50. Le suite specifiche PR46-PR49 verificano autonomamente la
semantica upstream; lo smoke PR50 non ne replica gli oracle. Lo smoke subprocess
reale attraversa PR46, PR47, PR48, activation PR49, NOT_FOUND PR49, RESOLVED PR49 e
PR50 con soli handoff JSON. Per ogni stdout verifica return code, stderr vuoto,
singolo JSON canonico, SHA-256 integrale letterale, modello esatto, strict round-trip
e binding con lo step precedente.

Per PR50 il FactSet atteso nasce direttamente dall'Evidence Snapshot in codice
test-only; gli oracle hash indipendenti usano `json.dumps` e `hashlib.sha256`, senza
helper projection production. Lo smoke non usa `evaluate_rule` o `aggregate_results`
per costruire RuleResult o aggregate attesi: il validator autonomo verifica tutti i
RuleResult, aggregate, eligibility e completeness, mentre il golden SHA-256
dell'intero stdout fissa integralmente il payload. Evidence, FactSet, exclusions,
RuleResult, aggregate, completeness, identity e snapshot hash restano verificati.

Il processo usa l'interprete verificato dell'ambiente pytest corrente: la `.venv`
locale su Windows o l'interprete di `actions/setup-python` nel runner CI. Il test
acquisisce il `sys.executable` reale prima della sanitizzazione; `repository_root` è
derivata da `Path(__file__)`, indipendentemente dall'interprete selezionato. Il
bootstrap eseguito con `-S` usa l'interprete soltanto per creare il processo, poi
espone alla CLI un'identità executable e prefix sintetica sotto la root controllata.
Cwd isolata, `PYTHONPATH` controllato, copia temporanea di `app`, sole dipendenze
indispensabili e Rule Pack operativo assente completano il boundary: executable,
base executable, prefix, base prefix, sys.path, orig_argv, argv, cwd, environment,
`PYTHONPATH`, `PATH` e `__file__` sono controllati come privi della root repository.
`LD_LIBRARY_PATH`, quando presente, è conservato soltanto dopo un filtro
segment-by-segment che esclude riferimenti alla repository; l'identità
dell'interprete viene neutralizzata prima di eseguire le CLI. La CLI prova separatamente
observed/verified successivi ad `as_of` come
outcome completati con exit `0`, oltre al limite esatto ammesso, con una sola chiamata
boundary, una write, una flush e nessun retry.
