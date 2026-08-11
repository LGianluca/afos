# Editorial Interpretation Review Application Plan v1

## Boundary

```python
build_editorial_interpretation_review_application_plan(
    draft_validation,
    documents,
    packet,
    record_set,
    *,
    plan_id,
    target_pack_version,
    planned_at,
    planned_by,
) -> EditorialInterpretationReviewApplicationPlanV1
```

Gli input devono essere modelli v1 esatti e container/stringhe built-in. Ogni modello
subisce round-trip JSON e rivalidazione strict. Subclass, oggetti costruiti senza
validazione e serializzazioni ostili falliscono chiuso.

Il Rule Pack deve avere solo `manifest.yaml`, zero regole, zero test vector e zero
compiled rule. Il boundary ricostruisce il packet con il builder consolidato usando gli
stessi metadata: l'uguaglianza esatta verifica insieme raw manifest hash, pack semantic
hash, identità e versioni pack/misura, catalogo fonti, interpretazioni, source reference
e snapshot. Ogni interpretazione corrente deve essere DRAFT senza reviewer o decision
record.

Il record set deve incorporare esattamente il packet, essere `COMPLETED`, coprire tutti
gli snapshot e contenere soltanto `APPROVED`. Reviewer diversi tra interpretazioni sono
ammessi; ciascuno deve essere non nullo e distinto dall'autore. La target pack version è
il patch immediatamente successivo.

## Piano

Il piano contiene gli anchor packet/record set, scope pack/misura, versione corrente e
target, hash raw/semantic correnti, conteggio e modifiche ordinate per interpretation
ID/version. Ogni modifica conserva snapshot e decision hash e propone soltanto:

```text
current_status: DRAFT
target_status: APPROVED
reviewed_by: <decision.reviewer_id>
decision_record_id: <decision.decision_sha256>
```

Non contiene il manifest futuro, testi editoriali, fonti duplicate, regole o test
vector. Tutti i campi sono hash-relevant. I modelli sono strict, frozen ed extra-forbid;
ordinamento, conteggi, patch bump, digest content-addressed e hash del piano sono
rivalidati anche dal modello finale con confronto constant-time.

## CLI e failure modes

La CLI richiede esattamente i flag `--pack-root`, `--packet-file`,
`--record-set-file`, `--plan-id`, `--target-pack-version`, `--planned-at` e
`--planned-by`. Path relative/non canoniche, symlink, junction/reparse point e hard link
JSON sono rifiutati. Identità, dimensione e timestamp sono verificati sullo stesso
handle, sulla path e nuovamente dopo la costruzione del piano.

Ogni JSON è UTF-8 strict senza BOM, massimo 1 MiB; la coppia è limitata a 1.536 KiB,
profondità 64 e 50.000 nodi. Duplicate key, trailing content, `NaN`, infinity, overflow
e root non object sono invalidi. Gli argv hanno 14 token esatti, massimo 1.024
caratteri ciascuno. Lo stdout è canonical JSON UTF-8, massimo 1 MiB, emesso con una sola
write binaria.

- `0`: piano completo;
- `1`: argv, filesystem, JSON, schema, hash, serializzazione o failure interno;
- `2`: artifact validi ma policy applicativa non soddisfatta.

Stderr usa una sola riga statica; stdout resta vuoto su failure. Una failure del
trasporto stdout restituisce `1` senza diagnostica aggiuntiva.

## Separazione di responsabilità

Decisione: giudica uno snapshot. Record set: registra tutte le decisioni. Piano:
descrive mutazioni autorizzabili. Applicazione: modifica realmente il repository e non
appartiene a questo contratto. Approval, release e registry sono fasi ulteriori.
