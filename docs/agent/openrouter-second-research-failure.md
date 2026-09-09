# Secondo tentativo ricerca: profilo v0.2 valido, discovery HTTP 404

Versione effettiva HEAD e manifest API:
`b19be596056a44f9dc99b762ae485727277c85e4`.
Conversazione `4a1fc5f6-d551-4849-b206-33fdd6526348`, turno
`8991625b-faae-48c2-b5c3-db49046defb1`, tentativo numero **2**
`1d5c7172-7e26-4958-bde0-b3898cb7a765`.
Prompt persistito `opportunity-research-v0.2`, diagnostica attiva nel runtime.

Claim 2026-09-07 19:55:14.475877 UTC; finalizzazione 19:55:32.626562 UTC,
durata totale 18150 ms, FAILED/unavailable. Deadline 20:01:09.475877 UTC,
non raggiunta. BFF POST attempts HTTP 200 in circa 18,2 s, corrispondente
alla consegna dell'esito applicativo fallito.

| Fase | Esito | Durata provider | Consumo locale POST / Exa |
| --- | --- | ---: | ---: |
| Profilo | HTTP 200, corpo completo, schema e provenienza passati | 18046 ms | 1 / 0 |
| Discovery | HTTP 404, provider_error_code=404, unavailable | 83 ms | 1 / 1 prenotato |
| Acquisizione fonti | Non raggiunta | — | 0 / 0 |
| Confronto/report | Non raggiunta | — | 0 / 0 |
| Persistenza | Errore e audit salvati; nessun report | Non isolata | 0 / 0 |

Profilo: endpoint richiesto streamlake/fp8, upstream StreamLake, modello
deepseek/deepseek-v4-flash 0423, 937 token input, 545 output, 0 reasoning,
costo USD 0,000179604362. Request ID
`gen-1788810914-9qIFEA9OcRiLOvbsjb8S`. L'avvio della discovery prova il superamento
dei guard del profilo: nessun codice di errore provenienza in questo tentativo.
Il contenuto del profilo live non è acquisito né ricostruito.

Discovery: at=19:55:32.538733 UTC, input_bytes=1509, HTTP 404 e codice OpenRouter
404, request ID/upstream provider/modello risolto/usage/costo non disponibili;
nessun Retry-After acquisito. Richiesta solo streamlake/fp8, fallback=false,
require_parameters=true, server tool openrouter:web_search engine=exa,
tool_choice=required, max_tool_calls=max_uses=1. Non è un errore di provenienza,
parsing profilo, timeout o esaurimento del budget.

## Causa verificata e informazione mancante

Causa immediata: OpenRouter rifiuta la richiesta discovery con HTTP 404. Il
motivo specifico non è dimostrato. Il successo del profilo non dimostra supporto
del server tool Exa con gli stessi filtri di routing. Incompatibilità del tool,
endpoint eleggibili o restrizioni account/routing sono ipotesi, non diagnosi.

La diagnostica error_metadata acquisisce soltanto codici numerici e identificativi
sanitizzati; ignora error.message e raw upstream error per evitare testo libero
o segreti nell'audit. Il 404 numerico non distingue quelle cause. Non sono
disponibili request ID discovery o corpo storico per un controllo locale più
preciso. response_bytes=0/response_complete=false vengono aggiornati soltanto
nel ramo HTTP 200: sul 404 non provano che il corpo errore fosse vuoto o troncato.
Il codice 404 è stato estratto dal JSON errore, ma il suo messaggio non conservato.

Serve il dettaglio errore OpenRouter della discovery alle 19:55:32 UTC, in
particolare motivazione sanitizzata del 404 ed eventuale identificativo, oppure
una verifica documentata della compatibilità del server tool con endpoint e
policy account. Nessuna richiesta provider, neppure metadata, effettuata qui.
Non proporre un altro retry prima di chiarire questa incompatibilità/rifiuto;
non cambiare modello, endpoint o budget per tentativi.

## Contatori, attività e riproduzione offline

Ledger: initial_posts=4, grants +2 e +1 conservati, 6 prenotazioni totali,
una con searches=1. **Residuo effettivo 1 POST / 0 Exa**. Questo tentativo ha
consumato 2 POST e prenotato l'unico uso Exa prima di HTTP; nessun rimborso sul
404. Il consumo effettivo/addebito di una ricerca esterna è sconosciuto:
web_search_requests e costo discovery null, non zero.

Zero turni PENDING/RUNNING e zero transazioni DB applicative attive alla
verifica. Chiamata locale finita con errore; nessuna prova di esecuzione Exa
remota, nessuna verifica remota effettuata. Un messaggio user, zero assistant;
report assente, solo audit delle due call. Profilo non persistito per resume.
Un futuro retry completo ripeterebbe profilo/discovery/confronto; il residuo
attuale non basta e il motivo del 404 deve essere risolto prima di pianificarlo.

Una regressione mirata usa il messaggio sintetico originale, un profilo valido
costruito offline (non l'output live), poi HTTP finto 404 con solo error.code=404.
Conferma audit di entrambe le fasi, unavailable, due POST, prenotazione Exa,
assenza di reader/confronto e zero retry. Test passato e Ruff verde; nessuna
full suite. Nessuna modifica al codice di produzione: non è stato dimostrato
un difetto applicativo che giustifichi una correzione del routing/tool.
Stack, testo utente, record, audit e contatori preservati; nessun merge/deploy.
