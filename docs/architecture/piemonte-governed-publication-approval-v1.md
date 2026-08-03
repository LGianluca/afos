# Piemonte Governed Publication Approval v1

## Contratto

Il modulo `piemonte_publication_approval` implementa boundary puri per il solo
Rule Pack `IT.PIE.VDPMI2026` `0.2.1`. Tutti gli input pubblici attraversano un
round-trip Pydantic strict; istanze costruite con `model_construct`, subclass,
hash non coerenti e binding divergenti falliscono chiuso.

Il profilo chiuso è:

| Campo | Valore |
|---|---|
| governance profile | `SINGLE_ACCOUNTABLE_PUBLISHER` |
| assurance finale | `HUMAN_CONFIRMED` |
| reviewer automatizzato | `YEPA_RESEARCH_LLM_REVIEWER` |
| actor automatizzato | `AUTOMATED_SYSTEM` |
| accountable publisher | `YEPA_RESEARCH_GIANLUCA_LAMMINO` |
| actor umano | `HUMAN` |
| ruolo umano | `ACCOUNTABLE_PUBLISHER` |

### Final review packet

`build_piemonte_final_review_packet` rivalida readiness, candidate, test
report, policy ed evaluation e confronta tutti gli ID e SHA-256. Accetta solo
readiness `READY_FOR_HUMAN_REVIEW`, report `PASSED` e policy `SATISFIED`.
Include pack e misura, pack semantic hash, tutti i binding upstream, hash del
readiness bundle, 12 regole/versioni, 49 casi dichiarati ed eseguiti, contatori
pass/fail/blocked, entrambe le coverage, finding/warning e riferimenti alle 12
decisioni editoriali `.002`. Il packet ha un proprio hash domain-separated.

### Automated review evidence

`build_piemonte_automated_review_evidence` riceve packet, assessment, finding,
identity del sistema/modello, evidence ID e timestamp. Produce esclusivamente
`AutomatedReviewEvidenceV0`, legata a packet e ai quattro artifact decisionali.
Non invoca approval, release, lifecycle transition o registry.

### Conferma e approval

`build_piemonte_human_approval_attestation` richiede decisione esplicita,
attestation ID, timestamp e decision record ID. L'attestazione lega anche
l'evidence effettivamente verificata. `REJECT` è un input valido e non viene
normalizzato in `APPROVE`.

`evaluate_piemonte_publication_approval` produce `ApprovalRecordV1` soltanto se
l'attestazione umana è presente, autentica, legata alla stessa evidence e ha
decisione `APPROVE`, e anche l'assessment automatico è `APPROVE`. Ogni altro
caso è `BLOCKED` e `approval_record` è nullo. Un assessment LLM `REJECT` blocca
la costruzione di un'attestazione `APPROVE`; la decisione e la responsabilità
finali restano umane, ma non possono cancellare evidence negativa.

Il record conserva packet ID/hash oltre agli artifact governance completi. La
rivalidazione isolata di `ApprovalRecordV1` verifica il legame packet→evidence,
evidence→attestation, gli actor/ruoli chiusi e tutti i binding
candidate/test/policy. Alterare un elemento senza aggiornare coerentemente
l'intera catena viene rilevato anche prima del replay upstream.

## Renderer umano

`render_piemonte_human_verification_markdown` è puro, bounded e senza I/O.
Mostra identità, readiness, regole, test, coverage, warning, assessment LLM,
finding, divergenze e hash principali. Esegue escaping Markdown/HTML e afferma
esplicitamente che il rendering non registra una conferma umana.
Finding e notice sono single-line e rifiutano caratteri di controllo, così un
input non può introdurre heading, link, tabelle, blockquote o code fence false.
Il Markdown finale è inoltre limitato a 64 KiB UTF-8.

## Golden del processo reale

Con i metadata espliciti documentati nei test, i digest sono:

```text
FinalReviewPacketV0:          56f8c967b1153deda31c161a189907f4fff0ec8bdbfd107fd96015a41308f299
AutomatedReviewEvidenceV0:    cfcb50764066d3579e46514eb707c36b8ab0182fce471072e67be74edadc0fdb
HumanApprovalAttestationV0:   c85f277b22bf8072ac5b882d82f8e87377c61eac28c3215b92a17279fe9d3396
ApprovalRecordV1:             e4a13dadd1b50d19e64fd6313bed90e974eb3615fc704c17a451c85bd132baf4
```

Questi valori sono fixture deterministiche di test, non artifact di governance
reali e non attestano alcuna decisione umana.

## Procedura operativa fuori repository

I cinque artifact upstream richiesti da `packet` possono essere esportati, con una
sola esecuzione dei boundary produttivi, tramite:

```text
python -m afos_api.rule_packs.piemonte_publication_artifacts_cli
```

La CLI emette esclusivamente l'envelope readiness/candidate/test report/policy/policy
evaluation su stdout. Persistenza atomica, separazione numerata e custodia esterna sono
definite in
[Piemonte Governed Approval Artifacts v1](piemonte-governed-approval-artifacts-v1.md).
Non produce evidence, attestazioni o approval.

La CLI è:

```text
python -m afos_api.rule_packs.piemonte_publication_approval_cli <comando>
```

1. `packet`: inviare su stdin readiness bundle, candidate, test report, policy
   e policy evaluation già prodotti dal workflow e passare `--packet-id`,
   `--prepared-at`, `--prepared-by`. Ogni artifact viene rivalidato una volta.
2. `automated-evidence`: inviare su stdin
   `{"packet": <packet>, "findings": [...]}` e passare evidence ID, reviewer,
   actor kind, system/model, assessment e timestamp.
3. `render`: inviare `{"packet": <packet>, "evidence": <evidence>}` e
   consegnare il Markdown a Gianluca per la verifica.
4. `human-attestation`: soltanto dopo la verifica, inviare lo stesso envelope e
   passare actor, ruolo, decisione, timestamp, attestation e decision record ID.
5. `approval`: inviare readiness, candidate, test report, policy/evaluation,
   packet, evidence e human attestation insieme ai metadata del record. Il
   boundary ricostruisce il packet una volta, riesegue una volta la policy
   tramite il governance evaluator e conserva il packet binding nel record.

Ogni comando emette su stdout e non scrive file. Chi orchestra il processo deve
salvare gli output in una directory operativa esterna al repository. L'input
JSON è UTF-8 strict, massimo 1 MiB, senza BOM, duplicate key, NaN, Infinity o
JSON concatenato; gli errori sono statici. Non sono letti environment e non
esistono timestamp impliciti.

## Handoff a RulePackReleaseV1

L'`ApprovalRecordV1` approvato è l'unico output ammesso verso il boundary di
release. Questa implementazione non genera `RulePackReleaseV1`, executable
pack, lifecycle transition o registry entry. Il release boundary deve
rivalidare nuovamente candidate, report, policy/evaluation e approval prima di
promuovere qualsiasi regola.

L'handoff operativo è ora definito da
[Piemonte Governed Release Artifacts v1](piemonte-governed-release-artifacts-v1.md).
La CLI dedicata accetta la directory approval completa, ricostruisce il workflow e
invoca il boundary release una sola volta. Il replay packet-bound non elimina né
ignora il final review packet: ricostruisce un `ApprovalRecordV1` pubblico con quel
binding, ne ricalcola il digest e richiede uguaglianza esatta. Release ed executable
pack restano distinti da registry e attivazione.
