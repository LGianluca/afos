# Iperammortamento Candidate Snapshot v0

## Scopo

`build_iperammortamento_candidate_snapshot` è il boundary misura-specifico che produce
un `CandidatePreparationOutcome` per `IT.NAT.IPERAMM2026@0.3.0`. Il risultato valido
contiene un `PublicationCandidate` `READY_FOR_TEST`; non costituisce approval,
publication o release.

Il boundary delega parsing, validazione editoriale, canonicalizzazione, hashing e
costruzione del candidate ai componenti generici esistenti. Non esegue il runner e non
invoca policy, readiness, approval, release, registry, runtime o dossier.

## Input espliciti

La funzione riceve un `DraftRulePackValidation`, la tuple dei documenti caricati da
`load_declared_candidate_documents` e tre metadata obbligatori:

- `candidate_id`;
- `created_at`, nel formato UTC `YYYY-MM-DDTHH:MM:SSZ`;
- `created_by`.

Non esistono default, clock, UUID o derivazioni implicite. I metadata partecipano al
candidate hash.

## Invarianti e flusso fail-closed

Il preflight rivalida il draft e richiede identità e hash golden, 36 documenti, 8 fonti
verificate, 12 interpretazioni approvate, 17 regole, 18 suite e i due soli warning
contrattuali. Verifica inoltre versioni, reviewer, decision record, mapping
interpretazione-regola e policy di evidenza qualificata.

I documenti devono coincidere esattamente con manifest, declaration catalog e artifact
digest. Qualunque file mancante, aggiunto, rinominato o alterato blocca prima della
costruzione. Il candidate core viene chiamato una sola volta. L'outcome viene poi
rivalidato con round-trip Pydantic e deve contenere 17 rule snapshot, 17 suite dirette
con 102 casi e una suite aggregata con 26 casi.

La CLI osserva la root due volte: valida il pack, carica una sola volta i 36 documenti,
rivalida la root e richiede l'uguaglianza completa dei due risultati. Il secondo draft
è cross-bound ai documenti già caricati dal boundary specifico. Questo rileva modifiche
intervenute nella finestra osservata, ma non fornisce locking o atomicità assoluta del
filesystem. Report e manifest devono inoltre avere pack ID e versione coincidenti.

Lo stesso pack e gli stessi metadata producono lo stesso JSON e gli stessi digest. La
modifica di uno dei tre metadata cambia il candidate hash.

## CLI stdout-only

Il comando operativo è:

```powershell
python -m app.rule_packs.iperammortamento_candidate_snapshot_cli `
  --pack-root rule-packs/it/national/iperammortamento-2026-2028 `
  --candidate-id IT.NAT.IPERAMM2026.CANDIDATE.001 `
  --created-at 2026-08-17T10:00:00Z `
  --created-by OPERATOR.ID
```

In caso di successo emette esclusivamente JSON canonico UTF-8 su stdout. Gli errori
usano stderr, exit code non zero e un messaggio statico. La CLI non crea né sovrascrive
file: l'eventuale persistenza è responsabilità esterna e non appartiene a questo
boundary.

Il JSON viene serializzato integralmente prima di una singola operazione logica di
scrittura. Eccezioni e short-write producono exit code non zero, nessuna seconda
scrittura stdout e un tentativo di messaggio statico su stderr. Se il transport ha già
accettato alcuni byte, questi non possono essere ritirati e lo stdout fisico può quindi
risultare troncato.

## Separazione dal runner

`READY_FOR_TEST` indica soltanto che la snapshot è coerente e pronta per il runner
deterministico generico. PR42 non produce un test report e non introduce publication
policy o artifact downstream.

Il facade preesistente `app.rule_packs` usa import eager, inclusi moduli downstream. Il
nuovo boundary non li invoca né li orchestra e non dipende dai loro risultati. Una
conversione del facade a import lazy è un refactoring trasversale fuori da PR42.
