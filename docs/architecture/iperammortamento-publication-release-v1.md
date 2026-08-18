# Iperammortamento governed publication release v1

## Boundary

Il boundary puro è `build_iperammortamento_publication_release`. Riceve un
`IperammortamentoPublicationApprovalOutcomeV1` già deserializzato e i sei input
deliberati della CLI. Non accetta path e non osserva Rule Pack, rete, database,
clock, environment o storage.

```text
PR46 approval outcome
|-- runner_envelope.candidate ---------------------|
|-- runner_envelope.test_report -------------------|
|-- packet.readiness...evaluation.policy ----------|--> core (una volta)
|-- packet.readiness...evaluation -----------------|
`-- approval_governance_outcome.approval_record ---|
```

Evidence e human attestation non vengono ricostruite: restano incorporate sia
nell'outcome PR46 sia nell'approval record e sono validate transitivamente dai
modelli e dai binding PR46.

## Pre-core

L'ordine fail-closed è:

1. exact type e strict round-trip dell'outcome PR46;
2. validazione transitiva PR43-PR46;
3. forma degli anchor e metadata release;
4. confronto constant-time dell'outcome SHA;
5. record `COMPLETED` senza finding;
6. confronto constant-time dell'approval-record SHA;
7. ordine causale `recorded_at <= released_at`;
8. estrazione dei cinque artifact autorizzati;
9. singola chiamata al core.

Il round-trip valuta il contenuto, non la provenienza storica. Un
`model_construct` non normalizzato o con nested non validati fallisce; uno già
byte-equivalente, normalizzato e hash-coerente non è distinguibile in modo robusto
da un'istanza validata e non introduce un bypass.

Qualunque failure pre-core produce zero chiamate. Le eccezioni ordinarie del core
sono sanitizzate e non causano retry; `KeyboardInterrupt` e `SystemExit` propagano.

## Post-core

L'outcome restituito attraversa exact-type check, round-trip strict ed uguaglianza
strutturale. Soltanto il ramo `RELEASED` di un input `APPROVED` può proseguire e
deve rispettare:

- metadata chiusi e timestamp richiesto;
- binding a candidate, report, policy, evaluation e approval record;
- identità `IT.NAT.IPERAMM2026@0.3.0` e `LEGAL_BASELINE_2026-07-20`;
- governance `SINGLE_ACCOUNTABLE_PUBLISHER/HUMAN_CONFIRMED/APPROVED`;
- 17 candidate rule, transition ed entry con chiavi identiche e ordinate;
- promozione field-preserving salvo lifecycle e binding;
- source, draft semantic e interpretation binding per entry;
- transition metadata identici alla release;
- validazione finale di lifecycle e cataloghi non-digest.

Le dieci guard digest misura-specifiche sono esclusivamente cross-boundary: due
anchor PR46, sei binding release verso PR46 e due binding entry verso il candidate
snapshot. Tutte attraversano guard nominate e `hmac.compare_digest`; ciascuna è
raggiungibile con una mutation Pydantic-valid e internamente ricalcolata.

Il strict round-trip delega ai modelli generici il ricalcolo di
`executable_rule_sha256`, `release_sha256`, `executable_catalog_sha256` ed
`executable_rule_pack_sha256`. Il validator `RulePackReleaseV1` correla inoltre
l'approval-record SHA di tutte le transition a quello della release. Questi
invarianti non sono duplicati come guard PR47 perché un oggetto Pydantic-valid non
può presentarne il mismatch; resta autorevole il confronto cross-boundary fra
release e approval record PR46.

## Matrice PR47

| Input PR46 | Output core | Output CLI | Exit |
|---|---|---|---:|
| APPROVED | RELEASED valido | RELEASED + 17/17 artifact | 0 |
| APPROVED | NOT_RELEASED/BLOCKED | stdout vuoto, stderr statico | 2 |
| NOT_APPROVED | BLOCKED canonico `APPROVAL_RECORD_REPLAY_MISMATCH` | BLOCKED canonico | 2 |
| NOT_APPROVED | NOT_RELEASED o altro BLOCKED | stdout vuoto, stderr statico | 2 |
| NOT_APPROVED | RELEASED/artifact | stdout vuoto, stderr statico | 2 |
| input/anchor/metadata invalido | core non chiamato, stdout vuoto | stderr statico | 1 |

Il BLOCKED canonico contiene esattamente un finding, nessuna violation e nessun
artifact. Una semantica NOT_APPROVED diversa richiede un aggiornamento deliberato
del contratto e dell'ADR.

## CLI

```text
python -m app.rule_packs.iperammortamento_publication_release_cli \
  --presented-approval-outcome-sha256 SHA256 \
  --expected-approval-record-sha256 SHA256 \
  --release-id IT.NAT.IPERAMM2026.0.3.0.RELEASE.001 \
  --released-at YYYY-MM-DDTHH:MM:SSZ \
  --released-by YEPA_RESEARCH_GIANLUCA_LAMMINO \
  --decision-record-id IT.NAT.IPERAMM2026.0.3.0.PUBLICATION-RELEASE-DECISION.001
```

Lo stdin è l'intero JSON PR46. Gli SHA attesi provengono da un canale indipendente
e non sono copiati automaticamente dal payload. Gli helper di test li richiedono
senza default e ogni call site dichiara la coppia prevista. Nello smoke, outcome
SHA e approval-record SHA sono colonne esplicite della truth table insieme a
decisioni ed exit PR46/PR47: non vengono calcolati, cercati o selezionati dalla
riga prodotta. Un oracle test-only indipendente, basato su `hashlib.sha256`, copre
release, catalogo ed executable pack.

| Risorsa | Nominale | Limite inclusivo |
|---|---:|---:|
| stdin | 1.154.797 byte | 2.097.152 byte |
| profondità | 15 | 24 |
| nodi | 38.911 | 50.000 |
| stdout RELEASED | 46.934 byte | 1.048.576 byte |
| argv | 12 token | 12 token |

Il pre-scan argv accetta soltanto i sei flag esatti, una volta ciascuno, nelle
forme `--flag value` e `--flag=value`. Duplicati, abbreviazioni, unknown,
positional, valori mancanti e token vuoti sono respinti prima di argparse.

La serializzazione è UTF-8, compatta, a chiavi ordinate e con newline finale. Una
write e una flush costituiscono il solo boundary di output. Short-write non causa
retry. `KeyboardInterrupt` e `SystemExit` propagano. Lo stream non è transazionale:
un prefisso già accettato da un writer ostile non può essere ritirato.

## Separazione

L'output non è una registry entry e non rende il pack attivo. Registry, intervallo
di attivazione, provider server-controlled, runtime, API, dossier e deployment
restano fasi distinte. Nessun artifact reale viene custodito nel repository.
