# ADR-011 — Executable Rule Pack Provenance Binding v0

## Stato

Accettata.

## Contesto

Il futuro coordinatore di pre-ammissibilità deve confrontare il
`pack_semantic_sha256` della `PreEligibilityCaseSnapshot` con il Rule Pack realmente
rilasciato. `pack_id` e `pack_version` non bastano: due payload semanticamente diversi
possono dichiarare la stessa identità e versione.

`candidate_sha256` lega l'intera candidate editoriale e `release_sha256` lega l'intero
record di release, ma nessuno dei due identifica direttamente la proiezione semantica
draft conservata dalla Case Intake. Inoltre l'`ExecutableRulePack` non contiene tutti
i dati necessari a ricostruirla: manifest, fonti normative, interpretazioni e
dichiarazioni dei file non sono presenti nelle sole regole eseguibili.

## Decisione

Il campo obbligatorio `PublicationCandidate.draft_pack_semantic_sha256` viene
propagato senza trasformazioni nella catena:

```text
PublicationCandidate
        ↓
RulePackRelease
        ↓
ExecutableRulePack
```

`build_publication_release` legge il valore esclusivamente dalla candidate dopo il
round-trip JSON di rivalidazione, lo inserisce nella release e lo copia dalla release
al pack eseguibile. Non esistono argomenti esterni, default, fallback o valori legacy.

Il campo è incluso nelle proiezioni esplicite di `rule_pack_release_sha256` e
`executable_rule_pack_sha256`. `PublicationReleaseOutcome` richiede uguaglianza esatta
fra release e pack anche quando entrambi gli artifact sono individualmente validi e
hanno digest ricalcolati.

## Conseguenze

- Gli artifact legacy privi del campo falliscono la validazione.
- Una modifica del provenance anchor cambia il release hash e, transitivamente, il
  digest del pack eseguibile.
- Un consumer futuro può confrontare direttamente l'anchor con
  `PreEligibilityCaseSnapshot.pack_semantic_sha256`, senza candidate, report, policy o
  approval.
- Il semantic hash non viene inferito dalle regole promosse e non introduce una
  seconda definizione della semantica draft.
- Canonical JSON AFOS, envelope `afos.sha256/v0`, domain separation e
  `hmac.compare_digest` restano invariati.

## Limiti intenzionali

Il binding prova integrità e coerenza deterministica tra gli artifact in memoria. Non
prova autenticità esterna, autorizzazione tenant-scoped, selezione di una release
attiva, firma digitale, persistenza o provenienza da un registry attendibile. Questi
controlli restano responsabilità di boundary futuri.
