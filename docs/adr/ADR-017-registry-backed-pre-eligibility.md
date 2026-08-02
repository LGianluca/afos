# ADR-017 — Registry-Backed Pre-Eligibility v0

- Stato: Accepted
- Data: 2026-08-02

## Contesto

La prima API di pre-ammissibilità accettava snapshot ed `ExecutableRulePack` dal
client. Anche con hash e cross-binding validi, questo permetteva al chiamante di
scegliere arbitrariamente quale release valutare e non dimostrava che il pack fosse
attivo nel registry controllato dal server.

## Decisione

Il body pubblico contiene soltanto la `PreEligibilityCaseSnapshot`. Una dependency
server-controlled fornisce un `RulePackReleaseRegistryV0`; non sono ammessi fallback
client-controlled, stato globale mutabile o letture implicite di environment,
filesystem, rete e database.

Il nuovo coordinator puro costruisce la resolution request esclusivamente dalla
misura, versione e evaluation context dello snapshot, chiama una volta il resolver e
rivalida separatamente outcome, record e pack. Solo un risultato `RESOLVED` pienamente
cross-bound può raggiungere una singola chiamata al workflow preesistente. Gli stati
pubblici sono `COMPLETED`, `NOT_FOUND` e `BLOCKED`; nessun percorso bloccato conserva
artifact parziali.

Lo status dichiarato dal resolver non è considerato sufficiente. Sul registry già
prevalidato il coordinator ricostruisce autonomamente e in modo bounded:

- le entry applicabili, richiedendo stato `ACTIVE`, misura e versione esatte e
  inclusione di `as_of` nell'intervallo chiuso `[active_from, active_to]`;
- l'assenza di overlap inclusivi tra intervalli `ACTIVE` della stessa misura e
  versione, anche quando l'overlap è estraneo alla richiesta corrente.

`RESOLVED` è accettato soltanto con una singola entry applicabile e se ID e hash
dell'entry coincidono con il resolution record. `NOT_FOUND` è accettato soltanto con
zero entry applicabili. In presenza di overlap globale, soltanto un outcome
`BLOCKED` è semanticamente accettabile. Questa verifica non richiama il resolver e
non importa helper privati dal registry core.

`NOT_FOUND` è un esito HTTP 200 auditabile, non un errore né un invito al fallback.
Registry incoerenti restituiti dal provider e provider assenti o ostili sono errori
interni statici HTTP 500. Le request legacy con `executable_rule_pack` sono rifiutate
come extra: la modifica `/v0` è intenzionalmente breaking.

## Conseguenze

La selezione della release è sottratta al client e rimane riproducibile. I digest
provano integrità e binding, non autenticità: una sostituzione coerentemente re-hashata
richiede ancora una root of trust esterna.

Restano intenzionalmente fuori scope persistenza, tenant authorization, firma,
revoca, rollback e deployment. Il registry core, il Rule Engine e i workflow
editoriali non vengono modificati.
