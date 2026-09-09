# Preparazione del singolo retry discovery — 8 settembre 2026

Correzione inclusa: 65b2fc0b3ebe4b4e7e5e8f3942ca929bbd928efb,
tool_choice=auto e guard usage/citazioni invariati. Unico controllo CI della
base: run 34200961043, API/web IN_PROGRESS. Non effettuato polling.

Autorizzato dall'operatore un terzo grant distinto: **+2 POST / +1 ricerca**.
Registrato il 2026-09-08T07:50:48.949586Z, id
`discovery-auto-retry-20260908-plus2-posts-plus1-search`.
Residuo verificato **3 POST / 1 ricerca**. Initial_posts=4 e initial_searches=1,
due grant precedenti e sei prenotazioni conservati integralmente. Il replay
del grant lascia il ledger identico byte per byte. Il budget operativo USD 0,10
resta invariato, distinto dal limite della chiave e non garantito da AFOS.

Il ledger accetta esclusivamente la sequenza di grant (2,0), (1,0), (2,1),
include la nuova ricerca nella disponibilità e permette al massimo nove
prenotazioni complessive. Ogni singola chiamata rimane limitata a una ricerca.
Nessun grant nel costruttore o all'avvio API. Cinque test offline ledger passati:
conservazione, replay, riapertura, esaurimento, rifiuto di grant fuori sequenza
e di due ricerche nello stesso POST. Ruff verde. Nessuna full suite.

PostgreSQL 17 avviato sulla directory **esistente**:
`C:/Users/lammi/Desktop/Projects/YepaResearch/afos-openrouter-provider-v0/artifacts/openrouter-smoke/data`,
porta 127.0.0.1:55439. Nessuna inizializzazione, migrazione o modifica ai record.
Hash SQL di conversations, conversation_messages, conversation_turns e
conversation_turn_attempts identici alla chiusura, inclusi audit completi.
Zero turni PENDING/RUNNING e zero altre transazioni applicative attive.

Conversazione 4a1fc5f6-d551-4849-b206-33fdd6526348, turno
8991625b-faae-48c2-b5c3-db49046defb1: FAILED/unavailable, due tentativi su tre,
cooldown trascorso. Un messaggio sintetico originale, nessun messaggio aggiunto
da questa preparazione. Sessioni persistite valide, scadenza 7 ottobre 2026;
la presenza del cookie nel browser personale va confermata aprendo la UI.
Il recupero supportato è **Riprova risposta sul turno esistente**, non un nuovo
messaggio o un reset. Sarà il terzo e ultimo tentativo di questo turno.

GET read-only /api/v1/key, /models/user e catalogo endpoint autenticato:
chiave valida non free, limit_remaining USD 1.999433987; modello visibile,
StreamLake con tools e auto=true/required=false. Nessun blocco account risulta
da questi controlli; non costituiscono una certificazione di tutte le policy
server-tool. Nessun endpoint GET verificato offre una simulazione completa del
routing della richiesta. Il dettaglio del 404 storico resta non recuperato:
non è un prerequisito indefinito al retry ora autorizzato sulla correzione
dell'incompatibilità dimostrata. Nessuna inferenza o ricerca pagata effettuata.

## Gate di avvio e consegna operativa

La versione candidata deve includere anche l'estensione del ledger qui descritta.
Applicare al worktree runtime e avviare API/web **soltanto con CI verde della
versione candidata**. Non avviare il vecchio launcher b19be596: non comprende
il terzo grant. Non ripetere il grant in fase di applicazione.

Mantenere DeepSeek V4 Flash 0423, solo streamlake/fp8, auto per la discovery,
fallback=false, zero retry automatici. Chat 100/110/125/140/150 secondi, ricerca
100/330/340/355/370/380; massimo tre fonti, limiti token invariati. Verificare
versione/hash caricati, sessione, turni e residuo senza chiamate provider.

URL previsto: http://localhost:3000. Finché API/web non sono avviati e verificati,
non indicare che lo smoke è pronto. Quando il gate è soddisfatto: aprire la
conversazione indicata e premere **Riprova risposta una sola volta** sul messaggio
esistente, senza reinviare il profilo. Nessun merge, deploy o intervento VPS.

Prove operative e launcher restano locali sotto artifacts/smoke-resume e nel
worktree smoke; nessuna credenziale, cookie, configurazione privata o log incluso
nella pubblicazione. Stato CI/applicazione finale nella consegna e nella PR.
