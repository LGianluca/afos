# ADR — OpenRouter provider v0

Stato: implementato per revisione, 2026-09-07. Appendice paid autorizzata sotto. Base merge #73
e3c626051c85250d1c1ad2d16a9c87b0510c6664. Nessuna inferenza live eseguita.

## Compatibilità verificabile, limiti attuali

Modello iniziale esclusivo: `deepseek/deepseek-v4-flash:free`.
Il [catalogo pubblico](https://openrouter.ai/api/v1/models) non lo elenca alla
rilevazione; la [risorsa endpoint esatta](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4-flash:free/endpoints)
riconosce l'identificativo ma restituisce `endpoints: []`. Fotografia:
[catalog-observation.json](../../evaluation/openrouter/v0/catalog-observation.json).
Non sono confermati endpoint gratuiti attivi, parametri, context/output limit
o capacità effettive di generazione, tools e JSON per questa variante. Non si deducono
capacità da altri modelli o dalla variante a pagamento. Il catalogo non viene
interrogato all'avvio dell'app né nei test ordinari.

## Scelta del protocollo e composizione

[Chat Completions](https://openrouter.ai/docs/api/api-reference/chat/create-a-chat-completion)
con trasporto dedicato `httpx2`: URL fisso, chiave dedicata `OPENROUTER_API_KEY`,
contesto ricostruito dai messaggi persistiti AFOS, nessuna sessione provider.
Le [Responses OpenRouter](https://openrouter.ai/docs/api_reference/responses/overview)
sono stateless e rifiutano store=true/previous_response_id; non vengono usate.
Chat rende esplicite le opzioni OpenRouter senza presumere equivalenza con OpenAI.

`httpx2==2.12.0` era già dipendenza runtime transitiva dell'SDK OpenAI e fissata
nel lock: diventa diretta per il trasporto e il parsing JSON con Decimal dei costi.
Nessuna nuova libreria, cache, router o infrastruttura. Adapter OpenAI e test conservati.
Istruzioni condivise di profilo/confronto estratte in `ResearchDrafting`;
`ResearchRunner`, reader isolato, report, SSRF e controllo citazioni riutilizzati.

`AFOS_LLM_PROVIDER` e `AFOS_RESEARCH_PROVIDER` accettano openai/openrouter;
modelli espliciti server-side, senza default nel loader. OpenRouter v0 accetta solo
slug :free; futuri modelli gratuiti richiedono una scelta esplicita di configurazione.
Esempi e prove usano solo DeepSeek V4 Flash richiesto.

## JSON, strumenti e budget

Default `AFOS_OPENROUTER_STRUCTURED_OUTPUT=json_object`: schema nelle istruzioni
e validazione Pydantic locale obbligatoria. JSON valido non implica conformità allo
schema. `json_schema` è opzionale esplicito con strict=true e require_parameters=true,
da usare solo dopo conferma dell'endpoint; nessuna degradazione o riparazione automatica.
[Structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs).

[Routing provider](https://openrouter.ai/docs/guides/routing/provider-selection):
nessuna lista di fallback, allow_fallbacks=false e prezzi massimi prompt/completion/request
a zero. La risposta deve dichiarare il modello richiesto o lo stesso nome canonico
senza :free; altri modelli sono rifiutati. Nessun suffisso :online.
Plugin web, healing e file-parser disabilitati esplicitamente; policy account che
forzano plugin non sono controllabili da AFOS. Il runbook richiede configurazione
dedicata senza override a pagamento. I mock non certificano i costi effettivi.

Discovery opzionale `AFOS_OPENROUTER_WEB_SEARCH=exa`; default disabled rende
research_available=false, conservando chat e report precedenti. Il server tool
[openrouter:web_search](https://openrouter.ai/docs/guides/features/server-tools/web-search)
è distinto da web_search OpenAI. Una richiesta discovery con max_tool_calls/max_uses,
max_total_results e max_characters finiti, engine Exa esplicito. Niente plugin legacy
o scraping di motori. Usage web osservabile richiesto. Annotazioni solo SearchHit,
mai Source: AFOS acquisisce e verifica i documenti. Zero citazioni utili o usage web
assente producono incomplete_output, non una falsa ricerca vuota completa.

Tariffa documentata Exa auto al 2026-09-07: USD 0.007 per richiesta fino a 10 risultati.
Smoke proposto con una ricerca/tre risultati: stima discovery USD 0.007, oltre a
eventuali altri addebiti del servizio; non è una misura del costo effettivo.
[Limiti account](https://openrouter.ai/docs/api_reference/limits) e disponibilità da
ricontrollare prima del live. Nessun SDK su OpenRouter: un POST, zero retry/redirect HTTP.
Budget del loop hosted distinto; limiti esistenti 45 s/claim/BFF invariati.

## Audit, persistenza ed errori

Migration 0011: JSONB provider_audit opzionale sul tentativo esistente, privato.
Nessuna modifica API/OpenAPI/UI. Modello richiesto/effettivo, upstream disponibile,
request ID, durata, usage e costo USD come stringa Decimal; assenza rappresentata da
null, mai zero assunto. [Usage](https://openrouter.ai/docs/cookbook/administration/usage-accounting).
transport_status riguarda il protocollo; lo stato finale del tentativo/report include
la successiva validazione semantica AFOS. Per ricerca include fasi completate ed errori osservati. Timeout/disconnessione possono
impedire di ricevere usage/costo finale: non si stimano come consumo reale.

Stessi scope, claim e finalizzazione autorizzata; chiamate esterne fuori dalle UoW.
Audit legacy NULL, downgrade rifiuta perdita di audit. CHECK DB 64 KiB, preflight
60000 byte per margine JSONB. Stessa cascade del tentativo; nessun TTL o endpoint audit,
nessuna promessa di cancellazione da backup/provider. Nessun prompt, reasoning,
credenziale o testo d'errore upstream nell'audit/log.

401/402/403, endpoint/capacità assenti e 503 → unavailable; 429 → rate_limited;
timeout → timeout; output troncato → incomplete_output; formato/report non conforme
→ invalid_output. Altri errori sanitizzati. Retry UI esplicito con limite tre tentativi,
stesso messaggio; recupero RUNNING e rifiuto tardivi invariati.

## Verifica

HTTP simulato sul vero client: autenticazione, modello, budget, errori, uso/costo assenti,
JSON/schema, citazioni e assenza fallback. PostgreSQL: factory senza registry,
chat/chiarimenti/ricerca/report/reload, scope/revoca/tardivi, assenza di transazioni durante
ogni chiamata, retry, audit privato e migrazione legacy. Test OpenAI conservati.
[Runbook unico Windows](../runbooks/openrouter-development-smoke.md).


## Aggiornamento autorizzato: stesso DeepSeek V4 Flash 0423 a pagamento

Il catalogo verifica id deepseek/deepseek-v4-flash, canonical slug
deepseek/deepseek-v4-flash-20260423, distinto da 0731/vision/latest.
La sezione iniziale descrive la precedente consegna free; ora gli esempi e lo smoke
usano esclusivamente la variante pagata dello stesso modello.
[Metadata ufficiali registrati](../../evaluation/openrouter/v0/paid-catalog-observation.json).

Endpoint fissato deepinfra/fp8, con tools/tool_choice required, JSON Schema,
max_tokens e reasoning dichiarati. Prezzi verificati: 0.09 USD/M input,
0.18 USD/M output, 0.018 USD/M cache read non assunto. Il connettore autorizza
questo paid id oltre ai modelli free espliciti già ammessi; niente :online/latest,
modelli pagati diversi o fallback. provider.only fissa l'endpoint.
I cap di routing pagati sono 1 USD/M input/output e zero prezzo per request,
distinti dalla tariffa effettiva e da un tetto monetario aggregato.

Reasoning enabled=false/exclude=true: il modello non lo dichiara obbligatorio,
ma non pubblica supports_max_tokens separato. Nessun limite numerico inventato.
Output ricerca limitato a 4000 token per fase, chat 1500 nello smoke;
payload completo limitato a 100000 byte UTF-8 prima dell'HTTP.
JSON Schema vincolante è richiesto esplicitamente nello smoke; validazione locale
e controlli citazioni restano obbligatori. HTTP positivo non certifica il report.

AFOS_OPENROUTER_SMOKE_BUDGET=5-posts-1-search abilita una prenotazione atomica
condivisa da chat/ricerca nel singolo processo: massimo 5 POST e una ricerca,
nessun rimborso su errore/timeout. Non è quota multi-worker/tenant o sistema crediti.
Il launcher locale impone un solo avvio live tramite marker esclusivo, senza reload;
la preparazione non inoltra la chiave e usa solo il database locale sintetico.

Revisione: autorizzazione/tenant, transazioni, report, fonti SSRF, citazioni,
contratti e OpenAI conservati. Nessuna nuova migration o dipendenza.
Prove HTTP e PostgreSQL includono percorso paid con schema e blocco della sesta
richiesta; test launcher provano chiave esclusa e rifiuto del secondo avvio live.
Runbook distingue 5 POST client da passaggi hosted e stima da garanzia monetaria.
