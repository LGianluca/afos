# ADR-020 — Piemonte Editorial Review Records v0

> ADR-022 chiarisce che questi record non sono attestazioni governed e che il
> set `.002` resta invariato.

## Stato

Accepted

## Contesto

Le dodici interpretazioni del Rule Pack Piemonte sono DRAFT e non hanno reviewer o
decision record. `EditorialInterpretation` rappresenta il risultato applicato al
manifest, ma non conserva decisione, timestamp o binding a uno snapshot. Il contratto
`ApprovalAttestationV0` appartiene invece alla fase successiva: lega i ruoli
`MEASURE_OWNER` e `INDEPENDENT_REVIEWER` a candidate, test report, policy ed evaluation.

Riutilizzare l'approval confonderebbe due gate umani distinti. Inserire una configurazione
nel Rule Pack produrrebbe inoltre un file orphan per il loader consolidato.

## Decisione

Introduciamo quattro artifact immutabili:

1. `EditorialInterpretationSnapshotV0`;
2. `EditorialReviewPacketV0`;
3. `EditorialReviewDecisionV0`;
4. `EditorialReviewRecordSetV0`.

I modelli sono strict, frozen, extra-forbid, bounded, con
`revalidate_instances="always"` e digest SHA-256 domain-separated. Un adapter specifico
Piemonte genera il packet dal draft e dai 25 documenti pubblici, verificando identità,
source hash, semantic hash, fonti, dodici interpretazioni e dodici compiled rule.

Un secondo boundary riceve una tuple built-in di esattamente dodici decisioni, applica
exact-type check e round-trip JSON e produce un record set ordinato. Reviewer e autore
devono differire; packet ID/hash, snapshot identity/hash e decision record ID sono
cross-bound. Un reviewer può coprire tutte le interpretazioni.

`COMPLETED` significa acquisizione completa anche con `REJECT`. `BLOCKED` rappresenta
input strutturalmente non affidabile e non espone artifact parziali. Tutte le eccezioni
diventano finding chiuse e statiche.

Il packet impone autonomamente il catalogo chiuso di 25 path, le dodici identità di
interpretazione e regola, il mapping uno-a-uno per suffisso e la corrispondenza fra
semantic hash delle regole collegate e artifact catalog. La CLI usa un parser JSON
bounded fino a EOF che rifiuta BOM, duplicate key, numeri non finiti, trailing JSON e
payload parziali.

Gli hash forniscono integrità e binding, non autenticità. La sostituzione simultanea di
packet e decisioni con hash interamente ricalcolati richiede un trust anchor esterno per
essere rilevata. Il futuro boundary di applicazione dovrà confrontare il record set con
draft e documenti server-controlled e autenticare realmente il reviewer. Un outcome
`COMPLETED` non è autenticazione, approval o applicazione al manifest.

## Conseguenze

- Il packet reale è generabile senza inventare decisioni o reviewer.
- La revisione editoriale diventa riproducibile e indipendente dall'approval finale.
- Nessuna decisione viene applicata automaticamente al manifest.
- Nessun lifecycle o binding level viene modificato.
- Candidate, runner, readiness, approval, release, runtime e registry non vengono
  invocati.
- L'applicazione futura al manifest sarà un'operazione separata e controllata.
- Non viene aggiunta configurazione al Rule Pack e i core consolidati restano invariati.
