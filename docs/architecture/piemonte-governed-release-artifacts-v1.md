# Piemonte Governed Release Artifacts v1

## Boundary operativo

La CLI produttiva è:

```text
python -m afos_api.rule_packs.piemonte_publication_release_cli \
  --approval-dir ABSOLUTE_APPROVAL_DIRECTORY \
  --pack-root ABSOLUTE_RULE_PACK_DIRECTORY \
  --release-id RELEASE_ID \
  --released-at UTC_TIMESTAMP \
  --released-by ACTOR_ID \
  --decision-record-id DECISION_RECORD_ID
```

Tutti gli argomenti sono obbligatori e non hanno default operativi. I tre
identificatori sono chiusi sui valori deliberati in ADR-025. `released_at` accetta
solo `YYYY-MM-DDTHH:MM:SSZ` e deve essere uguale o successivo a `recorded_at`.

## Filesystem boundary

La directory approval contiene esattamente `00`–`10` e `SHA256SUMS.txt`. Prima
dell'iterazione viene verificata la lunghezza massima del catalogo. Nomi extra,
mancanti, alternativi o duplicati case-insensitive sono rifiutati. Directory, file e
antenati non possono essere symlink, junction o reparse point.

Ogni file viene aperto una sola volta con `os.open` read-only e binary,
`O_CLOEXEC`/`O_NOFOLLOW` quando disponibili. `lstat` pre-open, `fstat` del descriptor
e `lstat` post-open devono conservare `st_dev`/`st_ino`; sono ammessi solo file
regular con un solo hard link. Dimensione, mtime e ctime del descriptor devono restare
stabili durante la lettura. La lettura usa `os.read` bounded e chiude sempre il
descriptor. Oltre ai limiti per-file, l'intera directory approval è limitata a 4 MiB;
il limite residuo viene applicato prima di leggere il file successivo. L'identità della
directory viene verificata prima e dopo lettura e replay.

Il checksum manifest è ASCII ristretto, contiene undici righe ordinate con nomi
esatti e digest lowercase, e non include se stesso. Sono riconosciute esplicitamente
solo terminazioni LF e CRLF; separatore GNU alternativo, binary marker, whitespace e
path non canonici sono rifiutati. Il confronto dei digest usa constant-time compare.

## Parsing e replay

Ogni JSON usa UTF-8 strict, vieta BOM, duplicate key a ogni profondità, valori non
finiti, trailing e documenti concatenati. Lo schema è discriminato prima di Pydantic.
Seguono strict validation, exact type, `extra=forbid`, round-trip JSON e confronto
esatto col payload, senza conversioni fra v0 e v1.

Il replay è:

```text
Rule Pack -> 00 upstream envelope
00 -> 06 final review packet
06 -> 07 automated evidence
06 + 07 -> 08 rendering
06 + 07 -> 09 human attestation
00 + 06 + 07 + 09 -> 10 approval outcome
10.ApprovalRecordV1 -> RulePackReleaseV1 + ExecutableRulePackV1
```

Le proiezioni `01`–`05` devono coincidere esattamente con `00`. Il Markdown `08` è
solo un rendering derivato: è ammessa esclusivamente la normalizzazione CRLF→LF, non
viene mai usato come fonte della decisione.

Il Rule Pack deve conservare identità `IT.PIE.VDPMI2026` `0.2.1`, measure version
`V7_17.07.2026`, dodici interpretazioni `APPROVED`, dodici regole, 49/49 test,
readiness, manifest digest, semantic digest e byte-tree golden. L'envelope ricostruito
deve coincidere esattamente con quello persistito.

## Release outcome

La CLI invoca `build_publication_release_v1` una sola volta, dopo ogni preflight.
L'output effettivo è `PublicationReleaseOutcomeV1`:

- `RELEASED`: release e executable pack completi, nessun finding o violation, exit 0;
- `NOT_RELEASED` o `BLOCKED` restituiti dal boundary: outcome serializzato, exit 2;
- errori filesystem, parsing, replay o serializzazione: stdout vuoto, errore statico,
  exit 1.

Lo stdout è JSON UTF-8 compatto, canonico, deterministico, massimo 1 MiB e viene
scritto con una singola operazione binaria dopo serializzazione e rivalidazione
complete. La CLI non scrive artifact persistenti.

## Separazione dal registry

Le transizioni `DRAFT/UNVALIDATED → APPROVED/VALIDATED` sono annidate nella release e
condividono release ID, timestamp, actor, decision record e approval hash. Active
interval, registry status, registry entry, snapshot, provider e selezione tenant sono
fuori perimetro.
