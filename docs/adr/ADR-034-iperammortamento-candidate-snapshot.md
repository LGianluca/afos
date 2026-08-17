# ADR-034 — Iperammortamento Candidate Snapshot

## Stato

Accepted

## Contesto

Il Rule Pack `IT.NAT.IPERAMM2026@0.3.0` dispone già di fonti, interpretazioni, regole e
128 casi validati. Il core generico può costruire in memoria un candidate, ma manca un
entrypoint operativo che vincoli la generazione all'esatto catalogo della misura senza
anticipare runner o publication.

## Decisione

Introduciamo un boundary misura-specifico sopra il candidate core generico. Il boundary
pinninga identità, hash, cardinalità, provenance, mapping, warning ed evidence policy,
chiama `prepare_candidate` una sola volta e rivalida l'outcome prima di restituirlo.
La CLI valida la root prima e dopo l'unico caricamento documentale, richiede due draft
identici e cross-binda il secondo risultato ai byte già caricati. Questa doppia
osservazione non introduce locking né atomicità assoluta del filesystem. Il boundary
richiede anche identità pack coerente tra validation report e manifest.

`candidate_id`, `created_at` e `created_by` sono input umani espliciti. Non vengono usati
clock, UUID o default. La CLI riceve gli stessi input ed emette l'outcome come JSON
canonico UTF-8 esclusivamente su stdout.
Il payload viene completato prima della singola scrittura logica; un'eccezione o uno
short-write produce exit non zero e tenta un errore statico su stderr, senza ulteriori
scritture stdout. Byte eventualmente già accettati dal transport non sono ritirabili.

La decisione è candidate-only: nessun runner, policy evaluator, readiness, approval,
release, registry, runtime o dossier viene invocato. Nessun artifact generato viene
committato o scritto automaticamente.

Il facade `app.rule_packs` mantiene import eager preesistenti, inclusi moduli
downstream. Il boundary PR42 non li invoca, non li orchestra e non dipende dai relativi
risultati. Rendere lazy il facade è un refactoring trasversale fuori perimetro.

## Conseguenze

- stessi byte e metadata producono output e hash identici;
- ogni scostamento dal golden Iperammortamento blocca in modo chiuso;
- `READY_FOR_TEST` non equivale ad approval o pubblicabilità;
- la persistenza eventuale resta esterna al boundary;
- il core generico, i modelli e il Rule Pack non vengono modificati.

## Non-obiettivi

Non rientrano in PR42 esecuzione dei test, publication policy, governance di approval,
release, registry, runtime, dossier, API HTTP o frontend.
