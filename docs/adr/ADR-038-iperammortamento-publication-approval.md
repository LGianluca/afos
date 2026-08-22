# ADR-038: Iperammortamento governed publication approval

- Stato: Accepted
- Data: 2026-08-17

## Contesto

PR45 produce un packet immutabile `READY_FOR_HUMAN_REVIEW`, ma non registra evidence
automatizzata, atto umano o decisione. Il core approval generico richiede candidate e
test report completi per rieseguire deterministicamente la publication policy; questi
artifact non sono contenuti integralmente nel packet PR45.

## Decisione

PR46 riceve in un wrapper serialized-first il packet PR45, il runner envelope PR43 e
due artifact governance gia' prodotti esternamente: `AutomatedReviewEvidenceV0` e
`HumanApprovalAttestationV0`. L'aggiunta del runner envelope evita qualsiasi
ricostruzione di candidate o report e consente una sola chiamata al core generico
immutato.

Il packet viene ancorato al golden PR45 e rivalidato tramite un validator pubblico puro
aggiunto al modulo PR45. Il runner envelope viene rivalidato dal validator PR43 e
cross-bound al packet e a PR44. Evidence e attestation attraversano strict round-trip,
hash check e controlli misura-specifici di identita', ruolo, packet, upstream e
decisione.

PR46 tratta la decisione dell'evidence come unico segnale machine-authoritative e il
testo dei finding come contenuto esterno opaco. Non esegue sentiment o classificazione
semantica: richiede soltanto almeno un finding strutturalmente valido per `REJECT`,
mentre `APPROVE` puo' non averne o includerne di informativi.

Una decisione APPROVE richiede evidence e human decision entrambe APPROVE. Una
decisione umana REJECT e' valida con evidence APPROVE o REJECT e produce il record
generico `COMPLETED / NOT_APPROVED`. Evidence REJECT con human APPROVE viene bloccata
prima del core. REJECT non e' un errore e la CLI restituisce exit zero.

Il record APPROVED viene esteso e rivalidato con packet ID/SHA secondo il contratto
packet-bound gia' supportato. Il modello generico consente packet binding top-level
solo per record APPROVED; il record NOT_APPROVED rimane quindi generico, mentre il
packet completo e' conservato top-level nell'envelope PR46. Tale record non e'
rilasciabile da PR47.

L'envelope PR46 conserva anche il runner envelope: i soli digest del record non sono
sufficienti per un replay indipendente del core. Il proprio SHA-256 domain-separated
include tutti gli artifact e la decisione, escludendo soltanto il digest stesso.

La rivalidazione separa i campi ordinari dai digest: i primi sono confrontati
esplicitamente per nome, mentre candidate, artifact set, report, execution vector,
policy, evaluation, packet, evidence, attestation, record e outcome SHA attraversano
guard individuali `hmac.compare_digest`. Le fasi nominate sono `packet_binding`,
`upstream_binding`, `evidence_packet_binding`,
`evidence_artifact_binding`, `evidence_expected`, `human_artifact_binding`,
`human_evidence_binding`, `human_expected`, `record_artifact_binding`,
`record_evidence_binding`, `record_human_binding`, `record_packet_binding` e
`outcome_integrity`; ciascuna conserva il reason code pubblico
specificato dall'architettura.

La prima remediation era passata da 16 a 37 call site; la prova di raggiungibilita' ha
poi rimosso 15 controlli ridondanti. Restano 22 call site statici e 62 chiamate nel
multiset nominale: 21 binding runtime hanno una mutazione Pydantic-valid dedicata,
mentre `outcome_integrity` e' un invariante del modello. Record SHA, evidence SHA e
attestation SHA rispetto al proprio contenuto, insieme alle correlazioni interne del
record, sono responsabilita' dello strict round-trip generico e hanno test model-invalid
separati. La pipeline di prova usa un solo byte-pipe subprocess
PR42 -> PR45 e quattro processi PR46 per l'intera truth table, in cwd isolata senza
Rule Pack e con inventario path relativo + SHA-256 invariato.

## Conseguenze

- core e modelli governance generici restano invariati;
- Piemonte resta invariato;
- PR42-PR45 CLI e relativi stdout restano invariati;
- nessuna evidence o identita' reale viene inferita da stringhe e digest;
- timestamp e metadata sono interamente espliciti;
- APPROVE e REJECT sono decisioni completate e auditabili ma solo APPROVE puo'
  proseguire verso release;
- il boundary non legge filesystem, non usa rete, database, clock o random e non
  persiste output;
- publication, release, registry, runtime e dossier restano boundary successivi e
  separati.
