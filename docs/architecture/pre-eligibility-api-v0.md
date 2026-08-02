# Pre-Eligibility API v0

## Responsabilità e contratto

`POST /v1/pre-eligibility/dossiers` riceve un envelope chiuso:

```json
{
  "schema_version": "afos.pre-eligibility-api-request/v0",
  "snapshot": {}
}
```

Il client non può fornire un `ExecutableRulePack`. La rimozione del campo dal body
`/v0` è intenzionalmente breaking: una richiesta legacy che contiene
`executable_rule_pack` è rifiutata con `400 INVALID_REQUEST` per `extra-forbid`.

Il registry proviene esclusivamente da una dependency server-controlled. Il provider
v0 di default non usa environment, filesystem, rete o database e segnala che la
composizione applicativa non ha fornito un registry. Test e composition root devono
iniettarlo esplicitamente; non esiste fallback verso dati del client o stato globale
mutabile.

## Coordinamento applicativo

Il boundary puro
`execute_registry_backed_pre_eligibility_workflow(snapshot, registry)`:

1. esegue exact-type check, preflight bounded e round-trip JSON separati;
2. costruisce la request di risoluzione soltanto da `measure_id`,
   `measure_version` ed `evaluation_context` dello snapshot;
3. invoca una volta `resolve_executable_rule_pack`;
4. rivalida outcome, record e pack e ne verifica tutti i binding con snapshot,
   request e registry;
5. soltanto per `RESOLVED`, invoca una volta
   `execute_pre_eligibility_workflow` con il pack risolto;
6. rivalida l'outcome finale e la coerenza evaluation–dossier–Markdown.

Il coordinator non chiama direttamente Rule Engine, runtime evaluation o workflow
editoriali di candidate, policy, approval e release.

## State machine

- `COMPLETED`: solo resolution record, evaluation, dossier e Markdown coerenti;
- `NOT_FOUND`: solo `RulePackReleaseNotFoundRecordV0`, auditabile e legato a
  registry, misura, versione, evaluation ID e `as_of`;
- `BLOCKED`: solo finding statici, sanitizzati, bounded e ordinati.

Ogni percorso bloccato scarta resolution record, pack, evaluation, dossier e Markdown
eventualmente osservati. Non esistono fallback né artifact parziali. Tutti e tre gli
esiti applicativi usano HTTP 200.

## Trust boundary HTTP

La route legge un body UTF-8 strict di massimo 1.048.576 byte. Rifiuta BOM, root non
object, chiavi duplicate, costanti non finite, JSON trailing e content type diversi
da `application/json` con eventuale `charset=UTF-8`. L'envelope Pydantic è strict,
frozen ed extra-forbid.

Gli errori di trasporto restano `400`, `413` e `415`. Provider assente, incoerente o
ostile, eccezioni interne e outcome applicativi estranei producono `500 INTERNAL_ERROR`
con messaggio statico e nessun artifact. Le risposte includono `Cache-Control:
no-store` e `X-Content-Type-Options: nosniff`; `/health` è invariato.

OpenAPI pubblica la snapshot come unico artifact della request, i tre stati
applicativi e gli errori statici. Tutti i riferimenti locali sono risolvibili.

## Integrità e limiti intenzionali

Digest e round-trip dimostrano integrità e coerenza interna, non autenticità del
registry. Questa slice non aggiunge persistenza, tenant authorization, firma, revoca,
rollback o deployment. Non legge clock implicito e non esegue azioni esterne. La
revisione e il rilascio umano del dossier restano obbligatori.
