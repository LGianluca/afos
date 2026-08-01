# Executable Rule Pack Provenance Binding v0

## Scopo

Questo contratto rende `draft_pack_semantic_sha256` un provenance anchor obbligatorio
della catena di pubblicazione. Il campo nasce nella `PublicationCandidate`, attraversa
la `RulePackRelease` e rimane disponibile nell'`ExecutableRulePack`.

## Invarianti

- Il valore proviene soltanto dalla candidate rivalidata tramite round-trip JSON.
- Release e pack accettano esclusivamente SHA-256 lowercase di 64 caratteri.
- Il builder copia il valore nella release e poi dalla release nel pack.
- Le proiezioni hash sono esplicite e includono il campo.
- `PublicationReleaseOutcome(RELEASED)` richiede lo stesso valore nei due artifact.
- Artifact legacy, istanze incoerenti e mismatch hash-coherent sono rifiutati.
- Candidate e artifact sorgenti non vengono modificati.

## Catena hash

```text
draft_pack_semantic_sha256
        ↓
rule_pack_release_sha256
        ↓
executable_rule_pack_sha256
```

Ogni livello usa canonical JSON AFOS, SHA-256, envelope `afos.sha256/v0` e domain
separation per tipo e schema dell'artifact. I modelli ricalcolano i digest con
`hmac.compare_digest`; nessuna proiezione usa un `model_dump` indiscriminato.

Il valore non è ricostruibile dalle sole entry eseguibili. La semantica draft include
informazioni editoriali intenzionalmente escluse dall'artifact runtime, tra cui
manifest, fonti, interpretazioni e dichiarazioni dei file.

## Handoff alla pre-ammissibilità

Un futuro coordinatore potrà confrontare
`PreEligibilityCaseSnapshot.pack_semantic_sha256` con
`ExecutableRulePack.draft_pack_semantic_sha256` prima di eseguire il Rule Pack. Il
confronto non sostituisce la verifica del release hash, del catalogo eseguibile o degli
altri binding strutturali.

## Limiti

Il contract non autentica chi ha prodotto gli artifact, non consulta registry, non
seleziona release attive e non introduce persistenza, rete, database o firme. L'hash
fornisce integrità e binding; l'autenticità esterna resta fuori perimetro.
