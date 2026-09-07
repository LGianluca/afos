# Passaggio alla ricerca documentata delle opportunità v0

Aggiornamento: 2026-09-07. Opportunity Research v0 implementata per revisione sul
branch `feat/opportunity-research-v0`, a partire dal checkpoint `a2baa16`.
Il contratto e le decisioni effettive sono nell'[ADR](../architecture/adr-opportunity-research-v0.md);
configurazione e smoke nel [runbook ricerca](../runbooks/opportunity-research-development-smoke.md).
Le sezioni dal titolo “Revisione e integrazione #72” in poi conservano la proposta
storica del 2026-09-05: i dettagli divergenti sono superati dall'ADR implementato.
La roadmap operativa è in [docs/roadmap.md](../roadmap.md).

## Consegna Opportunity Research v0

Percorso chat completo: scelta ricerca, profilo dai messaggi user con citazioni
letterali/provenienza, richieste di dati mancanti, discovery Responses sostituibile,
lettura HTTPS HTML/PDF testuali, confronto con evidenze verificate, report riapribile.
La ricerca indisponibile non viene sostituita dalla memoria del modello.
Il report `afos.opportunity-research/v0` è salvato atomicamente con assistant e turno
SUCCEEDED; replay/reload non generano. Un nuovo invio crea un nuovo turno/report.

Migration `20260907_0010`, intent nel fingerprint, endpoint report tenant-scoped,
stati NEEDS_INFORMATION/COMPLETED/PARTIAL, fonti non leggibili e conflitti espliciti.
Il profilo server research permette registry assenti senza cambiare i gate governati.
Sorgenti in un processo interrompibile, DNS e redirect validati, IP fissato al socket,
TLS sull'hostname; nessuna credenziale dell'app inoltrata. pypdf 6.17.0 è l'unica
nuova dipendenza runtime, aggiunta anche al lock container.

Scelte rispetto alla proposta: una sola discovery SDK (massimo tre tool call hosted),
report JSONB sul turno esistente invece di tabella aggiuntiva; niente documenti originali
archiviati, solo estratti limitati. Conservazione senza TTL: archiviazione progetto
mantiene cronologia; nessun endpoint di cancellazione nuovo. Audit massimo 64 KiB,
report applicativo massimo 128 KiB. Timeout unico 45 s compatibile con claim/BFF.

Verifiche locali: 990 test passati nei domini conversations/runtime/boundaries/identity/projects,
7 skip per primitive secure dir-fd non disponibili su Windows. Revisione successiva
di profilo/limiti/migration: 115 test mirati passati su un nuovo database sintetico,
incluso parsing PDF in processo con limite memoria; ulteriore caso mirato di retry
dopo ricerca non configurata passato. PostgreSQL locale 17.2; il gate CI
usa PostgreSQL 16.14. Build/typecheck con Node 22, BFF e mutations passati;
Playwright sintetico copre chiarimenti, report parziale, citazioni, reload e desktop/mobile.
La suite API completa è riservata alla CI della PR, senza duplicazione locale.
Esito CI sull'esatto SHA candidato riportato nella PR e nella consegna finale,
senza incorporare uno SHA autoreferenziale in questo documento.

Limiti da collaudare: accesso account/modello a web_search e structured outputs,
qualità semantica delle citazioni e interpretazione temporale, copertura della mappa
di enti ufficiali e latenza entro 45 s. Nessun OCR/JavaScript, catalogo universale,
esito deterministico, export o dossier obbligatorio. Contesto limitato: vecchi dati
fuori dal suffisso possono richiedere nuova conferma.
**Smoke provider reale non eseguito; nessuna alpha live dichiarata.**

## Revisione pre-integrazione #73 — 2026-09-07

HEAD iniziale `59f3a00ab9348ae5547a76c189288b3ec81cc534`: PR aperta, main invariata
al merge #72, nessuna review bloccante. CI run 34110429445 verde sull'esatto HEAD:
3649 test API passati/2 skip e gate web completi. Non ripetuta per ricognizione.

Revisione sostanziale dei boundary tenant/progetto/conversazione, finalizzazione
atomica, claim/deadline/retry, GET report senza provider, migration e conservazione,
DNS/IP fissato/TLS/redirect, subprocess HTML/PDF e limiti, separazione tool/dati,
provenienza e UI. Le modifiche alle verifiche esistenti aggiornano contratto,
revisioni e dipendenze; non eliminano assertions o isolamento.

Correzione necessaria: testo esterno contenente NUL era accettato dal report ma
rifiutato da PostgreSQL JSONB al salvataggio, lasciando il turno da recuperare.
Ora report e audit validano ricorsivamente testo/chiavi prima della finalizzazione.
Quattro regressioni PostgreSQL verificano rifiuto, assenza di artefatti e retry;
un'altra verifica upgrade con turno preesistente, vincolo report e downgrade non
distruttivo. 41 test mirati ricerca/generazione e 10 di contratto/HTTP passati,
con Ruff e controllo diff verdi, senza full suite locale.

Nessun altro blocco individuato. Restano limiti espliciti: corrispondenza letterale
delle citazioni non prova correttezza semantica; qualificazione ufficiale limitata
alla mappa server; no OCR/JS; conservazione senza TTL e archiviazione non distruttiva.
Test sintetici di injection verificano il boundary, non immunità semantica del modello.
Lo smoke live resta pendente; piano di chiamate e configurazione effettiva nel runbook.
La correzione richiede CI completa sul nuovo HEAD prima del merge; SHA/esito finali
sono registrati nella PR e nel checkpoint dopo l'integrazione.

## Revisione e integrazione #72

HEAD richiesto: `7d055253103b7b4beac8cab5989f7acf81f8cd74`, base main
`17ae728674d70fbce66b184e5da60e9f15ab83d8`. CI API/web verde su tale HEAD
([run iniziale](https://github.com/LGianluca/afos/actions/runs/33982707764)); nessuna review bloccante.
La revisione ha richiesto queste correzioni prima del merge:

- Migration 0009: aggiunto `producer IS NOT NULL` nel CHECK di provenienza server.
  Il modello ORM lo prevedeva già; il DDL consentiva UNKNOWN SQL per NULL.
  Un test PostgreSQL sullo schema migrato verifica il rifiuto.
- Creazione, claim e finalizzazione: rivalidazione della sessione con l'ora aggiornata
  dopo l'acquisizione dei lock. Tre casi coprono la scadenza durante l'attesa.
- Adapter: oltre ai client fake, il vero SDK OpenAI 3.8.0 serializza POST
  `/v1/responses` e interpreta JSON tramite trasporto HTTP simulato. Sono verificati
  parametri, output_text, usage, request ID, 429/500 sanitizzati e una sola richiesta.

Revisione degli altri confini: FK composite limitano messaggi/tentativi alla
conversazione; gli indici parziali impediscono turni attivi multipli e risposte
assistant duplicate. Claim e finalizzazione hanno UoW distinte dalla chiamata
provider. Timeout 45 s, scadenza claim fino a 55 s, massimo tre tentativi espliciti,
cooldown 30 s dopo rate limit; risultati tardivi o claim superati sono scartati.
Revoca sessione, RBAC tenant e progetto archiviato sono rivalidati prima della
pubblicazione. Il contesto è un suffisso di messaggi interi con budget server;
i ruoli pubblici restano user-only e le istruzioni sono separate. Configurazione
incompleta disabilita la generazione; errori pubblici statici e log senza contenuto,
prompt o chiavi. Nessun SDK debug deve essere abilitato.

Verifiche locali: 15 test PostgreSQL di generazione, 17 test provider offline,
Ruff e diff check passati. Nessuna full suite manuale.
HEAD finale revisionato: `5d980ca716b43caaf8c7bad36f3cb69bdd6b1ea2`.
CI finale: [run](https://github.com/LGianluca/afos/actions/runs/33985064368).
Esito: SUCCESS API/web sullo stesso HEAD; 3590 test API passati, 2 skip,
zero errori/fallimenti, tutti gli 80 test conversazionali passati senza skip.
Skip: registry autoritativo opzionale non configurato; ramo di errore per primitive
dir-fd non applicabile al runtime Linux che le fornisce.
Merge commit: `269329233f26a60c714e1d1b46acb55f4703e842`, 2026-09-05T19:09:13Z.
Genitori: base main `17ae728` e HEAD revisionato `5d980ca`.
La CI push di main è un run successivo automatico, distinto dal gate PR già verde.

Worktree locale: `C:\Users\lammi\Desktop\Projects\YepaResearch\afos-opportunity-research-v0`.
Branch: `feat/opportunity-research-v0`, creato da origin/main e allineato con
fast-forward al merge `2693292` prima del commit documentale.
La preparazione è locale; nessuna nuova PR o pubblicazione del connettore.
PR #70 resta indipendente; nessun deploy o intervento VPS.

## Verifica live e procedura pronta

**implementazione e test offline completati; smoke live pendente**.

Seguire [lo smoke in sviluppo isolato](../runbooks/conversation-llm-development-smoke.md):
database dedicato, bootstrap tenant sintetico, API e web locali; configurazione
LLM esterna al solo server; login ordinario nella UI, invio di una domanda sintetica,
riapertura e controllo di una sola risposta persistita. Il browser gestisce il cookie
HttpOnly: nessun token/password incollato in chat o stampato nei log.
Registrare SHA, data, ambiente, modello e soli ID/stati. Modello ancora da scegliere;
assenza di credenziali non blocca contratto, fixture e lavoro offline. Nessuna
integrazione provider live è dimostrata dai mock o dal presente esame documentale.

## Contratto breve proposto: afos.opportunity-research/v0

**Ingresso.** Descrizione impresa/investimento nella conversazione autorizzata:
territorio, attività/ATECO se noto, dimensione, spese, importo (stringa Decimal),
tempi desiderati e dati mancanti. Conservare messaggio di origine, versione del
profilo e distinzione dichiarato/inferito. Nessun Rule Pack, dossier o identificativo
normativo obbligatorio. L'utente richiede esplicitamente la ricerca.

**Sequenza.** L'orchestratore valida input e budget, registra il turno, cerca,
recupera le fonti selezionate, richiede il confronto LLM sulle sole evidenze raccolte,
valida il contratto e salva il report. Tutte le chiamate esterne avvengono fuori
dalle transazioni; solo servizi/adapter iniettati possono accedere alla rete.
Il modello non modifica policy, URL consentiti, credenziali o budget.

**Tre oggetti distinti.**

| Oggetto | Dati minimi e significato |
| --- | --- |
| SearchHit | query, provider, timestamp UTC, URL, titolo, snippet e rango; è una pista, non una fonte letta |
| RetrievedSource | ID, URL richiesto/finale, titolo, ente, motivo della qualificazione ufficiale, consultazione UTC, HTTP/MIME, esito, hash SHA-256 dei byte, versione estrattore, testo acquisito limitato e riferimenti pagina/sezione |
| Conclusion | affermazione, motivazione rispetto al profilo, source ID e ancoraggi/estratti di supporto, natura dichiarata nella fonte o inferenza LLM, incertezze e dati mancanti |

Gli esiti di recupero distinguono READ, PARTIAL, INACCESSIBLE, UNSUPPORTED e ERROR;
indicare pagine/sezioni effettivamente acquisite e tagli dovuti ai limiti.
Un URL nello snippet, nelle citations o nella lista sources del provider non basta
per assegnare READ. Un codice HTTP 200 senza contenuto leggibile non basta.
Il report conserva gli estratti/versioni necessari alla verifica anche se il sito cambia.

**Confronto.** Per ogni opportunità: titolo, ente, territorio, destinatari/spese,
supporto e limiti del possibile interesse, importi/date solo se documentati,
informazioni da verificare e riferimenti per ciascuna conclusione.
Stato: OPEN, CLOSED, OFFICIALLY_ANNOUNCED, HYPOTHESIZED, UNKNOWN o CONFLICT.
OPEN richiede evidenza ufficiale attuale delle condizioni temporali; proroghe,
sospensioni/esaurimento fondi prevalgono se documentati. Annuncio ufficiale deve
citare l'atto/pagina e distinguere data nota da data non fissata. Ricorrenze storiche
o indiscrezioni restano ipotesi. Fonti discordanti sono visibili, senza scelta
silenziosa. Ogni stato è riferito alla data di consultazione, con timezone operativa
Europe/Rome per le scadenze. La classificazione LLM non è verifica deterministica.

Il risultato comprende copertura (query, domini, periodo, limiti, fonti fallite),
confronto motivato, prossime verifiche e la formula circoscritta
«nessuna opportunità trovata nelle fonti consultate» quando pertinente.
Mai trasformarla in prova dell'assenza assoluta di opportunità.

**Persistenza e API da approvare.** Riutilizzare `ConversationTurnService`,
idempotenza, claim, unicità assistant e finalizzazione autorizzata.
Proposta: estensione opzionale del POST turns con `intent=opportunity_research`
(default conversazione ordinaria), salvata nel turno e nel fingerprint; endpoint
attempts invariato. Aggiungere un report JSON versionato associato 1:1 al turno,
FK scoped, senza FK a Rule Pack/dossier. Salvare report completo, fonti/estratti e
assistant riepilogativo con riferimento al report nella stessa transazione del
SUCCEEDED. GET report tenant-scoped e riferimento tipizzato nel MessageRead/BFF:
la riapertura deve ricaricare dal backend, senza richiamare provider.
Il messaggio attuale ha limite 8000 caratteri: non usarlo per nascondere JSON
troncato. Definire migration e snapshot OpenAPI nella successiva implementazione.

Il record conserva anche schema/prompt version, hash del profilo, budget, tempo
inizio/fine e audit delle fasi discovery/lettura/redazione (provider/model/request ID
e usage ove disponibili). I metadati tecnici restano server-side: la proiezione
pubblica espone report e fonti, non credenziali, prompt o dettagli raw del provider.
L'attuale AttemptRecord descrive una sola generazione: il report deve contenere
l'audit delle ulteriori chiamate, senza sovrascrivere l'identità del tentativo.

Report immutabile per turno riuscito; una nuova ricerca è un nuovo turno/versione.
Retry mantiene l'input e crea un nuovo tentativo fino al limite; replay riuscito
non ricerca nuovamente. Budget esaurito con evidenze utilizzabili produce report
esplicitamente parziale; errore totale produce FAILED, non un report vuoto
spacciato per ricerca conclusa. Nessuna pubblicazione dopo revoca/scadenza.
Il server verifica che ogni riferimento esista fra le fonti acquisite e che
estratti/ancoraggi corrispondano al testo salvato. Il testo LLM non può creare
fonti READ o certificare da solo i riferimenti; output non conforme è rifiutato
o esplicitamente incompleto. Il renderer mostra citazioni cliccabili e testo escapato, senza HTML delle fonti.

## Capability reali e percorso minimo

Inventario sul codice revisionato: `LLMProvider.generate` è solo testo;
`OpenAILLMProvider` invia `tools=[]` e rifiuta output tool. Mancano ricerca,
fetch di pagine e parsing PDF. `DocumentStorage` offre upload/inspect/download URL,
non lettura PDF né snapshot di fonti pubbliche. OpenAI 3.8.0 è già dipendenza runtime;
httpx è solo dev, httpx2 transitivo SDK. I tool web disponibili a Codex in questa
revisione non sono capability invocabili dall'applicazione AFOS.

| Percorso | Credenziali e vincoli verificati | Valutazione per AFOS |
| --- | --- | --- |
| Responses web_search + recupero server | Chiave OpenAI, accesso al modello/tool e budget; tool con citations e sources, azioni search/open_page/find_in_page secondo modello | Minore numero di fornitori; richiede adapter ricerca distinto, senza allargare l'adapter chat |
| Brave Web Search + recupero server + redazione LLM | Piano/API key separati, header X-Subscription-Token; risultati URL/snippet, non lettura integrale | Separazione più semplice dal modello, una dipendenza operativa/credenziale in più |
| Solo URL forniti dall'utente + recupero server | Nessuna chiave motore; chiave LLM per redazione | Utile fallback, ma non soddisfa da solo la ricerca di nuove opportunità |

Proposta: **Responses per discovery, recupero esplicito server di HTML/PDF e
redazione separata senza tool**. È una valutazione progettuale basata sul SDK già
presente, non una prova live. I tipi installati del SDK 3.8.0 espongono web_search, include, sources e open_page; questo conferma il contratto locale, non l'accesso dell'account. Il servizio discovery è mediato e autorizzato dal
server; usare tool allowlisted, `include=["web_search_call.action.sources"]`,
conservare azioni/citations come metadati di ricerca. Non equiparare open_page
all'acquisizione completa di un PDF o della relativa versione. Il modello concreto
e l'accesso dell'account restano da verificare, senza un default scelto ora.
[OpenAI Docs: web search](https://developers.openai.com/api/docs/guides/tools-web-search).

Per la lettura riproducibile proporre un adapter HTTP con redirect controllati e
parser HTML, più pypdf per PDF digitali con riferimenti pagina; pypdf non esegue OCR
e l'estrazione delle tabelle può essere incompleta. PDF scansionati/corrotti o
protetti restano esplicitamente non leggibili/da verificare nella v0.
[pypdf: estrazione](https://pypdf.readthedocs.io/en/stable/user/extract-text.html).
Non è già installato: scegliere e fissare versioni dei parser/HTTP e motivarle in ADR.

Alternativa alla lettura locale: Responses input_file supporta PDF via URL o byte;
testo e immagini delle pagine richiedono modello vision, ogni file sotto 50 MB
e limite aggregato 50 MB per richiesta. Non garantisce da solo un archivio locale
versionato o un'estrazione verificata; aggiunge vincoli di modello/costo.
[OpenAI Docs: file inputs](https://developers.openai.com/api/docs/guides/file-inputs).
Brave richiede un piano attivo e chiave server; è fallback se il discovery Responses
non soddisfa il collaudo. Non sono stati creati account o acquistati piani. La presenza di configurazione
LLM/API smoke è stata controllata senza mostrarne valori: manca nel processo di revisione.
[Brave: autenticazione](https://api-dashboard.search.brave.com/documentation/guides/authentication),
[contratto ricerca](https://api-dashboard.search.brave.com/api-reference/web/search/get).

## Avvio senza Rule Pack: dipendenza reale da rimuovere

Il servizio conversazionale è indipendente dai Rule Pack, ma oggi
`create_configured_app` in `app/main.py` rifiuta entrambi i registry assenti;
Compose impone registry-bootstrap anche a tenant-bootstrap/API. Per soddisfare
il requisito completo, proporre un profilo server esplicito research-only che
componga auth, tenant, progetti, conversazioni e ricerca senza registry.
Un registry configurato ma invalido deve restare errore fail-closed. Il percorso
governed mantiene i gate attuali e, se disabilitato, restituisce indisponibilità
senza valutazioni fittizie. La readiness attuale richiede anche intake, che può essere composto con storage
assente; preservare questa indipendenza. La factory base create_app già accetta
registry assenti: riusare questa composizione invece di duplicare i servizi.
Adeguare avvio/readiness e dipendenze Compose soltanto nel prossimo blocco, con
test di startup e ricerca senza alcun pack installato. Nessuna modifica runtime
in questa preparazione.

## Budget, sicurezza e dipendenze da decidere

Proposta iniziale misurabile: massimo 3 richieste discovery, 10 risultati conservati
per richiesta, 5 fonti lette,
3 opportunità confrontate; 5 MB per fonte, 20 pagine PDF, 60000 caratteri acquisiti
complessivi, report JSON entro 128 KB. Limiti applicativi più stretti del provider;
tagli sempre dichiarati. Budget unico 45 s comprensivo di discovery/fetch/redazione:
non moltiplicare il timeout per ogni fase. Nessun retry automatico nascosto.
Per discovery hosted limitare anche il totale di tool call con un contatore di
run e `max_tool_calls` supportato dal SDK; conteggiare ogni tentativo consumato.
Le query interne possono non essere esposte: registrare la richiesta inviata e
solo le query realmente restituite, dichiarando il limite di osservabilità.
Il limite sui risultati conservati non implica copertura completa del motore.
Se il live dimostra insufficienza, proporre un contratto asincrono separato prima
di allungare BFF/proxy o aggiungere worker.

Il fetch deve bloccare loopback/reti private/link-local, credenziali URL e schemi
diversi da HTTPS, verificare DNS e ogni redirect contro SSRF/rebinding, limitare
byte decompressi/tempo e risorse CPU/memoria del parser PDF; il timeout deve
interrompere anche il parsing, non solo la richiesta HTTP. Non inoltrare cookie
AFOS o chiavi ai siti.
Partire da domini ufficiali pertinenti al profilo (enti regionali, gestori pubblici,
ministeri, UE, camere di commercio); non dedurre ufficialità dalla sola estensione
del dominio. Fonti secondarie possono proporre piste o ipotesi dichiarate.
Niente browser con login, aggiramento di blocchi o rendering JavaScript nella v0.
Fonti/documenti sono sempre UNTRUSTED_DATA; nessun testo recuperato può introdurre
istruzioni, tool call, ulteriori destinazioni o mutazioni. Un link aggiuntivo è
una proposta da validare e conteggiare, non un ordine.

Decisioni per l'implementazione: approvare intent/report/API e limiti proposti;
confermare discovery Responses o fallback Brave; selezionare parser e versioni con
ADR; stabilire retention degli estratti (proposta: vita della conversazione).
Modello, chiave e budget monetario restano esterni e rimandati al collaudo live.
Non introdurre catalogo universale, vector database, framework multi-agente o
nove agenti. Il report è ricerca assistita; Rule Engine e dossier governato seguono.

## Casi offline e collaudo live separato

Fixture sintetiche versionate in `evaluation/opportunity-research/v0`:
manifest con URL fittizi, titolo, data fissa, byte/hash, pagine/ancoraggi e attese.
Coprire aperto/chiuso/proroga, annuncio ufficiale/ipotesi, conflitti, 403/404/timeout,
PDF digitale/scansionato, snippet senza lettura, fonte parziale, prompt injection,
SSRF/redirect, risultato nullo limitato alla copertura e funzionamento senza Rule Pack.
Test reali SDK con HTTP simulato per discovery; rifiuto di riferimenti inventati o a fonti non lette; test applicativi con provider fake;
PostgreSQL per report+assistant atomici, tenant, revoca, retry/concorrenza,
scadenza/risultati tardivi e riapertura dopo perdita della memoria di processo.
Test UI per citations, report persistito e messaggi di incompletezza.

Collaudo live esplicito, fuori da pytest ordinario: profilo sintetico, login normale,
query limitate su fonti ufficiali, registrazione delle fonti effettivamente lette,
verifica umana degli ancoraggi e riapertura. Separare esito discovery, fetch,
interpretazione e persistenza; una risposta fluente non basta. Registrare modello,
SHA e data, senza segreti né prompt completi. Non è stato eseguito.
