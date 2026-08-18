# Iperammortamento governed publication approval v1

## Scopo

PR46 registra la decisione governata sul packet PR45 esatto di
`IT.NAT.IPERAMM2026@0.3.0`. Non pubblica, non rilascia, non aggiorna registry o
runtime, non produce dossier e non persiste artifact.

La sequenza e':

```text
packet PR45 + runner envelope PR43
  + automated evidence esterna + human attestation esterna
  -> ApprovalRecordV1
  -> IperammortamentoPublicationApprovalOutcomeV1
```

Evidence e attestazione sono ricevute complete. Il boundary non le costruisce e non
afferma che actor ID o SHA dimostrino una review reale, l'identita' di una persona o
una firma elettronica.

## Input serialized-first

La CLI riceve un solo `IperammortamentoPublicationApprovalInputV1` con esattamente:

- `packet`;
- `runner_envelope`;
- `automated_review_evidence`;
- `human_attestation`.

Il runner envelope e' necessario per fornire al core generico candidate e report
autentici. PR45 incorpora PR44 ma, intenzionalmente, non conserva questi due artifact
completi. PR46 non ricostruisce candidate, report o readiness e non invoca runner o
policy al di fuori dell'unico replay interno al core approval generico.

Gli argomenti CLI obbligatori sono packet SHA presentato, SHA attesi di evidence e
attestation, decisione attesa, system ID, model ID e metadata del record. Non esistono
default, clock, UUID, environment o path.

## Rivalidazione e binding

`validate_iperammortamento_final_review_packet` accetta soltanto il tipo PR45 esatto,
esegue strict round-trip, invoca una volta il validator pubblico PR44 e confronta
individualmente i sette fingerprint e il packet SHA con i golden. Il solo packet
ammesso ha SHA-256:

```text
551cf91c952f33524e80bd7e46e39b17b90c3cab17f236bcd51e991c5134d9b4
```

Il runner envelope attraversa il validator pubblico PR43. Run ID proviene da PR44;
`executed_at` e `executed_by`, non presenti in PR44, provengono dal report ricevuto ma
sono vincolati dal report SHA golden del packet. Candidate ID, report SHA, pack e
misura vengono poi confrontati col packet. Candidate SHA, artifact set ed execution
vector non sono confrontati una seconda volta: i validator pubblici PR43 e PR45 li
hanno gia' ancorati individualmente agli stessi golden.

L'evidence deve avere reviewer `YEPA_RESEARCH_LLM_REVIEWER`, actor
`AUTOMATED_SYSTEM`, system/model uguali agli anchor CLI, model ID presente, binding
packet completo e binding candidate/report/policy/evaluation esatto. Finding e digest
sono rivalidati dal modello generico strict.

La decisione dell'evidence e' l'unico segnale machine-authoritative. Il testo dei
finding e' un contenuto esterno opaco: PR46 ne verifica struttura, ordinamento e
integrita', ma non interpreta contenuto, polarita' o sentiment. Un evidence `REJECT`
deve contenere almeno un finding; `APPROVE` puo' avere finding vuoti o informativi.
Un `REJECT` senza finding e' bloccato prima del core con
`AUTOMATED_EVIDENCE_FINDINGS_INVALID` e zero chiamate governance.

L'attestazione deve avere actor `YEPA_RESEARCH_GIANLUCA_LAMMINO`, kind `HUMAN`, ruolo
`ACCOUNTABLE_PUBLISHER`, binding upstream esatto e binding all'evidence ricevuta.
`HumanApprovalAttestationV0` non contiene campi packet diretti: il legame e'
transitivo tramite evidence ID/SHA, oltre al packet top-level dell'outcome PR46.

## Decisione e core generico

`evaluate_approval_governance` viene chiamato esattamente una volta per ogni decisione
valida, con profilo `SINGLE_ACCOUNTABLE_PUBLISHER` e assurance `HUMAN_CONFIRMED`.
L'outcome restituito e' non fidato: attraversa strict round-trip e il record viene
confrontato con metadata, binding, evidence, attestation, profilo, assurance, decisione
e status attesi.

- evidence `APPROVE` + human `APPROVE` produce `COMPLETED / APPROVED`;
- human `REJECT`, con evidence `APPROVE` o `REJECT`, produce
  `COMPLETED / NOT_APPROVED`;
- evidence `REJECT` + human `APPROVE` viene bloccato prima del core.

Nel percorso `APPROVE`, PR46 aggiunge al record generico il packet ID/SHA e rivalida il
record pubblico packet-bound. Nel percorso `REJECT`, il record resta genericamente
senza binding packet top-level; il packet completo resta top-level nell'envelope PR46.
Un record `NOT_APPROVED` non e' utilizzabile dal release replay PR47.

L'ordine temporale e':

```text
PR44 evaluated_at <= PR45 prepared_at <= evidence generated_at
<= attestation attested_at <= record recorded_at
```

L'uguaglianza e' ammessa: ciascun artifact rappresenta una fase non precedente alla
fase antecedente e i contratti esistenti non richiedono granularita' sub-secondo.

## Outcome e fingerprint

`IperammortamentoPublicationApprovalOutcomeV1` conserva packet, runner envelope,
evidence, attestation, decisione e `ApprovalGovernanceOutcome`. Non contiene stati di
publication, release, activation, registry, runtime o dossier.

Il digest usa hash contract `afos.sha256/v0`, artifact type
`iperammortamento-publication-approval-outcome`, schema
`afos.iperammortamento-publication-approval-outcome/v1` e tutti i campi contrattuali
tranne `outcome_sha256`. I confronti autorevoli usano `hmac.compare_digest`.

## Guard-map e confronti constant-time

I campi ordinari vengono confrontati esplicitamente per nome. Modelli o collezioni che
contengono digest non vengono mai confrontati con uguaglianza strutturale. Ogni SHA-256
autorevole usa invece un call site nominato con fase, digest kind, operando `actual`,
operando `expected` e reason code osservabili.

| Fase | Guard | Reason code |
|---|---|---|
| `packet_binding` | packet presentato contro packet validato | `PACKET_FINGERPRINT_MISMATCH` |
| `upstream_binding` | report del runner contro packet | `UPSTREAM_BINDING_MISMATCH` |
| `evidence_packet_binding` | packet SHA dell'evidence | `AUTOMATED_EVIDENCE_PACKET_MISMATCH` |
| `evidence_artifact_binding` | candidate, report, policy, evaluation dell'evidence | `UPSTREAM_BINDING_MISMATCH` |
| `evidence_expected` | evidence SHA atteso | `AUTOMATED_EVIDENCE_FINGERPRINT_MISMATCH` |
| `human_artifact_binding` | candidate, report, policy, evaluation dell'attestation | `HUMAN_ATTESTATION_PACKET_MISMATCH` |
| `human_evidence_binding` | evidence SHA attestato | `HUMAN_ATTESTATION_EVIDENCE_MISMATCH` |
| `human_expected` | attestation SHA atteso | `HUMAN_ATTESTATION_FINGERPRINT_MISMATCH` |
| `record_artifact_binding` | quattro fingerprint del record | `APPROVAL_RECORD_INCOHERENT` / `APPROVAL_OUTCOME_BUILD_FAILED` |
| `record_evidence_binding` | evidence SHA nested contro evidence esterna | `APPROVAL_RECORD_INCOHERENT` / `APPROVAL_OUTCOME_BUILD_FAILED` |
| `record_human_binding` | attestation SHA nested contro attestation esterna | `APPROVAL_RECORD_INCOHERENT` / `APPROVAL_OUTCOME_BUILD_FAILED` |
| `record_packet_binding` | packet SHA del record APPROVED | `APPROVAL_OUTCOME_BUILD_FAILED` |
| `outcome_integrity` | contratto hash del modello outcome | `APPROVAL_OUTCOME_BUILD_FAILED` |
| `input_wrapper` / `packet_validator` / `runner_validator` | exact type e strict round-trip | `INPUT_WRAPPER_INCOHERENT` / `PACKET_INCOHERENT` / `RUNNER_ENVELOPE_INCOHERENT` |
| `evidence_identity` / `evidence_findings` | identita' e requisito finding | `AUTOMATED_EVIDENCE_IDENTITY_MISMATCH` / `AUTOMATED_EVIDENCE_FINDINGS_INVALID` |
| `human_actor` / `decision_compatibility` | actor, ruolo e truth table | `HUMAN_ACTOR_MISMATCH` / `DECISION_MISMATCH` |
| `timestamp_order` / `record_metadata` | ordine temporale e metadata | `TIMESTAMP_ORDER_INVALID` / `RECORD_METADATA_INVALID` |
| `approval_core` / `record_validation` / `outcome_build` | core e output non fidati | `APPROVAL_GOVERNANCE_BLOCKED` / `APPROVAL_RECORD_INCOHERENT` / `APPROVAL_OUTCOME_BUILD_FAILED` |

La prima remediation aveva portato il grafo da 16 a 37 call site. La verifica di
raggiungibilita' ne ha poi rimossi 15: undici post-core gia' garantiti dallo strict
round-trip generico e quattro pre-core gia' implicati dai validator pubblici PR43 e
PR45. Restano 22 call site statici: 21 binding runtime con una mutazione dati valida
dedicata e `outcome_integrity`, classificato separatamente come invariante del modello
outcome. Sul percorso nominale APPROVE il multiset e' di 62 chiamate. Il test statico
fissa le espressioni sorgente dei due operandi; i test dinamici osservano il comparatore
originale senza modificarne il risultato.

`ApprovalRecordV1` garantisce durante lo strict round-trip la coerenza del record SHA,
dell'evidence SHA e dell'attestation SHA rispetto al loro contenuto, oltre alle
correlazioni interne record/nested. Queste proprieta' hanno test model-invalid
separati e non sono conteggiate come guard runtime PR46.

I golden seguenti usano esclusivamente metadata sintetici di test
`AFOS_TEST_REVIEW_PIPELINE` e `synthetic-test-model`; non sono evidence reali:

```text
APPROVE:                  6236a979d2eda8910b22e63bb94688fa014e08f8020d90c67a344981b9b00442
REJECT/evidence APPROVE:  9870900fa804dc6bfb9781e9470580e6cdf5cab6ba48b93934cac22079826eb3
REJECT/evidence REJECT:   61a13c7ac5703716600019294d9ef5efd4980f6327e9819df4397dae4e5593f9
```

## CLI e limiti misurati

L'input autentico di test misura 1.150.556 byte, profondita' 15 e 38.831 nodi.
La CLI applica limiti inclusivi di 4 MiB, profondita' 32 e 50.000 nodi; l'output
nominale massimo misurato e' 1.154.798 byte contro un limite di 16 MiB.

Il parser usa UTF-8 strict, vieta BOM, duplicate key annidate, float, esponenti,
NaN/Infinity e interi oltre 100 cifre. L'output JSON canonico viene serializzato
integralmente, scritto con una sola write e una flush; short-write ed exception non
causano retry. Stderr e' statico e `KeyboardInterrupt`/`SystemExit` propagano.

Exit code `0` copre sia APPROVE sia REJECT completati, `2` i blocchi governance e `1`
input o trasporto non valido.

La prova subprocess costruisce una sola catena reale PR42 -> PR45 passando gli stdout
bytes direttamente allo stdin successivo. Da quella catena costruisce evidence e
attestation sintetiche ed esegue quattro processi PR46: APPROVE/APPROVE,
APPROVE/REJECT, REJECT/REJECT con finding e REJECT/APPROVE. PR46 opera in una cwd
isolata senza Rule Pack, con `PYTHONPATH` e `PYTHONDONTWRITEBYTECODE` controllati.
L'inventario completo path relativo + SHA-256 deve essere identico prima e dopo.
