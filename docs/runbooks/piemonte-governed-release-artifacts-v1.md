# Runbook: Piemonte Governed Release Artifacts v1

Questo runbook descrive una futura esecuzione controllata. Non sostituisce la
deliberazione di `released_at` e non autorizza registry o attivazione.

## Prerequisiti

- repository verificato sul commit autorizzato;
- `approval-001` immutata e completamente rivalidata;
- Rule Pack Piemonte `0.2.1` immutato;
- root esterna con ACL, backup, audit e retention appropriati;
- `released_at` deliberato in UTC, non precedente a `2026-08-03T13:58:02Z`.

La directory approval deve contenere esattamente i dodici nomi governati, non usare
symlink, junction, reparse point o hard link e non superare complessivamente 4 MiB.

Non usare `Out-File`: la codifica dipende dalla versione PowerShell. Non inserire
segreti o dati cliente negli argomenti.

## Esecuzione stdout-only

Da PowerShell, valorizzare esclusivamente il placeholder deliberato:

```powershell
$releasedAt = '<RELEASED_AT_UTC_DELIBERATO>'
$approvalDir = 'C:\Users\lammi\Desktop\Projects\YepaResearch\AFOS_Governance_Artifacts\IT.PIE.VDPMI2026\0.2.1\approval-001'
$packRoot = 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos\rule-packs\it\piemonte\voucher-digitalizzazione-pmi-2026'
$releaseDir = 'C:\Users\lammi\Desktop\Projects\YepaResearch\AFOS_Governance_Artifacts\IT.PIE.VDPMI2026\0.2.1\release-001'
```

Prima dell'esecuzione reale creare `release-001` soltanto tramite il processo
operativo autorizzato. Il file temporaneo deve risiedere nella stessa directory del
nome definitivo. La cattura binaria può usare la redirezione nativa di `cmd.exe`:

```powershell
cmd.exe /d /s /c "python -X utf8 -m afos_api.rule_packs.piemonte_publication_release_cli --approval-dir `"$approvalDir`" --pack-root `"$packRoot`" --release-id IT.PIE.VDPMI2026.0.2.1.RELEASE.001 --released-at $releasedAt --released-by YEPA_RESEARCH_GIANLUCA_LAMMINO --decision-record-id IT.PIE.VDPMI2026.0.2.1.PUBLICATION-RELEASE-DECISION.001 1> `"$releaseDir\03-publication-release-outcome.json.tmp`""
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) { throw 'Publication release did not complete' }
```

Non rinominare il temporaneo se l'exit code è diverso da zero. Prima del rename:

1. leggere i byte una sola volta con UTF-8 strict;
2. rifiutare BOM, duplicate key, non-finite e trailing JSON;
3. rivalidare `PublicationReleaseOutcomeV1` e richiedere `RELEASED`;
4. estrarre `rule_pack_release` ed `executable_rule_pack` senza modificarli;
5. serializzare le proiezioni con JSON canonico AFOS;
6. verificare nuovamente tutti gli hash e i binding;
7. calcolare SHA-256 sui byte definitivi;
8. rinominare atomicamente ogni temporaneo sullo stesso volume.

## Layout finale

```text
release-001/
  00-approval-outcome.json
  01-rule-pack-release.json
  02-executable-rule-pack.json
  03-publication-release-outcome.json
  SHA256SUMS.txt
```

`00` è una copia byte-preserving di `approval-001/10-approval-outcome.json`; non
spostare, rinominare o riscrivere l'originale. `01` e `02` sono proiezioni esatte dei
campi omonimi di `03`. Le lifecycle transition restano annidate in `01`.

Il checksum manifest contiene esattamente `00`–`03`, in ordine, con SHA-256 lowercase
calcolato sui byte definitivi. Non include `SHA256SUMS.txt`. Anche il manifest viene
prima scritto come temporaneo, validato e poi rinominato atomicamente.

## Verifica finale

Riaprire una sola volta i cinque nomi definitivi, verificare inventory, digest e
binding incrociati, quindi registrare l'esito nell'audit operativo. Non creare registry
entry, registry snapshot, active interval, configurazione provider o dossier.
