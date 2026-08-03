# ADR-025: Piemonte Governed Release Artifacts v1

## Stato

Accettato.

## Contesto

La catena reale `approval-001` termina con un `ApprovalGovernanceOutcome`
`COMPLETED` contenente un solo `ApprovalRecordV1` `APPROVED`. Il record conserva
il binding al final review packet, l'evidence automatizzata verificata e
l'attestazione dell'accountable publisher. La release deve rivalidare questa catena
e il Rule Pack Piemonte senza affidarsi a fixture, clock, environment o naming della
directory.

Gli artifact reali incorporano identità, decisioni e timestamp operativi. Il
repository conserva codice, contratti e test riproducibili, ma non è il sistema di
custodia delle decisioni reali.

## Decisione

Introduciamo `piemonte_publication_release_cli`, un adapter stdout-only che legge la
directory approval con inventory chiusa e letture bounded, verifica il checksum
manifest, applica restricted JSON e rivalida tutti i modelli produttivi. La CLI
ricostruisce con boundary pubblici la catena Rule Pack → upstream envelope → packet →
evidence → rendering → attestation → approval outcome. Soltanto dopo il replay
completo invoca una volta `build_publication_release_v1`.

Il boundary di release conserva il replay governance generico. Quando riceve un
record packet-bound, verifica autonomamente completezza, attori, ruoli, decisioni,
profile, assurance e binding evidence/packet; ricostruisce poi un nuovo
`ApprovalRecordV1` pubblico, ricalcola `approval_record_sha256` con il contratto hash
consolidato, esegue un round-trip JSON e richiede uguaglianza esatta con il record
ricevuto. La rimozione del binding top-level da un record che conserva evidence
packet-bound non attiva fallback verso il percorso generic.

I metadata deliberati sono:

```text
release_id = IT.PIE.VDPMI2026.0.2.1.RELEASE.001
released_by = YEPA_RESEARCH_GIANLUCA_LAMMINO
decision_record_id = IT.PIE.VDPMI2026.0.2.1.PUBLICATION-RELEASE-DECISION.001
```

`released_at` resta un input obbligatorio, senza default, clock o derivazione
implicita, e non può precedere il timestamp del record di approvazione.

`RulePackReleaseV1` conserva le lifecycle transition annidate. Le transizioni non
hanno un ID autonomo. `ExecutableRulePackV1` non ha un executable pack ID separato:
è legato tramite release ID/hash e possiede il proprio digest. Profile
`SINGLE_ACCOUNTABLE_PUBLISHER`, assurance `HUMAN_CONFIRMED` e status `APPROVED` sono
propagati e hash-relevant.

Release e registry restano fasi separate. La release non contiene stato
`ACTIVE|INACTIVE`, `active_from` o `active_to`; intervalli e attivazione appartengono
alla PR successiva.

## Storage e atomicità

Gli artifact reali restano fuori Git e fuori dal Rule Pack, sotto una root operativa
controllata dal chiamante. L'esempio deliberato è
`IT.PIE.VDPMI2026/0.2.1/release-001/`. Ogni output viene prima acquisito in un file
temporaneo nella directory finale, validato, sottoposto a SHA-256 e rinominato
atomicamente. `SHA256SUMS.txt` include soltanto gli artifact `00`–`03`, non se stesso.

SHA-256 dimostra integrità e binding deterministico, non identità dell'attore,
autenticità esterna, firma o trusted timestamp. Questi requisiti richiederebbero un
contratto separato.

## Conseguenze

La CLI non scrive file, non genera registry entry, non configura provider e non
modifica API, runtime, dossier o Rule Pack. Un outcome `RELEASED` rende disponibili
release ed executable pack, ma non costituisce deployment o attivazione.
