# Smoke chat: tempi dopo il terzo tentativo

Evidenza fornita dall'operatore sul dettaglio OpenRouter del terzo tentativo:
StreamLake HTTP 200, latenza iniziale 2,0 s, 851 token output a 19 token/s,
generazione 44,7 s, totale 46,9 s, finish_reason cancelled, streaming true,
costo USD 0,000165. Coerente con la cancellazione locale a 45 s; non dimostra
che una risposta completa fosse disponibile. Il database storico resta intatto.

La correzione diagnostica e059a72 è inclusa insieme al routing configurabile.
AFOS invia `stream: false`. `httpx2.client.stream` legge incrementalmente il
corpo HTTP per limitarne dimensione e durata, ma non richiede SSE né interpreta
delta token. Solo dopo il corpo completo il connettore interpreta JSON e valida
finish_reason=stop, modello e contenuto. API/BFF/UI ricevono l'esito del turno,
non i token in corso. Lo streaming riportato da OpenRouter non è una prova di
streaming frontend; la ragione della sua etichetta non è verificata qui.

## Configurazione locale chat

| Livello | Secondi | Configurazione / semantica |
| --- | ---: | --- |
| Connettore | 100 | AFOS_LLM_TIMEOUT_SECONDS: asyncio.timeout totale sul trasporto; HTTPX usa anche 100 per connect/read/write/pool, quindi l'attività del socket non prolunga il totale |
| Orchestratore | 110 | AFOS_LLM_ORCHESTRATION_TIMEOUT_SECONDS: attesa complessiva del provider dopo claim; una risposta dopo cancellazione è rifiutata |
| Scadenza persistita | 125 | AFOS_LLM_ATTEMPT_DEADLINE_SECONDS: dal claim; recovery/finalize rifiutano tentativi scaduti o sostituiti |
| BFF | 140 | AFOS_BFF_ATTEMPT_TIMEOUT_SECONDS nel solo processo web; AbortSignal sulla fetch API, corpo incluso |
| Browser | 150 | AbortSignal sulla richiesta attempts e lettura JSON; in browser è tempo attivo, può sospendersi con pagina congelata |

Default API precedenti preservati: 45/45/55; BFF default 65. Il browser ha un
tetto di trasporto condiviso di 150 s, senza cambiare i budget di esecuzione
ricerca: connettore/orchestratore 45, deadline 55, reader 8 secondi nello smoke.
La ricerca non legge le nuove variabili AFOS_LLM. Massimo output chat 1500,
reasoning enabled=false/exclude=true, modello deepseek/deepseek-v4-flash 0423,
only streamlake/fp8 locale, fallback false e nessun retry automatico invariati.

Non ci sono reverse proxy remoti nel percorso locale: browser -> Next BFF ->
Uvicorn -> HTTPX/OpenRouter. Il keep-alive Uvicorn riguarda connessioni inattive,
non impone una durata massima al provider. La scadenza PENDING iniziale di 120 s
riguarda il turno non ancora acquisito; il claim la sostituisce con quella di
125 s. SQLAlchemy non mantiene una transazione durante la chiamata provider;
l'acquisizione del pool e i lock DB non sono budget di inferenza. Il limite
lettura errore resta 0,5 s/16 KiB, corpo risposta 1 MiB, nessun SDK OpenAI nel
trasporto OpenRouter. Nessun aumento indiscriminato dei limiti ricerca.

Verifiche offline: 75 test connettore/configurazione/cancellazione/audit,
2 regressioni PostgreSQL isolate su scadenze e risultati tardivi, test timeout
web e typecheck, Ruff. Nessuna full suite locale. I test usano tempi sintetici
brevi e trasporti finti, senza chiamate provider. Nessuna inferenza nel riavvio.

## Recupero

Preservare ledger e marker originali: **2 POST e 1 ricerca**, un messaggio user,
tre tentativi, turno FAILED/timeout esaurito. La modifica non cambia questi
record e non abilita un quarto retry. Avvio con lock esclusivo e verifica del
budget persistente prima di abilitare le capacità.

L'operatore aggiorna la pagina e invia una sola volta un nuovo messaggio nella
stessa conversazione, per esempio «Rispondi al mio messaggio precedente».
Il normale invio UI crea un nuovo turno e avvia la generazione; la preparazione
tecnica non deve precreare il turno o inviare il messaggio. Dopo un solo POST
resterebbero al massimo 1 POST e 1 ricerca, anche in caso di errore. I nuovi
tempi sono coerenti con l'evidenza osservata, non una garanzia di successo.
