# Preparazione autorizzata Cerca bandi

Aggiornamento successivo al primo fallimento: autorizzato un secondo evento
distinto **+1 POST / +0 Exa**, dal residuo 2/1 a 3/1, per un unico retry manuale
sul turno ricerca esistente. Conservare il precedente grant +2 e tutte le
prenotazioni. `grant_one_post` registra il secondo evento una sola volta;
riavvio e replay non concedono altri POST. Versione da applicare include
diagnostica 6f99186 e prompt v0.2/fixture 8dd0cdb. Nessun reset del turno.
Il budget monetario operativo USD 0,10 resta invariato e non garantito da AFOS.
Il resto di questa procedura descrive la preparazione iniziale dello smoke.

Include il checkpoint documentale ddb7a20. Il primo smoke chat riuscito e i
precedenti tentativi restano registrati; nessun reset di database o conversazioni.

## Budget e limiti

Concessione esplicita dell'operatore: **+2 POST, +0 ricerche**, da residuo 1/1 a
**3 POST OpenRouter e 1 uso Exa**. Il ledger conserva initial_posts=4, tutte le
prenotazioni e un evento grants con id univoco, timestamp, posts=2/searches=0.
Ripetere lo stesso grant è idempotente; un secondo grant distinto è rifiutato.
L'avvio non concede fondi e un ledger mancante/invalido disabilita la ripresa.
Lock esclusivo per l'intera vita dell'API; prenotazione persistita prima di HTTP,
nessun rimborso su errore/timeout. La chiave epoch del ledger resta quella originale.

Budget monetario operativo concordato **USD 0,10 per lo smoke**: non è un tetto
aggregato garantito da AFOS. Usage/costo saranno verificati nell'audit; tariffe,
query interne Exa e costo effettivo non sono deducibili dal solo contatore POST.

Stesso modello deepseek/deepseek-v4-flash (0423), solo streamlake/fp8 nella
configurazione locale, fallback false, reasoning disabilitato, zero retry
automatici. Token invariati: chat 1500, ricerca richiesta 6000 ma cap effettivo
del modello pagato 4000 per chiamata. Massimo 3 fonti, reader 8 s ciascuna.

| Livello | Chat invariata | Ricerca locale |
| --- | ---: | ---: |
| Connettore, per POST | 100 s | 100 s |
| Runner ricerca, totale | — | 330 s |
| Orchestratore | 110 s | 340 s |
| Deadline persistita dal claim | 125 s | 355 s |
| BFF | 140 s | 370 s |
| Browser | 150 s | 380 s |

Ricerca: AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS, AFOS_RESEARCH_TIMEOUT_SECONDS,
AFOS_RESEARCH_ORCHESTRATION_TIMEOUT_SECONDS, AFOS_RESEARCH_ATTEMPT_DEADLINE_SECONDS;
BFF AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS. Default precedenti preservati.
Il browser seleziona il limite dall'intent del turno restituito dall'API e passa
un hint di trasporto al BFF. L'hint non viene inoltrato all'API e non autorizza
ricerca, non cambia l'intent persistito, il budget o i timeout di esecuzione.

Il totale ricerca usa un'unica scadenza monotona: ogni fase e lettura rimane
sotto il tempo residuo; il ramo discovery/letture/confronto termina 2 s prima
per permettere un risultato parziale, quando valido. Controlli espliciti prima
e dopo le fasi bloccano anche risultati tardivi che sopprimono la cancellazione.
La discovery interna Exa resta dentro lo stesso POST da 100 s e il totale
residuo; non riceve un nuovo budget temporale. 3×100 + 3×8 = 324 s, con 6 s di
margine nel runner da 330 s (2 riservati alla conclusione). I tempi non sono
garanzia di successo per output fino a 4000 token.

HTTPX impone limiti connect/read/write/pool e asyncio limita il totale del
trasporto; worker fonti limitato e terminato alla cancellazione. BFF/browser
mantengono AbortSignal attraverso la lettura del corpo. La scadenza PENDING
iniziale 120 s viene sostituita al claim, non tronca la generazione avviata.
Lo stack locale non usa proxy remoti; Uvicorn keep-alive riguarda l'inattività,
non la durata della risposta. Nessuna transazione DB durante I/O esterno.
La finalizzazione verifica ancora deadline, claim e stato; audit delle fasi
concluse e della fase cancellata conservato, nessun corpo/prompt nei log.

## Prova manuale e isolamento del profilo

**Usare una nuova conversazione**, conservando quella precedente. Il contesto
di ricerca comprende messaggi precedenti; valori dichiarati diversi per lo
stesso campo non sono univoci e provocano NEEDS_INFORMATION. Non basta nominare
un caso sintetico in fondo alla conversazione che cita Yepa. Il contratto non
inietta dati aziendali del progetto: il profilo viene estratto dai messaggi;
il progetto rimane contesto di autorizzazione/persistenza.

Campi necessari al percorso completo: territory, activity, investment. Campi
supportati aggiuntivi: size, amount, timing. ATECO, fatturato, bilancio, partita
IVA e ragione sociale non sono obbligatori per avviare il contratto. Non
inventarli come dati reali: il testo copre tutti e sei i campi supportati e
dichiara esplicitamente la dimensione come ipotesi sintetica, non come verifica.

Creare manualmente una nuova conversazione e selezionare **Cerca bandi**.
Inviare **una sola volta** questo messaggio:

> Caso interamente sintetico per uno smoke test: non descrive Yepa Research né
> altre aziende reali. Considera esclusivamente questo profilo.
>
> Impresa manifatturiera ipotetica che produce componenti meccanici; per il test
> è dichiarata piccola impresa, con 12 addetti. Sede dell'investimento: Torino,
> Piemonte, Italia. Investimento: acquisto e implementazione di un sistema ERP
> e formazione del personale al suo utilizzo. Importo complessivo: 40.000 EUR.
> Avvio previsto: gennaio 2027; investimento non ancora avviato, per ipotesi di
> test. ATECO specifico e altri requisiti economici/amministrativi non verificati.
>
> Cerca opportunità aperte oppure ufficialmente annunciate alla data della
> ricerca, pertinenti a questo investimento. Usa fonti ufficiali e distingui
> fatti documentati, inferenze e dati non verificati. Riporta fonti, date,
> condizioni, scadenze e informazioni mancanti; non attestare l'ammissibilità.

Il percorso completo usa 1 POST profilo, 1 POST discovery + 1 Exa, letture di
massimo 3 fonti e 1 POST confronto/report. Se una fase fallisce o mancano fonti
leggibili, non eseguire automaticamente altri tentativi. Il residuo massimo
dopo il percorso completo è 0 POST/0 ricerche. Nessun invio eseguito nella
preparazione; la nuova conversazione viene creata personalmente dall'operatore.

Difetto Markdown letterale già registrato nel checkpoint: resta fuori scope.
