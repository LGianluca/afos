# ADR-037: Iperammortamento final review packet v0

- Stato: Accepted
- Data: 2026-08-17

## Contesto

PR42 costruisce il candidate governato, PR43 lo esegue e PR44 produce
`READY_FOR_HUMAN_REVIEW`. Readiness non e' una decisione. Occorre un artifact
immutabile sottoponibile al futuro accountable publisher senza riaprire il Rule Pack,
rieseguire runner o policy o inventare provenance assente.

PR44 non espone direttamente i metadata di creazione candidate ed esecuzione runner,
il catalogo completo delle suite o i 128 risultati. Ricevere anche PR43 o estendere
PR44 allargherebbe il contratto e creerebbe una seconda sorgente operativa.

## Decisione

PR45 consuma esclusivamente l'intero outcome PR44 e lo incorpora nel nuovo
`IperammortamentoFinalReviewPacketV0`. Nessun dato PR42/PR43 assente viene ricostruito,
duplicato o accettato dalla CLI. La provenance disponibile resta legata dalla
struttura PR44, dalle identita' e dai sette fingerprint candidate, artifact set,
report, execution vector, policy, evaluation e readiness.

PR44 espone un validator pubblico puro e il proprio builder lo riusa dopo l'unica
esecuzione della publication policy attraverso lo stesso helper completo, senza
bypass, token o trusted mode. Il validator lega l'evidence a un oracolo letterale
immutabile dell'intero corpus PR43 approvato, oltre ai fingerprint governati. PR45
invoca quel validator una volta, confronta separatamente i sette SHA-256 con
`hmac.compare_digest`, verifica metadata e governance, costruisce il packet, esegue
strict round-trip e rivalida digest e binding. La policy statica attesa puo' essere
costruita deterministicamente per il confronto, ma non viene mai eseguito
`evaluate_publication_policy` nel boundary PR45.

PR45 usa ventuno call site espliciti: sette expected -> golden, sette outcome PR44 ->
expected e sette packet -> outcome. Non usa tuple, `zip`, `any` o loop posizionali
per associare digest e reason code; ogni anchor ha il proprio guard e reason code,
mentre ogni binding del modello ha un messaggio statico specifico. I test confrontano
una guard-map locale per fase, nome, digest, actual, expected e reason code, oltre ai
multiset secondari.

Il builder PR44 conserva il gate pre-policy necessario a bloccare candidate, artifact
set, report ed execution vector ostili prima dell'unica valutazione. Il full helper
post-costruzione e pubblico e' invece autonomo rispetto a quel percorso e rivalida
l'outcome serializzato. Ogni digest autorevole usa un confronto individuale
`hmac.compare_digest` collegato al proprio guard; non sono ammessi concatenazioni,
fallback strutturali o confronti compensativi. Il multiset nominale del builder e':
candidate 16, artifact set 6, test report 13, execution vector 3, policy 12,
evaluation 9 e readiness 2. Gli incrementi rispetto al call graph precedente
derivano dai due boundary sostanziali, non da mantenimento artificiale dei conteggi.

La guard-map PR44 e' nominata e chiusa per fase: `pre_policy_anchor` contiene
`expected_candidate_sha` e `expected_report_sha`; `pre_policy_golden` contiene i
quattro golden candidate, artifact set, report ed execution vector;
`post_policy_binding` contiene i quattro binding evaluation/evidence verso candidate
e report; `full_validator` contiene cinque golden/expected e sei binding autonomi
candidate, report, policy ed evaluation. Ogni call site ha il proprio reason code e
passa una sola volta dall'helper constant-time; i validator strutturali dei modelli
generici non fanno parte di questa mappa.

Il saldo R2 descrive il call graph reale: candidate `14 -> 16` e report `11 -> 13`
sommano tre guard autonomi del full validator e rimuovono un confronto duplicato e
irraggiungibile in `_policy_evidence_bound`; artifact set `5 -> 6` ed execution vector
`2 -> 3` aggiungono ciascuno il proprio golden full-validator; policy `11 -> 12` e'
il saldo della validazione autonoma; evaluation e readiness restano invariati. I due
binding eliminati da `_policy_evidence_bound` confrontavano evidence con lo snapshot
derivato dallo stesso report dopo che `post_policy_binding` aveva gia' confrontato
evidence con candidate/report validati. Il guard precedente avrebbe avuto reason
`POLICY_EVIDENCE_BINDING_MISMATCH`, ma non era raggiungibile per quella divergenza;
il guard individuale anticipato conserva `PUBLICATION_POLICY_BINDING_MISMATCH`. Il
full validator aggiunge il binding evidence -> outcome -> golden. Non viene ridotta
alcuna protezione pre-policy o post-policy e non vengono ripristinati confronti
ridondanti per alterare i conteggi.

Il validator pubblico autonomo ha multiset candidate 4, artifact set 1, test report
4, execution vector 1, policy 4, evaluation 3 e readiness 1. La guard-map, non il
saldo globale, e' la prova autorevole contro rimozioni e duplicazioni compensative.

Il profilo dichiarato e' `SINGLE_ACCOUNTABLE_PUBLISHER`, con assurance richiesta
`HUMAN_CONFIRMED`, accountable publisher umano
`YEPA_RESEARCH_GIANLUCA_LAMMINO` e reviewer automatizzato designato
`YEPA_RESEARCH_LLM_REVIEWER`. Questi campi non registrano attivita' di review.
`prepared_by` identifica esclusivamente il packet creator.

Il packet non ha un proprio status top-level e conserva il
`READY_FOR_HUMAN_REVIEW` PR44. L'outcome integrale mantiene anche il suo stato tecnico
interno di policy `COMPLETED`, che non e' uno stato del packet o una decisione. PR45
non costruisce automated evidence, human attestation o approval record. PR46 sara'
responsabile di questi tre artifact e della decisione umana esplicita; publication,
release, registry, runtime e dossier restano ulteriori boundary separati.

Il digest usa `afos.sha256/v0`, artifact type
`iperammortamento-final-review-packet`, schema
`afos.iperammortamento-final-review-packet/v0` e projection di tutti i campi salvo il
digest stesso. L'outcome PR44 completo e tutti i metadata partecipano al fingerprint.

## Conseguenze

- la catena PR42 -> PR43 -> PR44 -> PR45 resta serialized-first e riproducibile;
- PR45 non dipende dal cwd, dal filesystem, da rete, database, clock o random;
- la CLI e' stdin-only, bounded a 4 MiB e usa una singola write stdout bounded a
  16 MiB;
- il parser rifiuta duplicate key e numeri non interi e applica budget massimi di
  profondita' 32 e 20.000 nodi prima della validazione Pydantic; la root e' al
  livello 1, container e valori contano come nodi e le chiavi object sono escluse;
- l'outcome PR44 nominale misura profondita' 8 e 371 nodi;
- guard e reason code seguono un ordine chiuso; mutation mirate coprono helper,
  evidence, budget, timestamp, parser e binding, e i codici morti sono rimossi;
- test coerentemente re-hashati provano l'oracolo evidence, i binding strutturali e i
  guard governance senza dipendere da Literal o hash stale;
- i side effect vietati sono verificati sul call graph dopo import sostituendo a
  runtime i simboli plausibili effettivamente risolti; questa prova non pretende di
  coprire universalmente ogni primitiva filesystem o rete Python;
- failure e diagnostiche sono statiche e fail-closed;
- hash e anchor provano integrita' e binding, non identita' o firma;
- nessun artifact viene persistito;
- i modelli governance generici e il workflow Piemonte restano invariati;
- gli import eager preesistenti restano un limite storico, senza nuovi side effect;
- qualsiasi esigenza futura di metadata PR42/PR43 assenti richiedera' un nuovo ADR e
  non potra' essere soddisfatta reinterpretando questo packet.
