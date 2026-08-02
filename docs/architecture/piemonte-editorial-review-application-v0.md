# Piemonte Editorial Review Application v0

## Scopo e boundary

Il contratto applica esclusivamente il record set autorizzato `.002` allo snapshot
Piemonte `0.2.0` e produce il pack `0.2.1`. Il core pubblico è puro:

```python
build_piemonte_editorial_review_application_plan(
    draft_validation,
    documents,
    packet_outcome,
    record_set_input,
    record_set_outcome,
    *,
    packet_file_sha256,
    record_set_input_file_sha256,
    record_set_file_sha256,
) -> EditorialReviewApplicationOutcome
```

`COMPLETED` espone un `EditorialReviewApplicationPlanV0`; `BLOCKED` non espone alcun
file applicato. Finding e messaggi sono statici. Non sono usati rete, database, clock,
random, persistence, registry o API HTTP.

## Catena di verifica

Il boundary rivalida separatamente packet e record set con round-trip JSON e verifica:

- SHA-256 dei due file contro i digest autorizzati;
- packet/record-set ID, hash interni e relazione `record_set.packet == packet`;
- `COMPLETED`, 12 decisioni, 12 `APPROVE`, zero `REJECT`, `all_approved=true`;
- reviewer esatto, diverso dall'autore, e decision record ID univoci;
- binding a interpretazione, versione, snapshot, packet e rationale reference;
- coincidenza completa del pack corrente con il packet ricostruito dai 25 documenti;
- stato pre-applicazione interamente DRAFT, senza reviewer o decision record.

Non sono fidati outcome, contatori o hash isolati. Modelli costruiti con
`model_construct`, subclass e oggetti ostili devono superare gli stessi round-trip ed
exact-type check.

## Piano applicato

Il piano contiene `manifest.yaml` e le dodici suite. Ogni file conserva pre-hash,
post-hash e contenuto UTF-8. L'hash del piano usa:

```text
hash_contract: afos.sha256/v0
artifact_type: piemonte-editorial-review-application-plan
schema_version: afos.editorial-review-application-plan/v0
```

Nel manifest sono consentiti soltanto:

- `pack_version: 0.2.0 -> 0.2.1`;
- per ogni interpretazione: `status`, `reviewed_by`, `decision_record_id`;
- i dodici source hash delle suite.

Nelle suite è consentita soltanto la modifica di `pack_version`. Interpretazione e rule
version, rationale, source reference, regole e loro semantic hash sono invarianti.

## Input JSON e adapter

La CLI legge file bounded in UTF-8 strict e vieta BOM, duplicate key, `NaN`, infinity,
overflow non finiti, trailing JSON e artifact oltre il limite. Packet e record set
legacy sono incompatibili. Senza `--apply` emette soltanto il piano; con `--apply`
prepara file temporanei e usa copie di rollback fino alla rivalidazione target.

La scrittura non appartiene al core. Un errore pre-staging non modifica file; un errore
intercettato durante la sostituzione ripristina i backup in ordine inverso. La presenza
di un backup residuo blocca una nuova applicazione e richiede recovery controllato.

## Trust decision

Gli SHA-256 garantiscono integrità e binding, non autenticità crittografica. La conferma
umana di Gianluca Lammino è il trust anchor esterno che autorizza il record set e il
reviewer dichiarato. Non viene inventata né inferita una firma digitale.

L'applicazione è incompatibile con artifact legacy, record riferiti a versioni
precedenti e pack divergenti o parzialmente approvati. Dopo l'applicazione il pack viene
rivalidato e Piemonte Publication Readiness viene eseguita realmente. Il finding
`INTERPRETATION_APPROVAL_REQUIRED` deve scomparire, ma nessun esito READY viene forzato.
