# Piemonte Editorial Review Records v0

> Questi record editoriali, incluso il set `.002`, restano invariati. Non sono
> attestazioni umane governed; i riferimenti ai due ruoli riguardano solo il
> successivo contratto approval legacy v0.

## Scopo

Il boundary registra in modo deterministico la revisione editoriale delle dodici
interpretazioni del Rule Pack `IT.PIE.VDPMI2026` `0.2.0`. La revisione editoriale è un
gate precedente a candidate, test runner, publication policy, attestazioni umane finali,
approval e release.

Il workflow non modifica il manifest, non applica lifecycle transition e non crea
candidate, release o artifact runtime. Un record set `COMPLETED` certifica soltanto che
sono state acquisite dodici decisioni strutturalmente affidabili e cross-bound al packet.
Può contenere decisioni `REJECT`.

## Boundary pubblici

```python
build_piemonte_editorial_review_packet(
    draft_validation,
    documents,
    *,
    packet_id,
    prepared_at,
    prepared_by,
) -> EditorialReviewPacketOutcome
```

```python
evaluate_piemonte_editorial_review(
    packet,
    decisions,
    *,
    record_set_id,
    recorded_at,
    recorded_by,
) -> EditorialReviewRecordSetOutcome
```

Entrambi sono puri rispetto agli input: non leggono filesystem, rete, database, clock,
random o environment e non producono side effect. Il caricamento filesystem appartiene
esclusivamente alla CLI.

## Packet

Il packet reale richiede il `DraftRulePackValidation` pubblico e la tuple built-in dei
25 documenti dichiarati. Tipo e cardinalità sono verificati prima di serializzare o
ispezionare gli elementi. Il draft attraversa un round-trip JSON separato.

Il workflow ripete il cross-binding fra:

- identità di pack e misura;
- byte, source SHA-256 e artifact digest di manifest, regole e suite;
- manifest riparsato e manifest del validation report;
- manifest semantic SHA-256 e draft pack semantic SHA-256;
- dichiarazioni delle regole, documenti riparsati e compiled rule;
- dodici interpretazioni DRAFT e dodici regole collegate uno-a-uno;
- source reference e catalogo delle fonti normative.

Il modello del packet applica autonomamente lo scope chiuso Piemonte: richiede
`manifest.yaml`, le dodici path `rules/SUBJ-001.yaml` … `SUBJ-012.yaml` e le dodici
path `tests/SUBJ-001.yaml` … `SUBJ-012.yaml`. Manifest source hash, identità e versione
delle interpretazioni, identità e versione delle regole, suffissi numerici e semantic
hash delle compiled rule devono coincidere reciprocamente. Manifest e regole richiedono
semantic hash; le suite mantengono `semantic_sha256: null`, coerentemente con il draft
artifact catalog che non ne valuta il contenuto.

Ogni snapshot contiene titolo e rationale necessari alla revisione, ma non PDF o
contenuti documentali integrali. Path assoluti e dati cliente non sono ammessi.

## Decisioni e record set

Ogni `EditorialReviewDecisionV0` lega packet e snapshot tramite identità e digest. Il
reviewer deve differire dall'autore. Sono richiesti decisione `APPROVE` o `REJECT`, UTC
canonico, decision record ID univoco e un eventuale `rationale_reference_id` bounded;
non è previsto testo libero.

L'input deve essere una tuple built-in di esattamente dodici decisioni. Dopo exact-type
check, ciascuna decisione attraversa un round-trip JSON separato. Il record set ordina
le decisioni per identità dell'interpretazione, ricalcola `approve_count`, `reject_count`
e `all_approved` e verifica che i timestamp siano compresi fra preparazione e
registrazione.

Un singolo reviewer può revisionare tutte le interpretazioni, purché sia diverso
dall'autore. `COMPLETED` significa catalogo completo e coerente; non significa che tutte
le decisioni siano `APPROVE`. `BLOCKED` non espone packet o record set parziali e contiene
soltanto finding statiche.

## Hash

I quattro artifact usano canonical JSON AFOS e SHA-256 domain-separated:

```text
afos.sha256/v0 / editorial-review-interpretation-snapshot
afos.sha256/v0 / editorial-review-packet
afos.sha256/v0 / editorial-review-decision
afos.sha256/v0 / editorial-review-record-set
```

Le proiezioni sono esplicite e ogni modello confronta il digest con
`hmac.compare_digest`. Il record set incorpora il packet completo e tutte le decisioni,
permettendo la rivalidazione autonoma di binding, indipendenza e conteggi.

## CLI

La CLI è stdout-only:

```text
python -m afos_api.rule_packs.piemonte_editorial_review_cli packet ...
python -m afos_api.rule_packs.piemonte_editorial_review_cli record-set ...
```

La modalità `packet` richiede pack root, packet ID, timestamp e actor espliciti. La
modalità `record-set` legge da stdin un JSON UTF-8 bounded con chiavi esatte `packet` e
`decisions` e richiede i metadata del record set. Nessun file viene scritto.

La lettura continua fino a EOF anche quando lo stream restituisce chunk parziali. Sono
rifiutati BOM, UTF-8 invalido, duplicate key a qualsiasi profondità, `NaN`, infinity,
overflow float non finiti, JSON troncato o seguito da un secondo valore e payload oltre
il limite. Un errore di parsing produce exit `1`, stdout vuoto e stderr statico.

Exit code:

- `0`: outcome `COMPLETED`;
- `2`: outcome `BLOCKED` valido;
- `1`: errore CLI o input non deserializzabile, con stderr statico.

## Handoff controllato

Il packet operativo `.002` e il record set `.002` con dodici `APPROVE` sono stati
autorizzati e applicati dal boundary descritto in ADR-021. Il manifest risultante è
`0.2.1`; le versioni delle interpretazioni revisionate restano quelle del packet.

Il primo packet esterno resta inutilizzabile per corruzione della codifica. Le decisioni
collegate a quel packet non sono importate e i suoi hash non sono riutilizzati.

L'applicazione al manifest è esplicita, atomica e separata. Dopo di essa sono rieseguite
draft validation e Piemonte Publication Readiness. Le successive attestazioni
`MEASURE_OWNER` e `INDEPENDENT_REVIEWER`, approval e release restano boundary distinti.

## Limite di autenticità e trust anchor

Gli hash garantiscono integrità, determinismo e binding fra i campi; non autenticano il
reviewer e non dimostrano il controllo di una identità o di una chiave. Un attaccante che
sostituisca simultaneamente packet e decisioni e ricalcoli tutti gli hash coerentemente
non è rilevabile usando soltanto questi artifact.

Il boundary di applicazione rivalida il record set contro draft e documenti
server-controlled e verifica nuovamente ogni binding. L'identità reale del reviewer
resta autorizzata tramite un trust anchor umano esterno al record.
`COMPLETED` non equivale ad autenticazione, approval o applicazione al manifest.
