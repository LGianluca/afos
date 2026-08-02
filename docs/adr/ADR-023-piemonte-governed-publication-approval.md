# ADR-023: Piemonte Governed Publication Approval v1

## Stato

Accettato.

## Contesto

Il Rule Pack `IT.PIE.VDPMI2026` `0.2.1` raggiunge la publication readiness con
12 regole, 49 casi superati e coverage diretta ed execution al 100%. Questo
risultato non costituisce approvazione. Il profilo applicabile è
`SINGLE_ACCOUNTABLE_PUBLISHER`: la revisione automatizzata produce evidence,
mentre la responsabilità della decisione resta a Gianluca Lammino.

I modelli `AutomatedReviewEvidenceV0`, `HumanApprovalAttestationV0` e
`ApprovalRecordV1` sono già contratti consolidati. Candidate, test report,
publication policy/evaluation e readiness bundle dispongono già di hash
domain-separated e non devono essere duplicati.

## Decisione

Introduciamo un boundary Piemonte puro con la sequenza:

```text
PublicationReadinessBundleV0 + candidate + test report + policy/evaluation
  -> FinalReviewPacketV0
  -> AutomatedReviewEvidenceV0
  -> verifica esplicita di Gianluca
  -> HumanApprovalAttestationV0
  -> ApprovalRecordV1 (APPROVED / HUMAN_CONFIRMED)
  -> futuro handoff a RulePackReleaseV1
```

`FinalReviewPacketV0` è una proiezione bounded, hash-bound e sufficiente alla
revisione: conserva identità, versioni, digest, catalogo delle 12 regole,
metriche 49/49, coverage, finding, warning, profilo richiesto e i 12 riferimenti
alle decisioni editoriali concluse. Il readiness bundle corrente non ha un ID:
il packet registra quindi il suo SHA-256 e lascia `readiness_bundle_id` nullo.

Estendiamo senza duplicarli i due modelli governance esistenti:

- l'evidence può legarsi a packet ID/hash e contenere finding strutturati;
- l'attestazione può legarsi a evidence ID/hash;
- le proiezioni legacy omettono questi campi quando assenti, preservando i
  golden già consolidati.

Il boundary Piemonte accetta soltanto reviewer
`YEPA_RESEARCH_LLM_REVIEWER` con actor kind `AUTOMATED_SYSTEM` e publisher
`YEPA_RESEARCH_GIANLUCA_LAMMINO` con actor kind `HUMAN` e ruolo
`ACCOUNTABLE_PUBLISHER`. La decisione umana è sempre un input esplicito.

## Fail-closed e responsabilità

Evidence automatizzata, conferma umana e responsabilità non sono sinonimi.
L'evidence registra un assessment riproducibile e può contenere finding; non
approva, non rappresenta una persona e non produce assurance
`HUMAN_CONFIRMED`. Il renderer non registra una revisione umana.

L'approval Piemonte viene prodotto soltanto con packet autentico, evidence
valida, attestazione umana valida e decisione `APPROVE`, tutti legati agli
stessi candidate/test/policy. Assenza della persona, `REJECT`, ruolo o actor
errato, mismatch o tampering producono `BLOCKED` senza record parziale.
Un assessment automatizzato `REJECT` non può essere trasformato in una
attestazione umana `APPROVE` e non può sostenere un approval.

Il record Piemonte conserva inoltre `final_review_packet_id` e
`final_review_packet_sha256`. Quando questo binding persistente è presente,
`ApprovalRecordV1` rivalida autonomamente reviewer, publisher, ruoli, decisioni,
evidence e attestation ID/hash. I campi restano assenti soltanto nei record
governance generici precedenti, i cui golden non vengono reinterpretati come
approval Piemonte.

## Conseguenze

La CLI usa esclusivamente stdin/stdout. Timestamp e ID sono
forniti dal chiamante; non sono usati clock, rete, database, environment o
random. Nessun comando scrive artifact nel repository. Approval e release
restano boundary separati: l'output approvato sarà in futuro rivalidato dal
boundary `RulePackReleaseV1`, che non è invocato da questo processo.
