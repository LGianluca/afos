# ADR-032 — Generic Editorial Interpretation Review Application Plan v1

## Stato

Accepted

## Contesto

Il record set `afos.editorial-interpretation-review-record-set/v1` registra una review
completa, inclusi outcome non favorevoli, ma non autorizza né descrive una mutazione del
Rule Pack. Applicare direttamente tali record al manifest confonderebbe review,
application, approval e release e renderebbe impliciti versionamento e provenienza.

## Decisione

Introduciamo il piano effimero e generico
`afos.editorial-interpretation-review-application-plan/v1`. Il boundary è puro e
riceve validazione e documenti del Rule Pack, packet, record set, `plan_id`, target pack
version, `planned_at` e `planned_by`. Non usa filesystem, environment, clock, random,
rete, database o subprocess e non genera decisioni.

Il piano è producibile soltanto per un pack manifest-only ancora interamente DRAFT che
riproduce esattamente il packet e per un record set `COMPLETED` con tutte le decisioni
`APPROVED`. `CHANGES_REQUESTED`, `REJECTED` e cataloghi misti restano record validi, ma
non autorizzano un piano. La causalità chiusa è:

```text
packet.prepared_at <= decision.reviewed_at <= record_set.recorded_at <= planned_at
```

La target version deve essere esattamente il patch successivo, senza modifica di major
o minor. Ogni modifica descrive esclusivamente `DRAFT -> APPROVED`, `reviewed_by` uguale
al reviewer della decisione e `decision_record_id` uguale al `decision_sha256` lowercase.
Il digest content-addressed evita un identificatore arbitrario e conserva il binding
alla decisione completa. Il reviewer top-level del manifest non è interessato.

Il piano usa `afos.sha256/v0`, domain
`editorial-interpretation-review-application-plan`; la preimage copre ogni campo tranne
`application_plan_sha256`. Lo stato unico è
`READY_FOR_DELIBERATE_APPLICATION`, che non attesta applicazione o approval.

La CLI è stdout-only, applica letture JSON ristrette e restituisce `0` per un piano,
`1` per input o failure interni e `2` per input validi ma semanticamente non
producibili. Nessun percorso produce file parziali.

## Conseguenze

- Packet, decisioni e record set v1 restano invariati.
- Il piano non contiene né riscrive il manifest futuro.
- La futura PR38 dovrà deliberare e applicare separatamente un piano verificato.
- Approval del pack, release, registry e runtime restano fuori perimetro.
- Integrità hash non equivale ad autenticazione, firma o trusted timestamp.
