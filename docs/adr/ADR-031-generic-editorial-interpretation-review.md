# ADR-031 — Generic Editorial Interpretation Review v1

## Stato

Accepted

## Contesto

Il Rule Pack nazionale `IT.NAT.IPERAMM2026` contiene interpretazioni editoriali DRAFT
prima della modellazione delle regole. Il contratto
`afos.piemonte-editorial-review/v0` non può rappresentare questo caso: vincola il packet
al pack Piemonte, a dodici compiled rule, dodici suite e venticinque artifact. Quei
modelli, hash e golden sono già operativi e devono restare invariati.

La review editoriale precede candidate, publication readiness, approval, release e
registry. Non autentica un reviewer, non modifica il manifest e non attesta la
publication readiness.

## Decisione

Introduciamo tre artifact generici, strict, frozen, extra-forbid e hash-bound:

1. `afos.editorial-interpretation-review-packet/v1`;
2. `afos.editorial-interpretation-review-decision/v1`;
3. `afos.editorial-interpretation-review-record-set/v1`.

Lo snapshot dell'interpretazione è embedded nel packet. Non ha un proprio artifact
esterno né un quarto schema pubblico; il suo hash usa la versione schema del packet e il
domain `editorial-interpretation-snapshot`.

Tutti i digest usano `afos.sha256/v0` e canonical JSON AFOS con i domain:

- `editorial-interpretation-snapshot`;
- `editorial-interpretation-review-packet`;
- `editorial-interpretation-review-decision`;
- `editorial-interpretation-review-record-set`.

Il packet ha cardinalità dinamica, non contiene rule binding e ammette pack
manifest-only con zero regole e zero test vector. Conserva identità di pack e misura,
manifest source SHA-256, pack semantic SHA-256, catalogo delle fonti e snapshot DRAFT
ordinati.

Le decisioni sono `APPROVED`, `CHANGES_REQUESTED` o `REJECTED`. `APPROVED` accetta lo
snapshot esatto; `CHANGES_REQUESTED` richiede una futura versione
dell'interpretazione; `REJECTED` impedisce l'avanzamento dello snapshot. Un record set
`COMPLETED` richiede esattamente una decisione per ogni snapshot ma può contenere
qualunque combinazione dei tre outcome.

Il reviewer è `HUMAN` oppure `AUTOMATED_SYSTEM`. Entrambi richiedono un reviewer ID
diverso dall'autore e un timestamp esplicito. Un sistema automatizzato richiede anche
platform e model ID; per una persona entrambi devono essere null.

Il packet conserva source reference multiple. Non introduciamo una relazione strutturata
fra fonti: origine e modifica successiva restano rappresentate da source ID/version,
locator e rationale.

I builder sono puri rispetto agli input e non accedono a filesystem, rete, database,
environment, clock o random. Due adapter CLI separati gestiscono rispettivamente il
filesystem del Rule Pack e i file JSON di packet/decisioni. Entrambi sono stdout-only,
bounded e non scrivono artifact.

Gli argv ammettono soltanto gli otto token del packet o i dieci del record set, massimo
1.024 caratteri ciascuno. Ogni JSON è limitato a 1 MiB, la coppia di input a 1.536 KiB,
la profondità a 64, i nodi a 50.000 e stdout a 1 MiB. Path non canoniche, symlink,
junction/reparse point e hard link degli input JSON sono rifiutati. I testi liberi v1
devono essere Unicode NFC, non blank e privi di caratteri control/format/surrogate.

## Integrità, autenticità e limiti

Packet, snapshot, decisioni e record set si invalidano quando cambia un campo incluso
nella rispettiva proiezione. Le decisioni legano sia packet SHA-256 sia snapshot
SHA-256; una modifica a source digest, manifest hash o semantic hash cambia il packet e
invalida le decisioni precedenti.

Gli hash provano integrità e binding, non l'autenticità dell'identità dichiarata. Un
`AUTOMATED_SYSTEM` non equivale a reviewer umano, accountable publisher o approval.
Autenticazione, firme, application boundary e trust anchor restano decisioni separate.

La review reale di `IT.NAT.IPERAMM2026.INT.TIME.001` richiede l'acquisizione ufficiale e
versionata dell'articolo 109 TUIR oppure una restrizione formalmente deliberata del testo
dell'interpretazione. Questa ADR non approva né modifica `TIME.001`.

## Conseguenze

- Il workflow Piemonte v0 e i relativi hash/golden restano immutati.
- Il tooling può preparare un packet Iperammortamento senza creare regole o test vector.
- Nessuna decisione viene generata automaticamente.
- Nessun outcome cambia lifecycle, reviewer o decision record nel manifest.
- Application, review reale e artifact operativi sono rinviati a una PR separata.
