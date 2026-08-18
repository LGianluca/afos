# ADR-039: governed publication release Iperammortamento

## Stato

Accepted.

## Contesto

PR46 produce un `IperammortamentoPublicationApprovalOutcomeV1` completo e
serialized-first. L'outcome incorpora packet PR45, envelope PR43, evidence,
attestation e `ApprovalRecordV1`; il packet incorpora readiness, policy ed
evaluation PR44. Rileggere il Rule Pack o rieseguire PR42-PR45 produrrebbe una
seconda osservazione non necessariamente identica alla catena approvata.

## Decisione

PR47 consuma esclusivamente l'outcome PR46 da stdin e usa senza ricostruzione:

- candidate e test report da `runner_envelope`;
- policy ed evaluation dal packet/readiness;
- approval record dal governance outcome.

Il boundary richiede due anchor deliberati e indipendenti dallo stdin:
`presented_approval_outcome_sha256` ed `expected_approval_record_sha256`. I
metadata sono chiusi su:

```text
release_id = IT.NAT.IPERAMM2026.0.3.0.RELEASE.001
released_by = YEPA_RESEARCH_GIANLUCA_LAMMINO
decision_record_id = IT.NAT.IPERAMM2026.0.3.0.PUBLICATION-RELEASE-DECISION.001
```

`released_at` è obbligatorio, UTC canonico e non anteriore a `recorded_at`.
Clock, UUID, random, environment e default impliciti non sono ammessi.

Dopo il preflight il boundary invoca esattamente una volta
`build_publication_release_v1`. Non esiste retry. L'output è non fidato: attraversa
exact-type check, strict JSON round-trip, state machine e verifiche
misura-specifiche prima dell'eventuale serializzazione.

La provenienza storica di un'istanza Pydantic non è un segnale di sicurezza. Un
`model_construct` con nested non validati o contenuto non normalizzato è respinto
dal round-trip e dai validator PR46. Un'istanza byte-equivalente, normalizzata e
hash-coerente non è distinguibile in modo robusto da un'istanza validata e non
costituisce un bypass d'integrità.

## Matrice decisionale

Una catena PR46 `APPROVED` accetta soltanto `RELEASED`, con release ed executable
pack presenti, violations e findings vuoti, 17 transition e 17 executable entry.
Transition ed entry sono ordinate, uniche e complete; la promozione è da
`DRAFT/UNVALIDATED` a `APPROVED/VALIDATED` con governance
`SINGLE_ACCOUNTABLE_PUBLISHER/HUMAN_CONFIRMED/APPROVED`.

Una catena `NOT_APPROVED` attraversa comunque una sola invocazione del core. Il
record non-approved non possiede packet binding top-level mentre l'evidence resta
packet-bound. L'unico esito attualmente ammesso è quindi `BLOCKED`, senza artifact
o violations e con un solo finding canonico
`APPROVAL_RECORD_REPLAY_MISMATCH`. Questo outcome viene emesso su stdout con exit
2. Una semantica futura diversa richiederà una modifica deliberata del contratto.

Per input `APPROVED`, `BLOCKED` e `NOT_RELEASED` sono incompatibili. Per input
`NOT_APPROVED`, qualsiasi `RELEASED`, `NOT_RELEASED`, finding differente o
aggiuntivo è incompatibile. Anche se Pydantic-valid, questi output vengono respinti
senza retry: stdout resta vuoto e la CLI esce 2 con stderr statico.

## Digest, reason code e cardinalità

PR47 possiede dieci guard SHA cross-boundary, tutte nominate e confrontate con
`hmac.compare_digest`:

- outcome PR46 e approval record contro i due anchor esterni;
- candidate, draft-pack semantic, test-report, policy, evaluation e approval
  record della release contro la catena PR46;
- source e draft-rule semantic di ogni entry contro il candidate snapshot.

Il strict round-trip dei modelli generici verifica invece l'integrità interna di
`executable_rule_sha256`, `release_sha256`, `executable_catalog_sha256` ed
`executable_rule_pack_sha256`. `RulePackReleaseV1` verifica inoltre che ogni
transition riporti l'approval-record SHA della release. PR47 non duplica questi
invarianti con guard misura-specifici: un mismatch non può raggiungerli su un
oggetto Pydantic-valid, mentre una sostituzione internamente coerente raggiunge il
binding cross-boundary autorevole. Ogni guard PR47 rimasta possiede quindi una
mutation Pydantic-valid dedicata, con tutti gli hash dipendenti ricalcolati.

Input, anchor o metadata invalidi producono zero chiamate. Ogni input valido,
incluse le due catene NOT_APPROVED, produce una sola chiamata. Eccezione, output
ostile o output incoerente non causano retry.

## CLI e trasporto

Il payload autentico misura 1.154.797 byte, profondità 15 e 38.911 nodi. L'output
nominale misura 46.934 byte. I limiti inclusivi sono:

- stdin 2 MiB;
- profondità JSON 24;
- 50.000 nodi;
- interi di 100 cifre;
- stdout 1 MiB;
- argv 12 token, ciascuno al massimo 1.024 caratteri.

Il parser usa UTF-8 strict e rifiuta BOM, duplicate key anche annidate,
float/esponenti, NaN/Infinity, interi oltre limite, trailing/concatenated JSON e
root non-object. Prima di argparse, un pre-scan bounded richiede i sei flag esatti
una sola volta, nelle forme separate o `--flag=value`, e rifiuta duplicati,
abbreviazioni, flag inattesi, positional, valori mancanti e token vuoti.

L'output viene serializzato integralmente e scritto con una write e una flush.
Short-write o eccezione non causano retry. Gli errori sono statici e non includono
path, payload, traceback o eccezioni. `KeyboardInterrupt` e `SystemExit` propagano
senza conversione e senza retry. Uno stream non è transazionale: un eventuale
prefisso accettato da un writer ostile non può essere ritirato.

## Golden sintetici

Con metadata sintetici PR42-PR46 e `released_at=2026-08-17T11:37:00Z`:

```text
approval outcome:   6236a979d2eda8910b22e63bb94688fa014e08f8020d90c67a344981b9b00442
approval record:    6fa8624f8cfabe62f098825ee9f7b1ea4de59199be88ba61500e85e0f6b63c79
release:            15b7b63359937c073721cb9e93a05d06a0c76da6d14fd95b936731218b1cf369
executable catalog: 547e9c2f1371332c10c3462b26034f661d996c54432ebf70711f334b63671158
executable pack:    049516478d4328fc93ce6740e986a9df0af86f9464bd02b6561655cc83f58dcf
```

Sono golden sintetici, non artifact reali. Gli helper di test richiedono entrambi
gli anchor senza default. Ogni call site li fornisce esplicitamente; lo smoke li
include direttamente nella truth table insieme a decisioni ed exit PR46/PR47 e
non li seleziona dall'outcome prodotto. Release, catalogo e pack sono ricalcolati
anche da un oracle test-only che esplicita le projection, canonicalizza con
`json.dumps` e usa direttamente `hashlib.sha256`, senza helper hash di produzione.

## Conseguenze e non-obiettivi

PR47 non legge filesystem operativo, non persiste artifact e non crea registry
entry o snapshot. `RELEASED` non equivale ad activation, deployment,
configurazione runtime, produzione dossier o invio esterno. Core e modelli
generici restano invariati.
