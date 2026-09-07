# Opportunity Research v0: configurazione e smoke separato

Implementazione offline disponibile; integrazione live da collaudare esplicitamente.
Nessun modello commerciale predefinito, nessun deploy o intervento VPS autorizzato.

## Configurazione locale

Seguire il setup Python 3.13/Node 22 del [development harness](../agent/development-harness.md).
Usare PostgreSQL dedicato e dati sintetici. Applicare Alembic fino a `20260907_0010`.
Riutilizzare bootstrap tenant e login UI del
[runbook conversazionale](conversation-llm-development-smoke.md), con le differenze qui sotto.

Nel solo ambiente server esterno a Git:

| Variabile | Valore/effetto |
| --- | --- |
| AFOS_RUNTIME_PROFILE | `research` per avvio senza registry; default `governed` invariato |
| AFOS_RESEARCH_PROVIDER | `openai`; assente/diverso disabilita la ricerca |
| AFOS_RESEARCH_MODEL | Modello scelto dall'operatore, compatibile Responses web_search e structured outputs; nessun default |
| OPENAI_API_KEY | Segreto iniettato nel server; mai in frontend, chat o log |
| AFOS_RESEARCH_TIMEOUT_SECONDS | 45, tetto complessivo riducibile |
| AFOS_RESEARCH_TOOL_CALLS | 3, massimo tool call hosted discovery |
| AFOS_RESEARCH_RESULTS | 10, intervallo 1–30 |
| AFOS_RESEARCH_SOURCES | 5, intervallo 1–5 |
| AFOS_RESEARCH_DOWNLOAD_BYTES | 5000000, massimo per fonte |
| AFOS_RESEARCH_PAGES | 20, massimo per PDF |
| AFOS_RESEARCH_TEXT_CHARACTERS | 60000, massimo totale acquisito |
| AFOS_RESEARCH_SOURCE_SECONDS | 8, intervallo 1–10, incluso parsing |
| AFOS_RESEARCH_OFFICIAL_DOMAINS_JSON | Oggetto JSON host esatto → ente/motivazione, estende la mappa curata; non un elenco fornito dall'LLM |

Limiti invalidi rendono la ricerca indisponibile senza bloccare la cronologia.
Configurazione chat AFOS_LLM_* indipendente: si può abilitare solo la ricerca.
Il profilo research consente registry assenti; **non impostare percorsi vuoti**.
Un percorso esplicito invalido impedisce l'avvio. I percorsi governati senza registry
restano indisponibili. Non serve un Rule Pack fittizio.

Avvio API da `apps/api`: `python -m uvicorn app.main:create_configured_app --factory`.
Web da `apps/web`: `npm start`, con AFOS_API_BASE_URL sul server BFF.
Per HTTP locale usare AFOS_SESSION_COOKIE_SECURE=false e origini/host coerenti.
Non stampare environment file o valori di segreti per verificare la configurazione.

## Variante Compose di sviluppo senza registry

`infra/compose.research.yaml` è standalone, non un overlay del Compose governato.
Richiede PostgreSQL dedicato già raggiungibile dai container; non include bootstrap
registry, storage o dati di produzione. Non avviare lo stack governato per questo smoke.

Impostare AFOS_RESEARCH_ENV_FILE sul percorso di un file esterno con configurazione
API/database, credenziali sintetiche di bootstrap e configurazione research.
I nomi sono quelli sopra e nel runbook conversazionale. Impostare anche
AFOS_EXPECTED_ALEMBIC_REVISION=20260907_0010. Eventuali file di segreti referenziati
devono essere disponibili nel container tramite un mount locale esplicito; in
alternativa iniettare AFOS_DATABASE_URL dal gestore di segreti.

```text
docker compose --project-directory . -f infra/compose.research.yaml build
docker compose --project-directory . -f infra/compose.research.yaml run --rm api python -m app.cli.migrate
docker compose --project-directory . -f infra/compose.research.yaml run --rm api python -m app.cli.bootstrap_tenant
docker compose --project-directory . -f infra/compose.research.yaml up -d
```

API su loopback 8010, web su 3010. Configurare allowed origins per localhost:3010
e trusted hosts includendo `api`; database locale al computer host non è il
loopback del container. Nessun comando sopra è stato eseguito per la consegna offline.

## Collaudo live esplicito

1. Confermare budget monetario esterno minimo, modello, accesso web_search e dati sintetici.
   In assenza di configurazione annotare “smoke live non eseguito”; nessun fallback
   alla memoria del modello deve apparire come ricerca aggiornata.
2. Login normale dalla UI; non estrarre cookie/token. Nuova conversazione, attività
   “Cerca bandi e opportunità”. Inviare “Cerco bandi per la mia azienda”. Verificare
   domanda sui dati mancanti e report NEEDS_INFORMATION persistito.
3. Rispondere con regione/comune, attività e investimento sintetici; aggiungere
   dimensione, importo in testo e tempi quando noti. Controllare profilo e provenienza.
4. Verificare discovery distinta da lettura: URL in piste non basta; fonti devono
   mostrare acquisizione, estratti e limiti. Esaminare manualmente date e citazioni;
   un annuncio generico non prova una futura apertura. Controllare una fonte PDF
   testuale e una pagina HTML quando disponibili entro il budget.
5. Verificare stati non verificati/conflitti e acquisizioni parziali, senza dichiarazioni
   di pre-ammissibilità. Se tutte le letture falliscono, il turno deve risultare fallito,
   non una ricerca conclusa senza opportunità. Un timeout con evidenze può produrre
   PARTIAL senza confronto completo.
6. Ricaricare e riaprire dal progetto: report invariato e nessuna nuova chiamata esterna.
   Ripetere una ricerca come nuovo messaggio crea un nuovo report, senza sovrascrivere.
   Un solo retry esplicito sul turno fallito; niente retry automatici nascosti.
7. Registrare SHA, data UTC, modello, ambiente, soli ID/stati, fonti consultate e verifica
   umana delle citazioni. Non registrare chiave, cookie o prompt completi. Logout.

Il limite di 45 s potrebbe essere stretto per alcuni modelli e fonti: il collaudo
deve misurare questo limite, non aumentarlo implicitamente o trasformare la slice
in un sistema asincrono. Test SDK simulati e browser sintetico non provano accesso live.

## Conservazione

Report e audit limitati restano nel turno, con la cronologia. Archiviare il progetto
non cancella gli estratti. Nessun TTL, eliminazione automatica o cancellazione dai
backup implementati. I documenti originali non vengono archiviati. Dettagli e limiti
nell'[ADR](../architecture/adr-opportunity-research-v0.md).

## Prossimo smoke dopo la revisione #73: piano, non autorizzazione ai costi

Provider/modelli e tetto monetario saranno concordati nel prossimo passaggio.
Il budget seguente è proposto e non autorizza chiamate live. Usare il tree integrato
della #73, Python 3.13, Node 22 e PostgreSQL dedicato, senza dati cliente.

Configurazione nativa verificata sui loader e sulle CLI:

| Processo | Variabili necessarie |
| --- | --- |
| API e CLI DB | `AFOS_DATABASE_URL_FILE` verso file esterno protetto, oppure URL iniettato in `AFOS_DATABASE_URL`; usare una sola modalità |
| Migrazione | `AFOS_EXPECTED_ALEMBIC_REVISION=20260907_0010` |
| Primo bootstrap | `AFOS_BOOTSTRAP_ADMIN_EMAIL=afos-smoke@example.com`, `AFOS_BOOTSTRAP_ADMIN_DISPLAY_NAME=Operatore sintetico`, `AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE` esterno, `AFOS_BOOTSTRAP_ORGANIZATION_NAME=Impresa sintetica smoke`, `AFOS_BOOTSTRAP_WORKSPACE_NAME=Ricerca sintetica` |
| API locale | `AFOS_ENV=local`, `AFOS_RUNTIME_PROFILE=research`, `AFOS_SESSION_COOKIE_SECURE=false`; entrambe le variabili registry assenti |
| Chat, dopo accordo | `AFOS_LLM_PROVIDER=openai`, `AFOS_LLM_MODEL` da definire, `OPENAI_API_KEY` iniettata nel solo server |
| Ricerca, dopo accordo | `AFOS_RESEARCH_PROVIDER=openai`, `AFOS_RESEARCH_MODEL` da definire, stessa chiave server; `AFOS_RESEARCH_TOOL_CALLS=1`, `AFOS_RESEARCH_RESULTS=3`, `AFOS_RESEARCH_SOURCES=3` |
| BFF web | `AFOS_API_BASE_URL=http://127.0.0.1:8000` |

API 8000/web localhost:3000 sono compatibili con i default locali di allowed origins
e trusted hosts. Gli altri limiti possono restare assenti: valgono i default finiti,
incluso timeout complessivo 45 s. Non serve configurare storage o un Rule Pack.
Il bootstrap serve solo sul database sintetico nuovo e non crea sessioni di login.
La policy email accetta l'esempio `example.com` senza controllo DNS e rifiuta `.test`;
verificato offline con `normalize_email`, senza creazione account o invio email.

Iniettare chiave e URL dal gestore di segreti nel terminale API; usare file protetti
esterni a Git per le variabili che supportano `_FILE`. `OPENAI_API_KEY_FILE` non è
implementata: la chiave deve arrivare in `OPENAI_API_KEY`. Non scrivere segreti nei
comandi o nella chat, non stampare file/env, non abilitare debug SDK, SQL echo, HAR
o registrazioni di rete. Il terminale web riceve solo la configurazione BFF.

Dopo l'accordo su modelli e budget, da `apps/api`, con ambiente già configurato:

```powershell
python -m app.cli.migrate
python -m app.cli.bootstrap_tenant
python -m uvicorn app.main:create_configured_app --factory --host 127.0.0.1 --port 8000
```

Da `apps/web`, in un terminale separato:

```powershell
$env:AFOS_API_BASE_URL = "http://127.0.0.1:8000"
npm.cmd start
```

Aprire `http://localhost:3000/landing` e usare il login UI senza estrarre cookie/token.
La verifica è manuale: non esiste un comando che certifichi automaticamente ricerca,
qualità delle citazioni e riapertura.

Budget proposto: **5 richieste Responses, 1 tool call web_search, 3 fonti e zero retry**.
Le fonti possono comportare fino a 12 GET HTTPS includendo i redirect, massimo 5 MB
per fonte/15 MB complessivi; escluso il traffico interno del motore hosted.
Massimo output 25500 token (1500 chat + 4 × 6000 ricerca): non è una previsione di
consumo né un tetto monetario. Il budget totale è procedurale: AFOS impone limiti
per turno, non un budget globale di sessione. Questo piano sostituisce per il primo
smoke il retry e la ricerca aggiuntiva opzionali della procedura generale sopra.

1. Attività Conversazione: «Sto provando AFOS con dati sintetici. Quali informazioni
   devo raccogliere per una ricerca? Non inventare dati aziendali o opportunità.»
   Una richiesta Responses; registrare solo ID/stato del turno.
2. Passare a Cerca bandi e opportunità: «Cerco bandi per un'azienda sintetica».
   Una richiesta di profilo; atteso NEEDS_INFORMATION senza web_search.
3. Rispondere: «Impresa sintetica manifatturiera con sede dell'investimento a Torino,
   Piemonte; piccola impresa con 12 addetti. Investimento: software gestionale ERP
   e formazione, preventivo sintetico di 40000 EUR, avvio previsto gennaio 2027.»
   Fino a tre richieste Responses (profilo/discovery/confronto), un web_search e tre
   fonti. Se servono altri chiarimenti o il turno fallisce, fermarsi e registrare
   l'esito: nessun ulteriore invio o retry entro questo piano.
4. Verificare estratti letterali, pagina/blocco, URL acquisito, ufficialità e limiti;
   fatti/inferenze/stato non verificato devono restare distinti. HTML e PDF solo se
   restituiti entro il budget; annotare formati non coperti senza altre ricerche.
5. Reload, ritorno al progetto e riapertura: stessi turn/report e fonti, zero nuove
   richieste Responses/web_search/acquisizione. Confrontare conteggi e soli ID
   nell'audit applicativo autorizzato/provider senza esportare prompt o segreti.
   Logout; nuove ricerche e retry richiedono un nuovo budget esplicito.
