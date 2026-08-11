# Runbook — Editorial Interpretation Review Application Plan v1

## Prerequisiti

- commit e branch deliberati;
- Rule Pack corrente byte-identico al packet;
- packet e record set reali conservati fuori Git e già verificati;
- record set completo con sole decisioni `APPROVED`;
- `plan_id`, target patch, `planned_at` UTC e `planned_by` espliciti;
- directory esterna con ACL, audit, backup e retention appropriati.

Il comando non applica il piano, non modifica il manifest e non sostituisce review,
approval o release. Non usare fixture o golden come decisioni reali.

## Esecuzione Windows stdout-only

Da `apps\api`, valorizzare tutti i placeholder deliberati:

```powershell
$packRoot = 'C:\absolute\rule-pack'
$packetFile = 'C:\external\review\01-review-packet.json'
$recordSetFile = 'C:\external\review\03-record-set.json'
$planId = '<PLAN_ID_DELIBERATO>'
$targetVersion = '<PATCH_SUCCESSIVA>'
$plannedAt = '<PLANNED_AT_UTC>'
$plannedBy = '<PLANNED_BY>'
$planTmp = 'C:\external\review\04-application-plan.json.tmp'

cmd.exe /d /s /c "python -X utf8 -m app.rule_packs.editorial_interpretation_review_application_cli --pack-root `"$packRoot`" --packet-file `"$packetFile`" --record-set-file `"$recordSetFile`" --plan-id $planId --target-pack-version $targetVersion --planned-at $plannedAt --planned-by $plannedBy 1> `"$planTmp`""
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) { throw 'Application plan was not produced' }
```

Non usare `Out-File` o pipeline testuali. La redirezione nativa conserva i byte emessi
da `sys.stdout.buffer`. Il temporaneo deve essere nella directory finale e non deve
preesistere; il nome definitivo non deve essere sovrascritto.

## Verifica

Prima di conservare o deliberare il piano:

1. leggere i byte con UTF-8 strict e rifiutare BOM;
2. applicare lo stesso restricted JSON della CLI;
3. rivalidare `EditorialInterpretationReviewApplicationPlanV1` e tutti gli hash;
4. verificare stato `READY_FOR_DELIBERATE_APPLICATION`;
5. verificare target patch, causalità e corrispondenza degli anchor;
6. richiedere una modifica per ogni snapshot e nessun campo ulteriore;
7. verificare `decision_record_id == decision_sha256` per ogni voce;
8. calcolare SHA-256 sui byte definitivi;
9. rinominare atomicamente sullo stesso volume solo dopo esito positivo.

Exit `2` indica che gli artifact possono essere validi come review record ma non
autorizzano un piano, per esempio per outcome non APPROVED o pack corrente divergente.
Non correggere il piano manualmente e non riusare decisioni per uno snapshot cambiato.

## Handoff PR38

PR38 deve partire da un piano rivalidato e da una deliberazione umana esplicita. Dovrà
applicare solo patch version, status, `reviewed_by` e `decision_record_id`, mantenendo
invariati measure, fonti, testi, versioni delle interpretazioni, reviewer del manifest,
regole e test vector. Questo runbook non autorizza tale passaggio.
