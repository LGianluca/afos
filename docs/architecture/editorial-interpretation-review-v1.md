# Editorial Interpretation Review v1

## Boundary

Il contratto registra una review editoriale riproducibile di interpretazioni DRAFT,
indipendentemente da regole e test vector:

```python
build_editorial_interpretation_review_packet(
    draft_validation,
    documents,
    *,
    packet_id,
    prepared_at,
    prepared_by,
) -> EditorialInterpretationReviewPacketV1
```

```python
build_editorial_interpretation_review_record_set(
    packet,
    decisions,
    *,
    record_set_id,
    recorded_at,
    recorded_by,
) -> EditorialInterpretationReviewRecordSetV1
```

I core ricevono solo input espliciti. Eseguono exact-type check, round-trip JSON e
rivalidazione completa senza filesystem, clock, environment, random, rete, database o
side effect.

## Packet e snapshot

Il builder rivalida il `DraftRulePackValidation`, tutti i documenti dichiarati e i
relativi source hash. Riparsa il manifest e ricalcola manifest semantic SHA-256 e pack
semantic SHA-256. Il catalogo può contenere solo `manifest.yaml`: regole e test vector
non sono prerequisiti della review.

Il packet ordina fonti per `(source_id, source_version)` e interpretazioni per
`(interpretation_id, interpretation_version)`. Ogni snapshot contiene:

- identità e versione dell'interpretazione;
- lifecycle esattamente `DRAFT`;
- autore, titolo e rationale;
- source reference ordinate per ID, versione e locator;
- interpretation snapshot SHA-256.

Non contiene rule ID, rule version o rule semantic hash. Il catalogo delle fonti
contiene source ID, source version e content SHA-256. Il source digest non è duplicato
nello snapshot: viene risolto tramite la chiave della source reference e resta coperto
dal packet SHA-256.

## Decisioni

Una decisione lega packet ID/hash e interpretation ID/version/snapshot hash. Richiede:

- `reviewer_actor_kind`: `HUMAN` o `AUTOMATED_SYSTEM`;
- reviewer ID distinto dall'autore;
- platform e model ID entrambi presenti solo per `AUTOMATED_SYSTEM`;
- timestamp UTC canonico esplicito;
- outcome `APPROVED`, `CHANGES_REQUESTED` o `REJECTED`;
- rationale non vuoto, massimo 4.000 caratteri;
- decision SHA-256.

Source version, locator, titolo, rationale, measure version e metadata descrittivi del
reviewer devono essere Unicode NFC, non blank e privi di caratteri
control/format/surrogate.

`APPROVED` vale esclusivamente per lo snapshot esatto. `CHANGES_REQUESTED` non può essere
riutilizzato per una versione aggiornata: il nuovo testo/versione richiede un nuovo
packet e una nuova decisione. `REJECTED` blocca lo snapshot ma resta un record valido.

## Record set

Il record set è prodotto soltanto quando il catalogo copre tutti e soli gli snapshot,
una volta ciascuno. Le decisioni sono ordinate deterministicamente; packet, snapshot,
reviewer independence e causalità dei timestamp vengono rivalidati. I conteggi
`approved_count`, `changes_requested_count` e `rejected_count` sono ricalcolati.

Un catalogo misto produce `COMPLETED`. Cataloghi mancanti, duplicati, inattesi o con
binding divergente non producono alcun record set.

## CLI

Gli adapter sono separati:

```text
python -m app.rule_packs.editorial_interpretation_review_packet_cli ...
python -m app.rule_packs.editorial_interpretation_review_record_set_cli ...
```

Il primo richiede una root assoluta e metadata espliciti. Il secondo richiede path
assoluti per packet e decision input. Il decision input ha forma esatta:

```json
{"decisions": []}
```

Gli argv sono liste built-in di forma esatta: otto token per il packet e dieci per il
record set, massimo 1.024 caratteri per token, con flag unici e nessun positional. I path
devono essere assoluti e già canonici. Symlink, junction/reparse point e, per gli input
JSON, hard link sono rifiutati. Identità, dimensione e timestamp dei file sono verificati
sullo stesso handle e nuovamente sulla path dopo la lettura.

I JSON sono UTF-8 strict. Ogni file è limitato a 1 MiB, la somma di packet e decision
input a 1.536 KiB, la profondità a 64 e i nodi a 50.000. Sono rifiutati BOM, duplicate
key, `NaN`, infinity, overflow, trailing content, file non regolari e cambiamenti durante
la lettura. L'output è canonical JSON UTF-8, massimo 1 MiB, emesso con una sola write
binaria. Short write, `write=None` ed eccezioni di trasporto producono exit `1` senza
aggiungere diagnostica a un possibile prefisso stdout.

Exit code:

- `0`: artifact completo e valido;
- `1`: argomenti, filesystem, parsing, modello o serializzazione non validi;
- `2`: decision catalog valido come JSON ma semanticamente non producibile.

Gli errori usano stderr statico. Nessun artifact parziale viene esposto.

## Confini

`COMPLETED/APPROVED` non modifica il manifest e non significa approval, readiness,
release o registry activation. Il contratto non contiene application boundary,
autenticazione o firma. `TIME.001` resta DRAFT: la review reale richiede una fonte
ufficiale versionata per l'articolo 109 TUIR oppure una restrizione formalmente
deliberata dell'interpretazione.
