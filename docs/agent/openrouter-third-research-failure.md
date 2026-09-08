# Terzo tentativo ricerca: HTTP 200, risposta discovery rifiutata

Aggiornamento successivo: [verifica del contratto ufficiale](openrouter-discovery-response-contract.md).
Il conteggio è opzionale; il probe ora ammette conteggio sconosciuto solo con
attestazione strutturata e limiti richiesti invariati. Le conclusioni seguenti
descrivono il comportamento del runtime storico, non il connettore corretto.

Runtime verificato (HEAD e hash del modulo caricato):
`edf1eefecb5aa17a926e3840808d62e26669704b`.
Conversazione 4a1fc5f6-d551-4849-b206-33fdd6526348, turno
8991625b-faae-48c2-b5c3-db49046defb1, tentativo **3**
31b20b84-d069-4298-b10c-ffb607cd1fab, prompt opportunity-research-v0.2.
Claim 2026-09-08 08:28:23.624368 UTC, finalizzazione 08:29:26.042259 UTC,
durata totale **62,417 s**, FAILED/incomplete_output. Deadline 08:34:18 UTC,
non raggiunta. Nessun timeout rilevato.

| Fase | Raggiunta/esito | Durata HTTP | POST / ricerca locale |
| --- | --- | ---: | ---: |
| Profilo | Sì, HTTP 200; schema e provenienza superati | 15,887 s | 1 / 0 |
| Discovery | Sì, HTTP 200; corpo completo, rifiuto applicativo incomplete_output | 46,499 s | 1 / 1 prenotata |
| Fonti | Non raggiunta | — | 0 / 0 |
| Report | Non raggiunto | — | 0 / 0 |

Turno esaurito, tre tentativi persistiti. Nessun report o research_audit di
report; provider_audit conserva le due chiamate. Profilo live non salvato.
Un solo messaggio user originale, nessuna risposta assistant nella conversazione.
Zero turni PENDING/RUNNING. Nessuna attività locale residua del tentativo.

## Correlazione e dettagli disponibili

API openrouter_call e audit SQL coincidono per request ID, HTTP e durata.
BFF POST attempts HTTP 200 in circa 62 s: trasporto dell'esito applicativo
fallito, non successo della ricerca.

- Profilo: StreamLake, modello deepseek/deepseek-v4-flash; input_bytes=4827,
  response_bytes=2744, response_complete=true, 937 input / 602 output,
  0 reasoning; costo USD 0.000189705446.
  ID gen-1788856103-JDz4hCNE1JORhyGAwEcr.
- Discovery: requested_endpoint=streamlake/fp8, modello risolto
  deepseek/deepseek-v4-flash; input_bytes=1559, response_bytes=8509,
  response_complete=true. 2983 input / 1537 output, 0 reasoning;
  costo nella risposta USD 0.0074822470156000005.
  ID gen-1788856118-AjLdDjDbRqzhOq79FDQA; web_search_requests=null.
  Nessun codice errore HTTP/upstream o Retry-After acquisito: risposta HTTP 200.
- L'audit della risposta discovery riporta upstream_provider **OpenAI**.
  Il GET read-only della generazione esistente riporta invece provider_name
  **StreamLake**, modello deepseek/deepseek-v4-flash-20260423, streamed=false,
  generation_time=44972 ms, finish_reason/native_finish_reason=null,
  contatori e total_cost=0, num_search_results/num_tool_results=null.
  Sono metadati discordanti: non sostituire lo storico, non dedurre un cambio
  modello/provider o una richiesta gratuita. Il GET non recupera il corpo.

Totale costi delle due risposte: USD 0.0076719524616000005. Il costo e la
dimensione della risposta non provano il numero di ricerche Exa, né la presenza
di testo assistant completo o di citazioni valide. Il corpo non fu conservato.

## Causa dimostrata e limite preciso

Il costruttore eseguito usa **tool_choice=auto**: hash adapter identico al
manifest di startup, assert runtime auto superato, unico ramo searches>0.
Non è una cattura integrale del payload storico. Non è un altro 404 e non si
attribuisce questo fallimento al precedente required non supportato.

Il rifiuto nasce in OpenRouterClient.complete, prima che discover elabori le
annotazioni: transport_status=FAILED nel suo audit. Solo due rami producono
incomplete_output in quel percorso HTTP 200:

1. finish_reason diverso da stop;
2. conteggio usage.server_tool_use.web_search_requests mancante/invalido,
   zero o superiore al limite.

Qui il conteggio è **None**, quindi il secondo guard non può essere soddisfatto.
Non è possibile sapere se il primo guard abbia interrotto prima: finish_reason
non fu registrato e il GET successivo non lo restituisce. Non affermare che
fosse stop, length o null nel corpo storico. None non distingue campo assente,
null, tipo non intero, oggetto malformato o numero fuori intervallo.
Non è dimostrato un difetto di traduzione del conteggio da correggere: la
[documentazione ufficiale](https://openrouter.ai/docs/guides/features/server-tools/web-search)
indica ancora usage.server_tool_use.web_search_requests. Nessun alias inventato,
deduzione dal costo o bypass delle evidenze introdotto.

## Correzione diagnostica, senza indebolire l'accettazione

Prima erano scartati finish_reason/native_finish_reason, forma dei contenitori
usage/server_tool_use/conteggio e metadati delle annotazioni. Tutti finivano
sotto incomplete_output senza identificare il guard. Ora si conservano:

- requested_tool_choice ricavato dalla richiesta costruita;
- finish_reason e native_finish_reason da enum chiusa, altrimenti other/missing/null;
- tipi dei tre livelli usage, tipo e lunghezza del contenuto, tipo e numero
  delle annotazioni: solo enum, conteggi e null, nessun testo o URL;
- validation_error_code distinto per finish_reason_not_stop,
  search_usage_missing_or_invalid, search_not_executed,
  search_usage_exceeds_limit, discovery_no_https_citations e
  discovery_invalid_annotations.

Il riepilogo strutturale è a chiavi fisse, verificato sotto 512 byte. Restano i
limiti del corpo HTTP e dell'audit. Nessun prompt, risposta, argomento tool,
chiave arbitraria, header integrale o testo libero error.message salvato. La
diagnostica di errore non-200 mantiene la precedente allowlist numerica/ID.
Questa è una correzione della **diagnosi**, non una correzione dimostrata della
risposta provider. Non applicata al runtime e nessun riavvio effettuato.

## Verifiche e probe isolato preparato

14 regressioni offline selezionate verdi; poi i quattro casi isolati rieseguiti
dopo aggiunta del controllo di passaggio dell'audit alla finalizzazione.
Ruff verde. Nessuna full suite o polling CI.

`test_isolated_discovery_from_synthetic_profile` usa i fatti letterali del
messaggio sintetico versionato e il vero OpenRouterWebDiscovery, con HTTP finto.
Non chiama estrazione profilo, source reader o confronto. I casi stop senza
usage e length senza usage riproducono due possibilità, **non il corpo live**.
Entrambi prima indistinguibili, ora hanno codici diversi; restano rifiutati.
Il caso valido dimostra il contratto accettato (stop, conteggio=1, citazione
HTTPS) nel trasporto simulato. Non dimostra che OpenRouter lo restituirà.
Altri test rifiutano citazioni inventate e metadati con segreti/testo arbitrario.

La futura verifica live minima, **non eseguita né end-to-end**, è:

1. Usare Profile(facts=facts()) della fixture isolata, dichiarata sintetica,
   derivata dal messaggio originale. Nessun dato del profilo live perduto.
2. Una sola invocazione OpenRouterWebDiscovery.discover con results=3 e
   tool_calls=1: POST /api/v1/chat/completions, stesso modello 0423,
   only=[streamlake/fp8], fallback=false, require_parameters=true,
   tool_choice=auto, max_tool_calls=1; Exa auto, max_uses=1,
   max_results=max_total_results=3, max_characters=1600; max_tokens=4000,
   reasoning disabilitato, timeout 100 s, nessun retry.
3. Atteso: HTTP 200, finish_reason=stop, conteggio ricerca intero=1 e almeno
   una citazione HTTPS. Salvare solo audit diagnostico. Se manca un requisito,
   terminare con codice preciso; non leggere fonti e non chiamare report.

Consumo massimo locale: **1 POST / 1 ricerca**, zero chiamate profilo/report e
zero fetch fonti. Il loop interno OpenRouter può avere più passaggi, distinti
dai POST emessi da AFOS; nessuna garanzia monetaria aggregata derivata dal POST.
Per eseguirla serviranno autorizzazione distinta e budget ricerca disponibile:
il residuo attuale è **1 POST / 0 ricerche**, nessun incremento effettuato.
Il turno esaurito non deve essere usato o modificato dal probe, che non scrive
nel DB conversazioni. Non proporre un'altra ricerca completa prima dell'esito
di questo controllo isolato con la nuova diagnostica.

Ledger: otto prenotazioni, tre grant storici invariati, residuo 1/0. Snapshot
locali di hash record e ledger preservati in artifacts/smoke-resume. Nessun
reset, nuovo turno, cambio modello/routing, merge o deploy.
