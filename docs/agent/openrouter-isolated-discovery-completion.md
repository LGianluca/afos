# Discovery isolata: completamento e limite della diagnosi

Verifica offline dell'8 settembre 2026, base 4f9e460 (include 9709477).
Nessuna nuova richiesta provider, ricerca, modifica DB, grant o riavvio.

## Evidenza realmente conservata

Probe del runtime 4f9e4604a94b59ade3428b099f97e3e51ca77cc3:
HTTP 200 in 31245 ms, response_complete=true, finish_reason e
native_finish_reason=tool_calls. Tre url_citation valide contate in memoria,
usage.server_tool_use assente, web_search_requests=null. Input 2892/output 362,
reasoning 0, costo dichiarato USD 0.0072659597696.
Request ID gen-1788858200-17ebXZZkmuviFFCLYw2g.
Richiesto deepseek/deepseek-v4-flash, solo streamlake/fp8, Exa, auto;
restituito lo stesso modello ma provider=OpenAI (discordanza non spiegata).

Lo script operativo isolated_discovery_live.py ha conservato soltanto
isolated-discovery-result.json e il conteggio delle citazioni. Non ha salvato
il corpo, message.tool_calls, nomi, ID, argomenti, risultati o collegamenti tra
call e risultato. Non è possibile ispezionarli retroattivamente. La presenza
di tre citazioni non esclude ulteriori chiamate pendenti. Nessuna fixture
ricostruisce il corpo live; tutti gli envelope dei test sono sintetici.

## Protocollo e decisione

La [documentazione server tools](https://openrouter.ai/docs/guides/features/server-tools)
assegna l'esecuzione a OpenRouter. max_tool_calls limita i passi complessivi:
esauriti, il modello viene invitato a produrre la risposta finale. Non documenta
tool_calls come conclusione utilizzabile o marcatore certo di limite raggiunto.
La [documentazione web search](https://openrouter.ai/docs/guides/features/server-tools/web-search)
definisce max_uses come limite alle ricerche: ulteriori chiamate restituiscono
un risultato di errore senza esecuzione. Gli estratti sono esposti in url_citation.
I due limiti erano entrambi 1; non sono due POST né prova del numero eseguito.

La [continuazione client tools](https://openrouter.ai/docs/guides/features/tool-calling)
richiede la chiamata assistant originale e risultati reali collegati mediante
tool_call_id. Non è un protocollo per inventare risultati di server tools.
Non implementata una continuazione senza prova che serva e senza dati validi:
nessun loop, retry, nome interno ipotizzato o risultato sintetico inviato.

Conclusione storica: impossibile distinguere call pendenti, conclusione anomala
del servizio o interruzione del loop dai soli dati acquisiti. Né HTTP, né costo,
né citazioni bastano. I 362 token non provano troncamento; non cambiati limiti.

## Correzione limitata e verifiche

Il contratto ResearchRunner/OpenRouterWebDiscovery restituisce SearchHit e audit;
la narrativa discovery non è utilizzata da acquisizione o confronto. Corretto
il requisito superfluo del connettore: solo phase=discovery con ricerche abilitate,
stop, assenza di call/refusal e citazioni strutturate può omettere il testo.
Resta obbligatoria la verifica della ricerca e dei limiti già introdotta in 4f9e460.
Chat/profilo/report invariati. tool_calls rimane rifiutato, anche con citazioni:
questa modifica non viene presentata come soluzione del blocco storico.

Diagnostica aggiunta prima dei guard: forma e conteggio tool_calls, al massimo
quattro descrittori con tipo, nome riconosciuto openrouter:web_search oppure
other, forma ID/function/argomenti; forma function_call. Nessun ID, argomento,
nome arbitrario, URL o risultato integrale nei log. Non si assume che un nome
interno non documentato equivalga al server tool richiesto.

19 regressioni mirate passate: piste senza narrativa, contratti non-discovery,
call pendenti con stop/tool_calls, tool_calls senza lista, length/error/cancelled,
citazioni mancanti/malformate, diagnostica limitata. Sono test di correzione del
requisito narrativo e di gestione sicura del fallimento, non prova della
correzione della risposta live. Passati anche 10 test esistenti pertinenti su
limiti server, attestazione e rifiuto delle citazioni inventate nel report.
Ruff verde. Nessuna suite completa o polling CI.

## Chiamate e ripresa

Percorso previsto: discovery un POST AFOS con massimo una ricerca, il loop del
modello è interno a OpenRouter. Percorso completo con profilo completo e fonti
leggibili: tre POST (profilo, discovery, confronto), una ricerca al massimo,
più acquisizioni HTTP delle fonti; report finale assemblato localmente.
Una continuazione client eventualmente necessaria aggiungerebbe almeno un POST
(almeno due discovery/quattro totali), ma non è dimostrata né implementata.
Nessuna garanzia di completamento con tre POST alla luce del blocco osservato.

Prossimo passo senza inferenza: recuperare, se disponibili nel dettaglio della
generazione già esistente o tramite supporto OpenRouter, struttura tool_calls,
nomi/ID e risultati correlati e conferma della semantica di tool_calls al limite
1. Nessun nuovo probe prima di chiarire questo punto. Il corpo assente non può
essere recuperato dai log AFOS. Non contattato il supporto in questa sessione.

Residuo **0 POST/0 ricerche**. Il grant precedente +1 ricerca e la prenotazione
del probe sono nel ledger; nessuna modifica in questa sessione. Turno esaurito,
messaggi e audit preservati. API ancora arrestata; runtime non aggiornato con
questa modifica offline. CI della nuova revisione non verificata.
