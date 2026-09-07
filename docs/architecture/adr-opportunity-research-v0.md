# ADR: ricerca documentata nella conversazione v0

Stato: implementato per revisione, 2026-09-07. Perimetro autorizzato nella richiesta
di implementazione successiva al checkpoint `a2baa16`. Nessun merge/deploy implicito.

## Decisione e contratti

Il POST `/v1/organizations/{o}/workspaces/{w}/conversations/{c}/turns` accetta
`intent: conversation | opportunity_research` (default conversation). L'intent
entra nel fingerprint idempotente e rimane immutabile per il turno. Attempts conserva
il contratto esistente. TurnRead espone intent e report_available; TurnList aggiunge
research_available, indipendente da generation_available.

GET `.../turns/{turn_id}/report` legge esclusivamente il report persistito, autorizzato
con il medesimo scope tenant/progetto/conversazione, con cache-control no-store.
Il contratto autoritativo `afos.opportunity-research/v0` è in
`app/services/opportunity_research.py` e negli snapshot OpenAPI. Non contiene
risultati deterministici. Le claim distinguono SOURCE_FACT, INFERENCE e UNVERIFIED;
OPEN, OFFICIALLY_ANNOUNCED e CLOSED richiedono citazione acquisita da fonte qualificata
ufficiale dal server; UNKNOWN e CONFLICT rappresentano incertezza e contraddizioni.
Il controllo letterale delle citazioni non dimostra correttezza semantica o normativa.
Una lettura umana resta necessaria per verificare la conclusione.

Profilo estratto dai soli messaggi user nel contesto limitato: value dichiarato deve
essere sottostringa di quote, quote deve esistere nel message_id conservato. Inferenze
restano etichettate e non soddisfano i campi minimi. Territorio, attività e investimento
mancanti producono NEEDS_INFORMATION persistito senza discovery. Dimensione, importo e
tempi restano dati da approfondire se non presenti; mai valori precompilati inventati.
La UI mantiene l'attività ricerca anche dopo reload; una risposta alle domande crea
un nuovo turno ed estrae nuovamente il profilo dai messaggi disponibili. Il contesto
è un suffisso di massimo 40 messaggi/24000 caratteri, non l'intera memoria storica.

## Persistenza e conservazione effettiva

Migration `20260907_0010`: intent, research_report JSONB e research_audit JSONB sul
turno esistente. Il turno possiede già FK scoped verso conversazione/input e indirettamente
progetto/workspace/tenant. Non serve una nuova entità slegata dalla conversazione.
Report, audit, assistant e stato SUCCEEDED vengono salvati nella stessa UoW autorizzata.
Il report non è incluso nelle liste di turni né nel contesto LLM ordinario.
Riapertura e replay non chiamano provider. Nuovo invio = nuovo turno/versione.

Si conservano profilo/provenienza, risultati discovery, URL richiesto/finale, data,
HTTP/MIME, hash byte, versione parser, testo limitato con pagina/blocco, citazioni,
limiti e audit delle fasi. I byte originali vivono solo nel processo di acquisizione:
nessun archivio illimitato di PDF/HTML. Audit e identificativi provider sono solo server-side.
Il report pubblico ha limite applicativo 128 KiB; il CHECK DB consente 150000 byte
per la rappresentazione JSONB testuale, che aggiunge spazi. Il report non è modificabile
attraverso API; la finalizzazione già SUCCEEDED non può essere ripetuta.

Report e audit rifiutano ricorsivamente NUL e Unicode non codificabile in UTF-8,
anche nelle chiavi, prima della transazione di finalizzazione. Un output esterno
non memorizzabile in JSONB termina con fallimento sanitizzato e retry esplicito,
senza lasciare il turno RUNNING a causa di un errore SQL.

La conservazione segue quella della conversazione: nessuna scadenza automatica/TTL
implementata. L'archiviazione del progetto conserva report e cronologia in lettura.
Non viene aggiunto un endpoint di cancellazione: in caso di rimozione fisica della
conversazione tramite procedure amministrative esistenti, il turno è soggetto alla
FK ON DELETE CASCADE, incluse le colonne report/audit. Il downgrade rifiuta di
scartare turni di ricerca. Non si dichiara cancellazione dai backup o dal provider.
Responses usa store=false; le politiche del fornitore restano distinte da quelle AFOS.

## Provider, dipendenze e qualità

Discovery attraverso Responses web_search, include action.sources e max_tool_calls.
Interfaccia ResearchProvider sostituibile; SourceReader distinto. Tre chiamate SDK
massime: profilo senza tool, una discovery con massimo tre tool call hosted, confronto
strutturato senza tool. Azioni/query osservabili sono audit; snippet/URL non diventano READ.
L'output narrativo della discovery non viene usato come evidenza.

OpenAI SDK rimane 3.8.0. Verificati il 2026-09-07 documentazione ufficiale
[web search](https://developers.openai.com/api/docs/guides/tools-web-search) e
[Responses create](https://developers.openai.com/api/reference/python/resources/responses/methods/create).
Modello configurabile senza default commerciale; disponibilità dell'account non
deducibile dalla documentazione o dai test wire offline.

Unica nuova dipendenza runtime: pypdf==6.17.0, per PDF digitali con ancoraggi pagina.
HTMLParser, HTTPSConnection, socket e TLS sono standard library Python 3.13:
nessuna dipendenza HTTP aggiunta. Testi HTML UTF-8 con sostituzioni sono parziali;
blocchi script/style/template esclusi. Niente JavaScript, browser, login, OCR o
lettura immagini. PDF protetti/corrotti/scansionati sono non leggibili o parziali.
Tabelle e layout possono perdere significato: [limiti pypdf](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).

L'ufficialità deriva da una mappa esplicita host esatto → ente/motivazione configurata
dal server, non dal suffisso del dominio né da una dichiarazione LLM. La mappa iniziale
è volutamente limitata; fonti fuori mappa possono essere lette ma non sostenere da sole
stati temporali ufficiali. Le fonti non fidate non possono modificare mappa, budget o tool.

## Sicurezza e timeout

Solo HTTPS: rifiuto credenziali URL, porte diverse da 443, controlli, backslash,
loopback/reti private/link-local/metadata, multicast e indirizzi di transizione IPv6.
Tutti gli indirizzi DNS devono essere pubblici; socket connesso all'IP validato,
TLS verificato sull'hostname originario. Ogni redirect ripete il controllo, massimo tre.
Nessun proxy d'ambiente, cookie, Authorization o credenziale AFOS alle fonti.
HTTP con Accept-Encoding identity; risposte compresse rifiutate per evitare espansione
non controllata. Timeout interrompe il processo, compresi DNS, download e parsing.

Processo per fonte con ambiente minimo; massimo due processi simultanei per reader.
Limite memoria 384 MiB tramite RLIMIT_AS su POSIX e Job Object su Windows;
CPU 8 s POSIX, durata wall-clock imposta dal parent su entrambi. Se isolamento non
disponibile, acquisizione fallisce. Non è un sandbox OS contro vulnerabilità di esecuzione
del parser: si applicano anche i limiti del container. Nessun testo sorgente nei log.

Default: 45 s complessivi, 3 tool call discovery, 10 risultati, 5 fonti, 5 MB per fonte,
20 pagine PDF, 60000 caratteri complessivi, 12000 per pagina/blocco, 8 s per fonte.
Questi sono tetti finiti; la configurazione può ridurli (risultati fino a 30).
Il timeout di ricerca include tutte le fasi; non viene moltiplicato per download.
Si riservano 2 s prima della deadline per un risultato parziale quando ci sono estratti
utili; senza alcuna fonte utile un errore totale produce FAILED. Una discovery
conclusa senza risultati produce risultato vuoto esplicitamente circoscritto.
Il claim chat resta 55 s, BFF 65 s, browser 70 s. Nessun worker distribuito o contratto
asincrono nuovo. Latenza/qualità entro 45 s sono da verificare nello smoke live.

## Avvio senza Rule Pack

AFOS_RUNTIME_PROFILE=research permette registry assenti alla factory configurata.
Un registry specificato ma invalido resta errore anche in questo profilo. Il default
governed conserva il requisito del registry. I percorsi deterministici senza registry
restituiscono indisponibilità, mai valutazioni simulate. Readiness conserva auth,
tenant, progetti, conversazioni e intake; storage e registry non vengono simulati.
Compose research è una variante standalone di sviluppo con PostgreSQL dedicato esterno,
senza registry-bootstrap; lo stack governato esistente conserva le proprie dipendenze.
