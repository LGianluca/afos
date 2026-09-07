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
