# Runbook: Piemonte Governed Registry Artifacts v1

Questo runbook descrive una futura esecuzione controllata. Non autorizza la
registrazione reale, l'attivazione o il deployment e non sostituisce la deliberazione
dei cinque metadata registry.

## Prerequisiti

- commit AFOS autorizzato e suite completa verde;
- `approval-001` e `release-001` immutabili e già rivalidate;
- Rule Pack Piemonte `0.2.1` immutato;
- cinque metadata deliberati: `registry_entry_id`, `registry_id`,
  `activation_status`, `active_from`, `active_to`;
- root esterna con ACL minime, backup, audit e retention approvati;
- assenza di symlink, junction, reparse point e hard link.

## Esecuzione stdout-only

Usare path assoluti e placeholder fino alla deliberazione. Non usare `Out-File`, che
può cambiare encoding su Windows.

```powershell
$approvalDir = '<ABSOLUTE_APPROVAL_001>'
$releaseDir = '<ABSOLUTE_RELEASE_001>'
$packRoot = '<ABSOLUTE_RULE_PACK>'
$registryEntryId = '<DELIBERATED_REGISTRY_ENTRY_ID>'
$registryId = '<DELIBERATED_REGISTRY_ID>'
$activationStatus = '<ACTIVE_OR_INACTIVE>'
$activeFrom = '<YYYY-MM-DD>'
$activeTo = '<YYYY-MM-DD>'
$registryDir = '<ABSOLUTE_REGISTRY_001>'
```

Il processo autorizzato crea prima la directory finale e un temporaneo sullo stesso
volume. Per preservare byte UTF-8 usare la redirezione binaria nativa di `cmd.exe`:

```powershell
cmd.exe /d /s /c "python -X utf8 -m afos_api.rule_packs.piemonte_governed_registry_artifacts_cli --approval-dir `"$approvalDir`" --release-dir `"$releaseDir`" --pack-root `"$packRoot`" --registry-entry-id $registryEntryId --registry-id $registryId --activation-status $activationStatus --active-from $activeFrom --active-to $activeTo 1> `"$registryDir\05-registry-snapshot.json.tmp`""
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) { throw 'Governed registry snapshot was not produced' }
```

Non rinominare né estrarre artifact se l'exit code è diverso da zero.

## Layout futuro

```text
registry-001\
  00-approval-outcome.json
  01-rule-pack-release.json
  02-executable-rule-pack.json
  03-publication-release-outcome.json
  04-registry-entry.json
  05-registry-snapshot.json
  SHA256SUMS.txt
```

`00`–`03` sono copie byte-preserving degli omonimi in `release-001`: non
riscriverli né normalizzarli. `05` è esattamente lo stdout della CLI. `04` è la
serializzazione canonica UTF-8 compatta e con chiavi ordinate di
`05.entries[0]`, terminata da LF.

Il manifest contiene esattamente `00`–`05`, in quest'ordine, con digest SHA-256
lowercase sui byte definitivi e non include se stesso.

`registry_entry_sha256` e `registry_sha256` sono digest semantici domain-separated
contenuti nei rispettivi modelli. Non coincidono necessariamente con lo SHA-256 dei
byte futuri di `04-registry-entry.json` e `05-registry-snapshot.json`, che il manifest
calcola invece sui file completi.

## Validazione e pubblicazione atomica

Prima di ogni rename:

1. acquisire una sola volta i byte del temporaneo;
2. verificare limite 1 MiB, UTF-8 strict, assenza BOM e restricted JSON;
3. rivalidare `RulePackReleaseRegistryV1` e richiedere una sola entry;
4. ricalcolare hash entry/snapshot e tutti i binding annidati;
5. verificare `ACTIVE` o `INACTIVE` e l'intervallo deliberato;
6. estrarre `entries[0]`, serializzarlo canonicamente e validare `04`;
7. copiare `00`–`03` byte-per-byte e confrontarne SHA-256 con `release-001`;
8. costruire e rivalidare `SHA256SUMS.txt`;
9. eseguire rename atomici sullo stesso volume soltanto a set completo;
10. marcare `registry-001` immutabile secondo ACL e processo operativo.

Se uno stadio fallisce, eliminare o mettere in quarantena soltanto i temporanei
esplicitamente identificati dal processo; non toccare `approval-001`, `release-001`
o snapshot già pubblicati. Verificare backup e possibilità di ripristino prima del
deployment.

## Deployment separato

La presenza di `registry-001` non configura l'applicazione e non implica
attivazione esterna. Un deployment successivo e autorizzato può impostare il path
server-controlled allo snapshot `05`, avviare un nuovo processo e verificare adapter,
provider, resolver e API v2. Non esistono watcher, mutazioni in place o fallback v0.

La composition root configurata corrente richiede anche un path registry v0: non
usare questo runbook per affermare supporto al bootstrap v2-only. L'aggiunta futura
di entry richiede un nuovo processo deliberato e un nuovo snapshot completo, mai la
modifica di `registry-001`.

Gli hash verificano integrità e binding, non autenticità, firme o identità esterna
degli attori.
