# ADR-036: boundary publication readiness Iperammortamento

- Stato: Accepted
- Data: 2026-08-17

## Contesto

PR42 produce la candidate governata e PR43 produce l'envelope del test runner. Serve
attestare la readiness per revisione umana senza riaprire la root, replicare il runner o
confondere l'attestazione con approvazione, pubblicazione o release. Candidate, envelope
e outcome della publication policy sono dati non fidati, anche quando formalmente
validi e coerentemente re-hashati.

## Decisione

PR43 espone un validator puro che richiede esplicitamente run ID, executed at UTC ed
executed by attesi. Il percorso nominale gli passa i metadata ricevuti dal proprio
boundary; PR44 gli passa gli anchor obbligatori ricevuti dalla CLI. Il validator non
legge filesystem e non chiama runner o policy. Il runner PR43 resta invocato una sola
volta.

PR44 applica, nell'ordine: parsing e round-trip serialized-first; validator PR43
ancorato; anchor candidate/report; invarianti misura-specifiche; una sola chiamata alla
policy generica; round-trip dell'outcome; binding di status, decisione, identità,
metadata, policy e digest; binding integrale evidence-report; fingerprint e round-trip
readiness. Non esiste retry della policy.

L'evidence attesa viene derivata localmente dal report PR43 validato, senza riusare come
unico oracle il builder interno della policy. Il catalogo keyed per rule ID/version lega
ogni conteggio direct, stati e reason code, oltre a status, coverage, aggregate,
candidate/report e pack/misura. La precedenza dei reason code coincide con l'ordine dei
guard: candidate/report identity o digest e scope pack/misura producono
`PUBLICATION_POLICY_BINDING_MISMATCH`; soltanto dopo, cataloghi, conteggi, coverage,
stati, reason code, redistribuzioni ed entry mancanti o aggiuntive producono
`POLICY_EVIDENCE_BINDING_MISMATCH`. Duplicati non rappresentabili dal modello generico
sono bloccati dal round-trip strict, non dal binding successivo.

Solo un outcome `COMPLETED/SATISFIED`, senza finding o violation e integralmente legato,
produce `READY_FOR_HUMAN_REVIEW`.

## Fingerprint governati

- Policy `cdce8988e76b00b55555fbbe98057db22d5c0e7a68e509d9ff3b50a396ad30df`:
  dominio `afos.sha256/v0` / `publication-policy` / `afos.publication-policy/v0`;
  include tutti i campi policy, esclude il proprio digest e non dipende dai metadata.
- Evaluation `dfc6d9d5f8f697c131782edf341352e9fc7702b93fcdc68b9f6f350370d600e1`:
  dominio `afos.sha256/v0` / `publication-policy-evaluation` /
  `afos.publication-policy-evaluation/v0`; include metadata, identità, policy, evidence,
  violation e decisione, ed esclude solo il proprio digest.
- Readiness `95601bef009d9852c68661985effcde24e3c099c1a7aa2e7fcfb73cbbeee0326`:
  dominio `afos.sha256/v0` / `iperammortamento-publication-readiness` /
  `afos.iperammortamento-publication-readiness/v0`; include stato, scope, anchor,
  metadata e digest policy/evaluation, ed esclude il proprio digest e l'outcome generico
  già legato transitivamente.

I golden sono literal locali di acceptance e non vengono importati dai helper di
produzione. Sono stati riprodotti con costruzione separata dei payload nominali,
projection documentata, canonicalizzazione JSON UTF-8 AFOS e dominio dichiarato, quindi
confrontati con il risultato nominale e con il pipe reale. Questo è un livello di
indipendenza dall'oracle di produzione, non una certificazione esterna o indipendente;
non esiste un artifact separato di attestazione. Clock, UUID, path, filesystem e
ambiente non partecipano. Policy non dipende dai metadata di valutazione; evaluation e
readiness dipendono da evaluation ID, timestamp e actor.

Le uguaglianze Pydantic dei round-trip verificano solo stabilità strutturale e di
serializzazione. Non costituiscono confronti digest autorevoli, che rimangono separati
e usano `hmac.compare_digest`.

## Conseguenze

La sequenza PR42 → PR43 → PR44 è riproducibile. PR44 può essere eseguito con working
directory priva del Rule Pack perché consuma soltanto stdin e anchor CLI. Il parser è
bounded a 4 MiB e il trasporto effettua una singola write stdout con diagnostiche
statiche.

Il pipe di acceptance viene eseguito in una copia temporanea controllata e confronta
prima/dopo un inventario completo dei file con SHA-256, con bytecode disabilitato. Non
sono creati o persistiti artifact. Nessun componente di approval, publication,
release, registry, runtime o dossier viene invocato. Readiness resta una precondizione
tecnica per revisione umana. Gli import eager preesistenti non sono modificati; un
cambiamento del contratto generico richiede un ADR separato.
