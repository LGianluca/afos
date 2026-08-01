# ADR-015 — Rule Pack Release Registry & Active Resolution v0

- Stato: Accepted
- Data: 2026-08-01

## Contesto

La publication release produce artifact integri, ma un `ExecutableRulePack` non è per
questo registrato o attivo. Il runtime e la Pre-Eligibility API non devono affidare al
chiamante la scelta arbitraria della release. Serve un kernel separato che, ricevuto
uno snapshot attendibile da un futuro adapter server-controlled, risolva una sola
release per misura, versione e data di valutazione.

## Decisione

Introduciamo la funzione pura `resolve_executable_rule_pack`, con input immutabili
`RulePackReleaseRegistryV0` e `RulePackReleaseResolutionRequestV0`. Ogni registry
entry contiene metadata completi, intervallo inclusivo, stato `ACTIVE|INACTIVE`, il
`RulePackRelease` completo e l'`ExecutableRulePack` completo. `active_from` non può
precedere la data UTC di `released_at`: poiché la risoluzione ha granularità
giornaliera, release e attivazione possono condividere lo stesso giorno UTC. In questo modo il
boundary può rivalidare autonomamente release, transizioni, provenance anchor,
catalogo, singole regole, pack e binding incrociati.

La state machine è chiusa:

- `RESOLVED`: una sola entry attiva coincide; pack e resolution record sono presenti;
- `NOT_FOUND`: nessuna entry attiva coincide; è presente solo un record auditabile
  che lega registry, richiesta, reason code e digest domain-separated;
- `BLOCKED`: input incoerenti o più entry applicabili; sono presenti solo finding
  statici, bounded e ordinati.

L'ambiguità non applica priorità, timestamp di pubblicazione o fallback “più recente”.
Più entry applicabili producono `AMBIGUOUS_ACTIVE_RELEASE`. Una sovrapposizione
globale non applicabile alla richiesta produce invece
`ACTIVE_RELEASE_INTERVAL_OVERLAP`, perché segnala un'incoerenza del registry e non
una falsa ambiguità della richiesta. Le entry inattive non partecipano alla
risoluzione.

Entry, snapshot, resolution record e not-found record hanno hash distinti, SHA-256
domain-separated su JSON canonico AFOS e proiezioni esplicite. Il resolution record
lega registry, entry, richiesta, data, release, provenance e pack selezionato; il
not-found record lega registry, richiesta, data e reason code anche in assenza di un
pack.

Oltre alle 1.000 entry massime, il boundary accetta al massimo 100 executable rule
entry cumulative. Il preflight controlla la lunghezza della tuple registry prima di
iterarla, poi verifica le lunghezze di transitions ed executable entries, la loro
uguaglianza e la somma cumulativa prima di ispezionare gli elementi. Ogni uscita per
limite o incoerenza precede round-trip JSON, hashing e costruzione dei record.

## Conseguenze

Il resolver non usa clock, filesystem, rete, database, environment, random o stato
globale; non chiama Rule Engine, test runner, policy, approval, release builder o
runtime evaluation. Non modifica la Pre-Eligibility API né il Rule Pack Piemonte.

Gli hash, incluso quello del not-found record, provano integrità e binding, non
autenticità esterna. Una modifica coerentemente ri-hashata rappresenta un record
diverso e deve essere confrontata con registry e richiesta attesi. Il v0 assume che lo
snapshot sia consegnato da un futuro adapter server-controlled, responsabile di
persistenza, autorizzazione tenant-scoped, distribuzione e autenticazione della fonte.
Firme, revoca, rollback e lifecycle operativo restano fuori perimetro.
