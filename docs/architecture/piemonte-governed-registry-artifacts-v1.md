# Piemonte Governed Registry Artifacts v1

## Interfaccia

```text
python -m app.rule_packs.piemonte_governed_registry_artifacts_cli \
  --approval-dir ABSOLUTE_PATH \
  --release-dir ABSOLUTE_PATH \
  --pack-root ABSOLUTE_PATH \
  --registry-entry-id EXPLICIT_ID \
  --registry-id EXPLICIT_ID \
  --activation-status ACTIVE|INACTIVE \
  --active-from YYYY-MM-DD \
  --active-to YYYY-MM-DD
```

Tutti gli input sono obbligatori, bounded e privi di default operativi. Le date sono
ISO canoniche. I cinque metadata deliberati sono entry ID, registry ID, activation
status, active-from e active-to. Non esistono tenant, scope, registration timestamp,
actor, activation decision record o minimum assurance nell'entry.

L'argv accetta soltanto otto coppie flag/valore con flag unici. Path UNC,
drive-relative, con `.`/`..`, alternate data stream, controllo, NUL o forma lessicale
non normalizzata sono rifiutati prima dell'accesso filesystem.

## Replay

```text
approval directory + SHA256SUMS
  -> restricted JSON e modelli strict
  -> Rule Pack source replay
  -> readiness, packet, evidence, Markdown, attestation, approval replay
release directory + SHA256SUMS
  -> ApprovalRecordV1 copy byte-preserving
  -> RulePackReleaseV1 + ExecutableRulePackV1 + outcome
  -> build_publication_release_v1 replay
  -> confronto modello e byte canonici
```

Il preflight richiede approval `COMPLETED/APPROVED`, profilo
`SINGLE_ACCOUNTABLE_PUBLISHER`, assurance `HUMAN_CONFIRMED`, release `RELEASED`, zero
finding/violation, dodici transition, dodici executable entry, cataloghi uguali,
hash interni validi e timestamp causali. Schema v0, artifact cross-versione,
`model_construct`, subclass o catene coerentemente ri-hashate ma diverse dal replay
sono rifiutati.

## Entry e snapshot

La CLI usa soltanto:

- `registry_entry_v1_record_sha256`;
- `RulePackReleaseRegistryEntryV1`;
- `registry_v1_record_sha256`;
- `RulePackReleaseRegistryV1`.

L'entry incorpora approval, release ed executable pack completi e lega tutte le
identità, versioni, digest e classificazioni governance. Il genesis contiene
esattamente una entry. L'ordinamento canonico è:

```text
(measure_id, measure_version, active_from, active_to, registry_entry_id)
```

L'intervallo è chiuso: `active_from <= as_of <= active_to`. `ACTIVE` è risolvibile
nell'intervallo con minimum assurance `HUMAN_CONFIRMED`; `INACTIVE` resta valido ma
produce `NOT_FOUND`. Nessuna assurance viene promossa.

## State machine operativa

| Exit | Stdout | Significato |
|---|---|---|
| `0` | snapshot v1 completo | preflight e costruzione completati |
| `1` | vuoto | argv, filesystem, parsing, schema, replay o serializzazione invalidi |
| `2` | vuoto | intervallo/decisione registry semanticamente non producibile |

Stderr contiene soltanto uno dei messaggi statici previsti. Path, payload, eccezioni
e input non attraversano il boundary.

## Boundary filesystem e limiti

- massimo 20 token argv e 1.024 caratteri per token/path;
- JSON massimo 1 MiB, Markdown 64 KiB, checksum 16 KiB;
- directory approval e release massimo 4 MiB ciascuna;
- stdout massimo 1 MiB;
- inventory esatta, inclusa unicità case-insensitive;
- file regular con `st_nlink == 1`;
- ancestor senza symlink, junction o reparse point;
- `lstat/fstat/lstat`, identità `st_dev/st_ino` e metadata contenuto stabili;
- `O_RDONLY`, binary, `O_CLOEXEC`/`O_NOFOLLOW` quando disponibili;
- lettura bounded solo con `os.read` e chiusura garantita;
- UTF-8 strict senza BOM, duplicate key, NaN/Infinity/overflow o trailing JSON;
- profondità JSON massima 100 e massimo 100.000 nodi prima di Pydantic;
- manifest LF/CRLF canonico e digest confrontati constant-time.

LF e CRLF non possono essere mescolati nello stesso manifest. I JSON persistiti
devono coincidere con la serializzazione canonica compatta a chiavi ordinate. È
accettata soltanto la terminazione canonica LF o il singolo CRLF finale già presente
negli artifact approval immutabili; una riscrittura semanticamente equivalente non
attraversa il replay byte-preserving.

Non avvengono scritture filesystem. Lo snapshot viene rivalidato con round-trip JSON,
serializzato compatto con chiavi ordinate e inviato in una sola scrittura binaria.
Il boundary richiede che `write()` restituisca esattamente il numero di byte; `None`,
short write ed eccezioni sono errori statici. Come per ogni stdout non
transazionale, un writer esterno che emette un prefisso prima di segnalare short
write non offre rollback portabile: la CLI non afferma atomicità byte-level contro
stream arbitrariamente ostili.

Identità e metadata di ogni file approval, release e Rule Pack vengono sigillati al
momento della singola lettura e ricontrollati, insieme all'inventory, immediatamente
prima dello stdout. Il controllo finale usa metadata e non riapre i contenuti.

## Compatibilità runtime

Lo stdout è direttamente accettato da
`load_governed_release_registry_json_file`. Il modello risultante è accettato da
`StaticGovernedRegistryProvider`, `resolve_executable_rule_pack_v1` e dalla
composition `create_app(governed_registry=...)` usata dall'API v2. Non esiste
fallback o conversione verso registry v0.

`create_configured_app` può ricevere il solo
`AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH`. In questo handoff v2-only invoca
esclusivamente il loader v1, costruisce il provider governed e lascia il router v1
esposto ma non operativo: una request v1 riceve il 503 statico prima del body. Se sono
configurati entrambi i path, ogni snapshot resta affidato esclusivamente alla propria
capability e l'invalidità di uno interrompe il bootstrap senza fallback.

Lo snapshot non costituisce deployment. L'adapter lo legge soltanto da un path
server-controlled predisposto separatamente e l'applicazione richiede un nuovo
bootstrap per osservare una sostituzione.
