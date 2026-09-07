# Terzo tentativo smoke: timeout dopo HTTP 200

Conversazione `2f08b627-5647-428f-b7bc-d4d1a2347d8a`, turno
`182b75b3-f072-44da-9ada-0640199f49f5`, tentativo numero 3
`0bd79481-5c17-4207-8c96-a46d3f815c90`. Analisi in sola lettura, nessuna
inferenza, ricerca, modifica ai record o riavvio.

## Evidenze del 7 settembre 2026

- Runtime locale `a9002b9f5b189c72dc84c4925abf7ddce8f99102`, routing
  `only=[streamlake/fp8]`, fallback false, modello `deepseek/deepseek-v4-flash`
  (0423). Il manifest di avvio verifica i client chat/ricerca/discovery; il
  codice verificato serializza quel singolo endpoint. Il log storico non ha
  un campo endpoint: la prova del routing deriva da runtime e codice, non da
  un'identificazione upstream nella risposta.
- Claim 18:44:47.427300 UTC, chiamata provider 18:44:47.441883 UTC;
  prenotazione persistente 18:44:47.442101 UTC.
- Log connettore: HTTP 200, durata 45011 ms, una richiesta, 1130 byte input,
  max output 1500, fase conversation, transport FAILED. Model risolto,
  upstream provider, request ID, usage, reasoning token e costo null;
  Retry-After e codice upstream non acquisiti.
- Persistenza: FAILED / timeout, durata totale 45030 ms, finalizzazione
  18:45:32.457712 UTC; deadline persistita 18:45:42.427300 UTC (55 secondi).
  `provider_audit` null. Il timeout dell'orchestratore e quello del connettore
  sono entrambi 45 secondi; il primo parte prima e cancella il secondo.
- API POST attempts HTTP 200; BFF stesso percorso HTTP 200 dopo circa 45 s,
  seguito da letture messaggi/turni HTTP 200. Il BFF ha timeout 65 s e ha
  consegnato l'esito applicativo fallito, non ha troncato questa richiesta.
- Un messaggio user, zero assistant, tre tentativi falliti. Nessun turno
  PENDING/RUNNING e nessuna transazione DB applicativa attiva alla verifica.
  La chiamata locale è terminata; l'eventuale lavoro remoto dopo disconnessione
  non è osservabile con queste evidenze.
- Budget globale: **2 POST e 1 ricerca**, registro originale con due
  prenotazioni dopo la ripresa (4 iniziali meno 2). Hash ledger
  `61a1f1cf93b9f94a542dd06ae43eb90a5138adcd3a1925dbc0c16428dc72ea4d`.
  Distinto dal limite fisso **3 tentativi per turno**, ora esaurito.

## Diagnosi e correzione circoscritta

Non è documentato un rifiuto 429: è arrivato HTTP 200 ma il percorso di
acquisizione della risposta non è terminato prima del timeout locale.
La cancellazione avviene nella fase asincrona di trasporto, prima del parsing
JSON e della validazione del messaggio. Non è dimostrata una risposta completa
scartata dalla validazione o persa durante la scrittura nel DB. Il numero di
byte ricevuti e il completamento del corpo non erano registrati: non possiamo
dire se fosse arrivato testo, un corpo parziale o soltanto gli header. Mancano
anche finish reason e dati sufficienti a distinguere coda upstream, generazione
lenta, blocco del trasporto o errore remoto successivo agli header.

Difetto applicativo verificato: la cancellazione esterna passa oltre gli handler
del connettore; il finally registra HTTP 200 ma l'orchestratore crea un nuovo
ProviderFailure(timeout) privo di audit. La correzione usa una CancelledError
tipizzata con metadata limitati: il timeout conserva questi dati fino alla
finalizzazione, mentre una cancellazione esterna resta una cancellazione.
Si aggiungono soltanto tag endpoint richiesto, conteggio byte e flag corpo
completo, mai contenuti o segreti. Nessun timeout, routing o limite modificato.
L'audit storico resta intatto e non viene ricostruito nel database.

Verifica offline: 73 test connettore passati, inclusa riproduzione HTTP 200 +
corpo parziale bloccato sotto timeout dell'orchestratore, audit passato alla
finalizzazione, chiusura stream e unica prenotazione; cancellazione esterna
ancora propagata. Ruff e diff check verdi. Nessuna full suite locale.

## Recupero supportato

La correzione diagnostica non garantisce una prima risposta entro 45 secondi.
Il prossimo controllo utile senza inferenza è consultare l'attività OpenRouter
per modello/orario indicati e cercare generation ID, esito upstream, tempi,
usage e costo; senza ID non è possibile correlare direttamente un dettaglio
generation tramite la sola API. Non dedurre costo zero dai null locali.

Il turno esaurito non ammette un quarto tentativo. Il percorso già supportato
è un nuovo messaggio nella stessa conversazione, che crea un nuovo turno e
conserva il precedente con audit e messaggio. Il contesto include il messaggio
precedente. L'operatore può quindi inviare una breve richiesta di risposta al
messaggio precedente, quando autorizza una nuova inferenza; consuma il budget
globale esistente, non lo ripristina. Nessun invio è stato effettuato qui.
Prima di usare la nuova diagnostica occorre applicare il nuovo commit con
riavvio locale controllato e riuso dello stesso ledger (2 POST / 1 ricerca).
