# Runbook — Editorial Interpretation Review v1

## Scopo

Questo runbook prepara packet e record set senza modificare il Rule Pack. Non deve essere
usato per simulare decisioni reali durante implementazione o test.

## Preparazione packet

Usare solo una root assoluta e metadata approvati:

```powershell
python -m app.rule_packs.editorial_interpretation_review_packet_cli `
  --pack-root C:\absolute\rule-pack `
  --packet-id IT.NAT.EXAMPLE.REVIEW.PACKET.001 `
  --prepared-at 2026-08-10T10:00:00Z `
  --prepared-by AFOS_PACKET_PREPARER
```

Redirigere stdout verso storage operativo esterno a Git. Calcolare il digest sui byte
definitivi senza riparsare o riserializzare il JSON.

Le path devono essere assolute, canoniche e prive di symlink, junction o reparse point.
Gli argv sono bounded a 1.024 caratteri per token e non accettano flag duplicati.

## Decision input e record set

Il reviewer produce decisioni già legate agli hash del packet e degli snapshot. Il file
di input contiene esclusivamente la chiave `decisions`. La presenza di outcome non
favorevoli non rende incompleto il catalogo.

```powershell
python -m app.rule_packs.editorial_interpretation_review_record_set_cli `
  --packet C:\absolute\review\01-review-packet.json `
  --decisions C:\absolute\review\02-decision-input.json `
  --record-set-id IT.NAT.EXAMPLE.REVIEW.RECORD-SET.001 `
  --recorded-at 2026-08-10T12:00:00Z `
  --recorded-by AFOS_RECORD_SET_RECORDER
```

Exit `2` richiede la correzione del catalogo; non autorizza a completare manualmente o
riusare decisioni riferite a un altro snapshot.

Packet e decision input sono limitati individualmente a 1 MiB e cumulativamente a 1.536
KiB. Profondità JSON massima 64 e node count massimo 50.000. Gli input JSON devono essere
file regolari con un solo link, identità stabile e nessun reparse point.

## Storage raccomandato

Gli artifact reali restano fuori Git:

```text
artifacts/editorial-review/<pack-id>/<pack-version>/review-001/
  00-pack-snapshot/
  01-review-packet.json
  02-decision-input.json
  03-record-set.json
  SHA256SUMS.txt
```

`00-pack-snapshot` è una copia byte-preserving dei documenti dichiarati. Non ricostruire
il packet da un manifest modificato. `SHA256SUMS.txt` elenca packet, decision input,
record set e snapshot necessari, ma non include se stesso.

## Verifiche e assurance

Prima dell'handoff verificare schema, hash interni, hash dei file e completezza del
catalogo. Gli SHA-256 non autenticano il reviewer. Per `AUTOMATED_SYSTEM`, platform e
model ID descrivono il sistema dichiarato ma non costituiscono prova di esecuzione o
controllo dell'identità.

Non applicare outcome al manifest con questo tooling. Non avviare la review reale di
`IT.NAT.IPERAMM2026.INT.TIME.001` senza avere acquisito e versionato la fonte ufficiale
dell'articolo 109 TUIR o senza una restrizione formale dell'interpretazione.
