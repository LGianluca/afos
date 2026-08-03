# Approval Governance Profiles v0

```text
AutomatedReviewEvidenceV0 + HumanApprovalAttestationV0
  -> ApprovalRecordV1
  -> RulePackReleaseV1 + ExecutableRulePackV1
  -> RulePackReleaseRegistryV1 (con ApprovalRecordV1 upstream) + ResolutionRecordV1
  -> RuntimeEvaluationReportV1
  -> PreEligibilityEvaluationV1
  -> PreEligibilityDossierV1 + Markdown + API v2
```

Ogni boundary usa modelli strict, frozen ed extra-forbid, round-trip JSON, tipi
esatti e SHA-256 domain-separated. I percorsi `BLOCKED` non restituiscono
artifact parziali.

I v0 restano esclusivamente validator legacy. Candidate, test report e
policy/evaluation restano v0 come input upstream immutati e sono legati tramite
ID e hash. Il resolver usa la mappa esplicita dell'assurance; una release sotto
soglia produce `NO_COMPATIBLE_ASSURANCE`.

`/v2/pre-eligibility/dossiers` richiede `HUMAN_CONFIRMED`; `/v1` e' legacy e
deprecated. Il record set Piemonte `.002` rimane invariato e i builder governed
non costituiscono artifact reali.

I registry JSON hanno loader separati e fail-closed. Entrambi preservano
apertura singola, descriptor verificato, lettura bounded e JSON ristretto; la
discriminazione dello schema precede qualsiasi validazione Pydantic e non
attiva fallback fra v0 e v1.

Il profilo Piemonte reale è specializzato da
[Piemonte Governed Publication Approval v1](piemonte-governed-publication-approval-v1.md):
l'evidence automatizzata è legata al final review packet e l'attestazione umana
è legata all'evidence verificata. Il generic governance boundary resta
riutilizzabile; il boundary Piemonte applica inoltre identità chiuse e converte
ogni percorso diverso dall'approvazione umana esplicita in `BLOCKED` senza
record parziale.

Il successivo adapter operativo è descritto in
[Piemonte Governed Release Artifacts v1](piemonte-governed-release-artifacts-v1.md).
Il replay release preserva il comportamento dei record governance generic e tratta
separatamente i record Piemonte packet-bound: il binding al final review packet viene
verificato, ricostruito e incluso nel digest atteso prima del confronto esatto. Un
record con evidence packet-bound ma binding top-level rimosso non effettua fallback al
percorso generic.
