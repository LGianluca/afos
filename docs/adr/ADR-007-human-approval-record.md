# ADR-007 — Human Approval Record v0

> Superato per i nuovi artifact da ADR-022. Resta un validator legacy v0 e non
> viene reinterpretato.

- Stato: Accepted
- Data: 2026-08-01

## Contesto

Una `PublicationPolicyEvaluation` `SATISFIED` dimostra soltanto che candidato e test
report soddisfano una policy editoriale riproducibile. Non documenta una decisione
umana e non autorizza pubblicazione, release o uso esecutivo del Rule Pack.

AFOS deve conservare la separazione tra validità strutturale, esecuzione dei test,
valutazione della policy, approvazione umana e futura pubblicazione tecnica.

## Decisione

Introduciamo un boundary puro `evaluate_approval_record` e due artifact immutabili:
`ApprovalAttestationV0` e `ApprovalRecord`. Ogni attestazione e il record finale legano
esattamente `candidate_sha256`, `test_report_sha256`, `policy_sha256` e
`policy_evaluation_sha256`, oltre alle rispettive identità.

L'approvazione richiede esattamente un `MEASURE_OWNER` e un
`INDEPENDENT_REVIEWER`, entrambi con decisione `APPROVE` e `actor_id` differenti.
Motivazioni e verbali restano nel sistema esterno identificato da
`decision_record_id`; AFOS non accetta testo libero nell'attestazione.

Il boundary rivalida tutti gli input con round-trip JSON e riesegue soltanto
`evaluate_publication_policy` con gli stessi metadata. Il replay deve produrre una
valutazione `COMPLETED` esattamente uguale a quella ricevuta. Il Rule Engine e il test
runner non vengono richiamati.

Gli hash SHA-256 usano JSON canonico UTF-8, il contratto `afos.sha256/v0`, proiezioni
esplicite e domain separation per `approval-attestation` e `approval-record`. Questa è
integrità deterministica, non una firma crittografica, un certificato o una firma
elettronica.

## Esiti

- `APPROVED`: policy autentica e soddisfatta, due ruoli approvanti e indipendenti;
- `NOT_APPROVED`: input affidabili, ma policy non soddisfatta, ruolo mancante,
  decisione `REJECT` o indipendenza non rispettata;
- `BLOCKED`: non è possibile costruire una decisione affidabile per incoerenza,
  mismatch, duplicati, tempo non valido o replay divergente.

`NOT_APPROVED` è una decisione completata con violazioni esplicite. `BLOCKED` non
contiene alcun record parziale.

## Conseguenze e limiti

Il record non pubblica il candidato, non modifica lifecycle o binding, non crea
`ExecutableRulePack`, release o firma. Non contiene candidato, report, facts,
evidenze documentali, YAML, path o regole eseguibili.

La futura PR #2F potrà consumare il record come input verificabile del publication
boundary, mantenendo separata ogni decisione tecnica di pubblicazione e rilascio.
