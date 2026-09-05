# Piano Conversation LLM Slice v0 — implementazione e verifica

Base: origin/main `17ae728674d70fbce66b184e5da60e9f15ab83d8` (merge commit PR #71).
Branch: `feat/conversation-llm-slice-v0`.

## Aggiornamento dopo la revisione #72

Merge commit `269329233f26a60c714e1d1b46acb55f4703e842`.
**implementazione e test offline completati; smoke live pendente**.
Esito della revisione, CI finale e nuovo contratto:
[report ricerca opportunità](opportunity-research-v0-report.md).
Il prossimo blocco è la ricerca documentata; Rule Engine e dossier governato seguono.
Le note di implementazione qui sotto descrivono la consegna originaria e le sue
verifiche storiche; le indicazioni precedenti sul prossimo passo sono superate
dalla [roadmap aggiornata](../roadmap.md).


## Stato implementazione

Implementati UI persistente, turni/tentativi, port LLMProvider e adapter OpenAI
Responses, configurazione opzionale, migration 0009, contratti/API/BFF e smoke live
separato. Dettagli e limiti: [architettura](../architecture/conversation-llm-slice-v0.md),
[ADR-055](../adr/ADR-055-conversation-llm-provider-boundary.md).

Verifiche locali: conversazioni + boundaries 252 passati con PostgreSQL 17;
identity/projects/runtime/boundaries iniziali: 851 passati, 7 skip Windows per
primitive secure dir-fd, quattro baseline OpenAPI aggiornate e ricontrollate.
Ultimo blocco conversations/runtime: 306 passati, 7 skip Windows; corretta anche la
baseline del conteggio schemi readiness, poi 64 test readiness/HTTP passati.
Typecheck, build, BFF e mutations passati. Browser Playwright su build produzione,
backend sintetico: creazione/invio/errore/retry/reload/ripresa progetto; screenshot
desktop/mobile ispezionati. Full suite API riservata alla CI della PR.
La CI della base 33979196135 è SUCCESS su 17ae728.
Smoke LLM reale non eseguito: configurazione modello/chiave e API/sessione live
assenti; nessuna richiesta di segreti in chat. Nessun merge/deploy/VPS.

Precisazioni rispetto alla proposta: nessun metodo tool eseguibile in v0; il ruolo
è riservato nel DB/contratto, il provider resta testo-only. Anche tentativi rifiutati
per configurazione assente vengono identificati e consumano uno dei tre tentativi,
così il replay della chiave resta stabile. Downgrade rifiutato per qualsiasi turno,
oltre ai messaggi server, per conservare anche audit di fallimenti. Playwright è
una dipendenza solo dev. Overlay compose opzionale rende esplicito l'egress API;
Caddy concede 75 secondi soltanto al percorso di generazione.

Le sezioni seguenti conservano il piano originale e la sua motivazione; gli stati
"proposto" e "mancante" descrivono la preparazione, superata dal riepilogo sopra.

## Esito revisione #71

HEAD `60becef468b0524a4deb1d7ca26ee5496298af04`, base `d5e7b36` invariati;
API/web SUCCESS nel run 33977462159, nessuna review/commento bloccante.
Revisione di service, adapter, UoW, schema, router, BFF e migration: nessun finding
bloccante. Creazione correlata in una UoW, rollback comprensivo del progetto;
lock Project riutilizzati, chiavi persistenti e hash divergente -> 409; sequenza
per conversazione con cursore scoped; principal/tenant/autore verificati;
ruolo user imposto da schema e DB; downgrade messaggi prima di conversazioni.
Nessun logging del contenuto nei percorsi applicativi; SQL echo non abilitato.
JUnit: 3552 passati, 2 skip estranei a conversazioni/PostgreSQL. Eseguiti tutti i
42 test conversazioni, inclusi 6 PostgreSQL, e upgrade/downgrade reale.
Nessuna suite rilanciata durante la revisione. #70 resta aperta e non integrata.
CI automatica del merge: run 33979196135 avviato da push; nessun trigger manuale.

## Flusso minimo e file reali

1. Home `apps/web/src/app/(modules)/page.tsx` e
   `apps/web/src/lib/components/navbar/navbar.tsx`: sostituire soltanto gli ingressi
   conversazioni indisponibili con Nuova conversazione. Riutilizzare
   `lib/data/serverTenantContext.ts`: tenant assente -> stato esplicito, senza
   creare automaticamente organization/workspace. POST /conversations con chiave
   stabile e project_id omesso crea il progetto; navigazione usando gli ID restituiti.
2. `apps/web/src/app/(modules)/projects/[projectId]/page.tsx` e
   `lib/components/projectDetail/projectDetail.tsx`: elenco paginato delle
   conversazioni e creazione nel progetto. Nuova pagina proposta
   `app/(modules)/projects/[projectId]/conversations/[conversationId]/page.tsx`
   con verifica del collegamento progetto/conversazione e componente
   `lib/components/conversationWorkspace/conversationWorkspace.tsx`.
3. Estendere `lib/api/afosApiClient.ts`, `lib/data/serverAfosApi.ts`; aggiungere
   `lib/types/api/conversations.types.ts`. Riutilizzare `lib/api/mutationController.ts`,
   `MutationAlert`, `lib/i18n/locales/it.ts`. Testo renderizzato con escaping React;
   stati separati: invio non confermato, salvato, generazione in corso, completata,
   fallita. In caso di rete incerta conservare la chiave, ricaricare stato/cronologia;
   mai inviare automaticamente una seconda copia del testo.
4. Aggiungere al router `apps/api/app/api/v1/routers/conversations.py`:
   POST /conversations/{id}/turns (content + idempotency_key),
   POST /conversations/{id}/turns/{turn_id}/attempts (idempotency_key),
   GET /conversations/{id}/turns (paginato, stato recuperabile dopo reload).
   Tutti sotto il prefisso tenant esistente. Primo POST conferma subito il messaggio
   salvato; il secondo attende una generazione non streaming. Duplicato in esecuzione
   restituisce lo stato corrente senza seconda chiamata; i GET non generano.
   Aggiornare schemi, OpenAPI, snapshot e allowlist/validazione in
   `apps/web/src/app/api/afos/[...path]/route.ts`. Preservare POST /messages user-only.

## Turno, transazioni e recupero

Nuovo `apps/api/app/services/conversation_orchestrator.py`, con port e adapter DB
in `services/conversations.py` e `db/conversations.py`:

- UoW breve A: autorizzare, verificare idempotenza/assenza di turno attivo, salvare
  messaggio user e turno PENDING atomicamente. Riutilizzare primitive interne della
  transazione; non annidare il metodo pubblico save_user_message con un altro commit.
- UoW breve B: claim del tentativo RUNNING, token univoco e scadenza; congelare
  sequenza massima del contesto, versione del prompt e configurazione del modello.
  Leggere cronologia autorizzata con budget esplicito; nessuna memoria del provider
  come fonte primaria e nessuna troncatura silenziosa del contesto.
- Chiamata provider dopo chiusura UoW, con I/O asincrono; eseguire le operazioni
  SQLAlchemy sincrone fuori dall'event loop. Nessuna transazione durante la rete.
- UoW breve C: riverificare autorizzazione/stato progetto e token/scadenza del claim;
  salvare una sola risposta assistant e SUCCEEDED insieme, oppure FAILED con codice
  statico. Risposte tardive di tentativi scaduti non possono effettuare il commit.
- Un solo turno PENDING/RUNNING per conversazione, imposto anche da indice parziale
  UNIQUE. Gli altri invii ricevono 409 e restano nel composer; stessa guardia per
  POST /messages, per non aggirarla. Conversation differenti restano indipendenti,
  salvo la granularità conservativa dei lock Project ereditati.
- Timeout provider/configurazione, limite output e deadline del tentativo espliciti;
  budget BFF maggiore del deadline applicativo. Retry SDK disabilitato: errori
  temporanei rendono disponibile un retry esplicito con nuova chiave tentativo;
  replay della stessa chiave non rilancia. Limite tentativi e attesa per rate limit.
- Crash/disconnessione: il messaggio rimane salvato; GET mostra il tentativo scaduto
  come recuperabile. POST attempts invalida il vecchio claim sotto lock e riparte.
  Nessuna coda/background task richiesta: il client attiva la chiamata e può
  riprenderla dopo reload. Non si promette esecuzione autonoma a browser chiuso.
- Se dopo FAILED viene accettato un turno successivo, il retry del vecchio turno è
  rifiutato (409): evita risposte inserite fuori ordine. Il messaggio originario
  resta nella cronologia. Unicità della risposta garantita localmente; un timeout
  ambiguo può comunque comportare una seconda chiamata/costo presso il provider.

## Migration proposta e ruoli

Nuova Alembic dopo `20260905_0008`; aggiornare `db/models/conversations.py` e registry.
Aggiungere ConversationTurn e ConversationTurnAttempt: input_message_id unico,
collegamenti scoped, attore richiedente, stati, chiavi tentativo, numero tentativo,
claim token/deadline, error code, prompt/config version, provider/model richiesto e
risolto, request ID e usage minimi. Chiave tentativo UNIQUE(turn_id, idempotency_key).
Risposta assistant UNIQUE(turn_id) tramite indice parziale; sequencing sotto lock.

Sostituire CHECK role=user con user/assistant/tool e vincoli di provenienza:
user -> created_by_user_id obbligatorio; assistant/tool -> autore umano nullo,
turno/tentativo e produttore server obbligatori. L'attore che ha avviato il turno
resta nel turno, senza attribuirgli falsamente la paternità della risposta.
`MessageRead` deve rappresentare il ruolo effettivo: oggi lo fissa a user e `_public`
lo esclude. `SaveUserMessageRequest` rimane invariato e vieta role/author.
Metodi interni distinti per risposta assistant e risultato tool; nessuna route
pubblica per questi ruoli. Il provider non può dichiarare un risultato tool.
Nessun messaggio system client; istruzioni server versionate fuori dalla cronologia.
I vecchi messaggi user restano validi senza backfill di turni inventati.
Downgrade non deve cancellare risposte: fallire esplicitamente se esistono dati
server incompatibili con il vecchio schema, documentando il limite di rollback.

## Provider e punto successivo per tool/artefatti

Nuovo port `apps/api/app/services/llm_provider.py` (LLMProvider, input/output tipizzati)
e `apps/api/app/adapters/openai_llm.py`; prima implementazione con SDK Python
ufficiale e Responses API, store=false e cronologia AFOS esplicita. Validare output,
refusal/incomplete e limiti; nessuna risposta assistant simulata per errori.
Riferimento ufficiale: https://developers.openai.com/api/reference/python/resources/responses/methods/create

Configurazione in nuovo `api/lib/llm_config.py`, collegata da `main.py` e
`api/lib/runtime_state.py`: AFOS_LLM_PROVIDER, AFOS_LLM_MODEL obbligatorio senza
modello predefinito, OPENAI_API_KEY e timeout/budget server-side. Esempi solo vuoti
in .env.example; feature non disponibile quando la configurazione manca, mentre
persistenza e lettura restano funzionanti. SDK pinned in apps/api/pyproject.toml
con motivazione/ADR del boundary; nessuna dipendenza aggiunta in questa preparazione.
Log solo ID, durate e codici statici, senza prompt/output/cookie/credenziali.

Subito dopo questa slice: inserire un dispatch allowlisted fra risultato provider e
finalizzazione del turno, con servizi iniettati, non accesso diretto LLM a DB/rete.
`services/governed_evaluation.py::get_form/evaluate` è il boundary concreto per
fatti/evidenze e Rule Engine: richiede già project+dossier e snapshot autoritativo.
`services/intake.py::create_dossier/get_dossier` è il boundary dei dossier esistenti.
Non creare dossier fittizi per soddisfarlo: il prossimo contratto dovrà esplicitare
richiesta dell'artefatto, legame conversation/turn/dossier e persistenza del risultato
(snapshot ID/hash e versioni). L'attuale risultato di evaluate non costituisce da
solo un archivio persistente degli artefatti. Rilascio esterno sempre umano.
Nessun tool loop, multi-agent, event bus o memoria vettoriale in questa slice.

## Test e primo smoke reale

- PostgreSQL: migrazione con messaggi v0 esistenti, vincoli ruoli/provenienza,
  rollback, due browser/worker concorrenti, replay, timeout/claim scaduto, risposta
  tardiva, crash dopo provider prima del commit, una sola risposta persistita.
- Provider fake: assert nessuna UoW aperta durante generate; output/refusal/incomplete,
  rate limit, timeout, configurazione assente, errori/log sanitizzati, budget contesto.
- HTTP/BFF/UI: spoofing role/autore/tenant, stato salvato distinto da generazione,
  refresh/retry senza doppio user, ordine della cronologia, failure/recovery,
  nuova conversazione senza dossier, ripresa dal progetto e accessibilità.
- Harness: conversations + identity/projects/runtime/boundaries; estendere la mappa
  per i nuovi file. Typecheck/build/BFF/mutations; full suite solo CI con PostgreSQL.
- Smoke provider live separato in apps/api/scripts, fuori dalla suite ordinaria,
  esplicito e con dati sintetici. Mancano oggi UI, orchestratore, provider, schema
  server-message e stati/recupero. Per provarlo occorreranno poi modello configurato
  e credenziale sul server, nessuna chiave in chat. Nessuna chiamata live ora.

Il risultato sarà un primo smoke chat LLM persistente. Per alpha restano raccolta
strutturata, valutazione deterministica collegata al dialogo e dossier tracciabile
con revisione/rilascio umano.
