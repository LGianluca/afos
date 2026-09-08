# Contratto risposta discovery — verifica dell'8 settembre 2026

Base 97094772f6f17b99c318161a7629a2e45d1b995b: diagnostica conservata.
Nessuna prova live, grant, riapertura turno o modifica al runtime edf1eef.

## Risultato: difetto dimostrato nel connettore

La pagina specifica web search mostra usage.server_tool_use.web_search_requests.
Ma il tipo ResponseUsage nella documentazione generale dichiara **opzionali**
sia server_tool_use sia web_search_requests. Il tipo Response marca anche usage
opzionale, ma la prosa ne garantisce la presenza in non-streaming: non estendere
l'opzionalità del conteggio a una garanzia di risposte senza qualsiasi usage.
La posizione usata da AFOS è corretta, la presenza obbligatoria del conteggio no.
Il rifiuto di ogni risposta senza conteggio confonde mancanza di telemetria
con assenza di attestazione, anche quando esistono risultati strutturati.

Non è un campo copiato dall'adapter OpenAI: quest'ultimo usa Responses e oggetti
web_search_call completati, mentre OpenRouter usa qui Chat Completions. Non
normalizzare il payload OpenRouter fingendo oggetti dell'altro adapter.

Fonti ufficiali consultate:
[schema Response/ResponseUsage e finish reason](https://openrouter.ai/docs/api_reference/overview),
[server tool web search](https://openrouter.ai/docs/guides/features/server-tools/web-search),
[loop e limiti server tools](https://openrouter.ai/docs/guides/features/server-tools),
[forma delle citazioni standardizzate](https://openrouter.ai/docs/guides/features/plugins/web-search),
[GET generation](https://openrouter.ai/docs/api/api-reference/generations/get-request-&-usage-metadata-for-a-generation).
La pagina plugin è usata solo per la forma delle annotazioni: nessuna migrazione
al plugin, che resta disabilitato. La pagina server tool conferma direttamente
che gli estratti Exa sono esposti nelle url_citation.

| Aspetto | Contratto e decisione AFOS |
| --- | --- |
| Completamento | finish_reason normalizzato: stop/tool_calls/length/content_filter/error; native_finish_reason è il valore upstream. Lo schema ammette null, che non prova una conclusione utilizzabile. AFOS conserva stop come requisito per una risposta finale; tool_calls pendenti o length restano rifiutati |
| Server tool | OpenRouter esegue la ricerca e prosegue il loop. Il client non deve eseguire tool_calls restituite né usare il conteggio dei risultati come conteggio ricerche |
| Conteggio | usage.server_tool_use.web_search_requests opzionale. Assente/null resta sconosciuto, non zero. Valori presenti malformati, zero esplicito o oltre limite restano rifiutati |
| Risultati | message.annotations[].type=url_citation, oggetto url_citation con URL; content può mancare. Non basta un URL nel testo assistant |
| Fonti | Le annotazioni attestano risultati secondo il contratto del router, non che AFOS abbia letto/verificato le fonti. Reader e validatore delle citazioni del report restano obbligatori |

## Normalizzazione applicata

Il client accetta l'assenza di conteggio solo se una risposta finale contiene
almeno una url_citation strutturata con URL HTTPS valido. Vengono conservati
web_search_requests=null, search_count_known=false, search_attested=true,
search_evidence=url_citation. Non viene assegnato il valore 1.
Con conteggio valido: search_count_known=true, search_evidence=usage_count.
La discovery richiede comunque hit HTTPS prima di passare al reader.

Tipi malformati non vengono trattati come omissioni. Zero esplicito con citazione
è una contraddizione e rimane un fallimento. URL nel testo, costo positivo o
annotazione senza URL non attestano ricerca. Nessuna deduzione monetaria.
I metadati aggiunti sono booleani/enum/conteggi: nessun nuovo contenuto nei log.

**Limite operativo:** budget locale prenota preventivamente il massimo richiesto,
non il numero misurato; nessun rimborso. Restano max_uses=1 e max_tool_calls=1,
engine=exa, nessuno stop_server_tools_when che possa sostituire il limite,
nessun altro tool o retry. L'enforcement remoto dipende dal contratto OpenRouter;
se manca la telemetria, non è verificabile ex post il conteggio esatto.
search_limit_requested=1 descrive un limite richiesto, non un consumo osservato.
Il numero di annotazioni non diventa numero di query. Budget monetario operativo
USD 0,10 invariato, non tetto aggregato garantito dal client.

## Output e provider: cosa resta ignoto

La richiesta discovery del runtime limita max_tokens a **4000** (cap del modello
pagato, a fronte di 6000 richiesti dal chiamante). I 1537 token riportati nel
terzo tentativo non provano né escludono troncamento: manca finish_reason del
corpo storico. HTTP 200 e response_complete=true descrivono il trasporto,
non la conclusione semantica. Nessun aumento del limite; nessun alias di
finish_reason o fallback dal native_finish_reason inventato.

Distinguere modello richiesto deepseek/deepseek-v4-flash, endpoint modello
streamlake/fp8, server tool gestito da OpenRouter e motore ricerca richiesto Exa.
Il campo provider nel corpo è stato copiato nell'audit come upstream_provider;
il GET generation espone provider_name e separatamente web_search_engine e
num_search_results (quest'ultimo non conta le query). Nessuna fonte consultata
documenta che provider="OpenAI" significhi Exa o sia un alias di StreamLake.
La discordanza storica rimane non spiegata: non prova cambio modello, fallback
o l'uso di OpenAI come motore della ricerca. Non riscritti audit e costi.

## Fixture e verifiche pertinenti

Fixture versionata: evaluation/opportunity-research/v0/openrouter-discovery-contract.json.
È un'istanza sintetica costruita dallo schema documentato: risposta finale con
url_citation e senza il conteggio opzionale. URL, titolo e testo sono fittizi;
non è una risposta catturata né la ricostruzione del live. Fonti e tipo di
provenienza sono inclusi nella fixture. Le varianti negative sono mutazioni
avversarie, non esempi promessi dal servizio. Il caso senza tutto usage verifica
la gestione difensiva di un'anomalia (attestazione conservata, conteggio ignoto),
non una risposta non-streaming garantita dalla documentazione.

31 test selezionati passati: omissione del conteggio/container/usage, conteggio
valido, assenza di attestazione, costi+URL nel testo, tipi malformati, zero e
superamento del limite, citazioni mancanti, finish non completo. Un caso con
1537 token e length resta rifiutato; uno con 4000 token e stop è accettato:
la decisione segue la conclusione, non un confronto euristico dei token.
Verificati prenotazione unica, limiti server, assenza di retry, diagnostica
sanitizzata e rifiuto delle citazioni inventate del report. Ruff verde.
Non ripetute suite complete o test non pertinenti.
I 13 casi della fixture sono stati rieseguiti dopo completamento dei campi
obbligatori del suo envelope (created/object/total_tokens); tutti verdi.

Il caso positivo documentato prima veniva rifiutato e ora passa: questa è una
regressione della normalizzazione, distinta dai test della sola gestione errore.
Non dimostra che nel terzo tentativo fossero presenti citazioni e finish stop:
il corpo perso non consente di certificarne retroattivamente il successo.

## Decisione prima della prova isolata

**1. Difetto del connettore: sì**, conteggio opzionale imposto come obbligatorio,
corretto senza rinunciare all'attestazione strutturata.
**2. Limite del servizio documentato: telemetria opzionale e server tools beta**;
non dimostrato un limite che impedisca a StreamLake/Exa di completare questa prova.
**3. Incertezza residua: sì**, forma della risposta effettiva e conclusione del
terzo tentativo. Servirà la prova isolata già preparata, con normalizzazione e
diagnostica nuove, per verificare il percorso reale; non serve a stabilire se
il campo sia obbligatorio, questione già risolta dalla documentazione.

Atteso aggiornato del probe: HTTP 200, finish stop, risultati strutturati validi,
ricerca attestata e conteggio valido se presente; conteggio sconosciuto resta
esplicito nell'audit. Massimo 1 POST/1 ricerca, zero profilo live/fonti/report,
nessuna scrittura sul turno esaurito. Non eseguito. Residuo invariato **1 POST /
0 ricerche**: nessuna autorizzazione di spesa aggiuntiva o riapertura del turno.
Alla futura applicazione locale va adeguato anche l'assert operativo del launcher
che cerca nel sorgente il vecchio obbligo di conteggio non nullo: non riutilizzarlo
come criterio di validità del nuovo contratto. Nessuna modifica al launcher attivo
effettuata durante questa verifica.
