# Conversation LLM Slice v0

**implementazione e test offline completati; smoke live pendente**.
Procedura con autenticazione ordinaria e dati sintetici:
[smoke in sviluppo isolato](../runbooks/conversation-llm-development-smoke.md).

La conversazione parte da home, navigazione o progetto, senza richiedere un dossier.
Il progetto mantiene il contesto persistente; i messaggi e lo stato dei turni si
riaprono dal backend. Le risposte sono assistenza generale, non esiti del Rule Engine.
Nessun tool, streaming, memoria vettoriale, scheduler o worker in questa slice.

## Contratto e transazioni

Prefisso: `/v1/organizations/{organization_id}/workspaces/{workspace_id}`.

| Operazione | Comportamento |
| --- | --- |
| POST `/conversations` | Crea conversazione, eventualmente progetto, con chiave persistente |
| GET `/projects/{project_id}/conversations` | Elenco paginato per progetto |
| GET `/conversations/{id}` | Verifica scope e collegamento al progetto |
| GET `/conversations/{id}/messages` | Messaggi ordinati per sequenza, cursore scoped |
| POST `/conversations/{id}/messages` | Rimane user-only; rifiuta inserimenti durante un turno attivo |
| POST `/conversations/{id}/turns` | Salva user e PENDING atomicamente; `content`, `idempotency_key` |
| GET `/conversations/{id}/turns` | Turni più recenti prima, paginati; recupera scaduti, comunica disponibilità |
| POST `/conversations/{id}/turns/{turn_id}/attempts` | Claim breve, generazione non streaming, finalizzazione breve; sola `idempotency_key` |

Ogni scrittura riusa principal/sessione, RBAC tenant e stato progetto del servizio
Project. User e turno sono atomici; risposta assistant e SUCCEEDED sono atomici.
Il lavoro SQLAlchemy sincrono di orchestrazione usa thread separati dall'event loop;
nessuna sessione/transazione/lock attraversa la chiamata provider asincrona.
Prima di pubblicare si rivalidano principal, autorizzazione e progetto attivo.
Una revoca o archiviazione impedisce la pubblicazione; il risultato viene scartato.
Il tentativo rimasto RUNNING sarà recuperato come scaduto da un GET autorizzato.

Indice UNIQUE parziale: un solo PENDING/RUNNING per conversazione. Chiave del
messaggio scoped a conversazione e utente; chiave del tentativo scoped al turno.
Ogni claim ha ID, token, numero e scadenza. Una chiave già registrata non genera
di nuovo; richieste durante RUNNING leggono lo stato. Anche indisponibilità
configurativa registra un tentativo FAILED senza modello, token usage o chiamata.
Massimo tre tentativi; dopo rate limit attendere 30 secondi. Il retry di un turno
preceduto da un nuovo messaggio è rifiutato per evitare risposte fuori ordine.

PENDING scade dopo 120 secondi; RUNNING scade dopo timeout provider + 10 secondi.
GET turns, create turn e claim recuperano gli scaduti sotto lock, senza generare.
Una risposta tardiva o appartenente a un claim superato non può essere persistita.
In caso di crash dopo salvataggio user o dopo provider, reload e retry esplicito
recuperano il flusso. Nessuna esecuzione autonoma garantita a browser chiuso.
L'unicità della risposta è locale: timeout o crash possono produrre richieste e
costi ripetuti presso OpenAI. Non si promette exactly-once della rete.

## Provider e contesto

`LLMProvider` è un port piccolo di testo; l'adapter OpenAI usa SDK Python 3.8.0,
Responses API, `store=false`, `truncation=disabled`, nessun tool né previous response.
I retry SDK sono disabilitati (`max_retries=0`). Timeout complessivo asincrono e
timeout SDK sono limitati a 45 secondi. Output incompleto, rifiutato, vuoto,
inaspettato o oltre 8000 caratteri non diventa una risposta assistant.

Il contesto è costruito nella UoW autorizzata dalla sola conversazione, fino alla
sequenza del messaggio user del turno. Politica `conversation-v0.1`: suffisso
contiguo degli ultimi 40 messaggi user/assistant, massimo 24000 caratteri Unicode;
messaggi interi, nessun riassunto o cancellazione. Si eliminano dal solo contesto
gli eventuali assistant iniziali senza domanda. L'ultimo user è sempre incluso
perché il budget minimo configurabile è 8000 caratteri. I limiti non sono stime
di token: l'eventuale rifiuto del contesto da parte del modello fallisce senza
troncatura implicita. Nei tentativi si persistono conteggi, sequenza massima,
versione prompt, modello e budget richiesti per ricostruire l'input.

Le istruzioni applicative versionate sono separate dai messaggi non attendibili.
Il provider non sceglie tenant, provenienza o operazioni DB. I ruoli letti sono
user/assistant/tool, ma tutte le API di scrittura pubbliche accettano solo user.
Gli assistant sono scritti dal solo percorso interno con autore umano nullo,
turno/tentativo scoped e produttore `afos-orchestrator-v0`. Il ruolo tool è riservato
nel contratto di persistenza; non viene prodotto né eseguito in questa slice.

## Configurazione e rete

| Variabile API | Requisito/default |
| --- | --- |
| `AFOS_LLM_PROVIDER` | `openai` per abilitare; assente/disabilitato = generazione indisponibile |
| `AFOS_LLM_MODEL` | Obbligatorio, nessun modello predefinito |
| `OPENAI_API_KEY` | Segreto iniettato sul server, mai Git, frontend, log o chat |
| `AFOS_LLM_TIMEOUT_SECONDS` | 45; intervallo 1–45 |
| `AFOS_LLM_MAX_OUTPUT_TOKENS` | 1500; intervallo 16–2000, include ragionamento |
| `AFOS_LLM_CONTEXT_MESSAGES` | 40; intervallo 1–100 |
| `AFOS_LLM_CONTEXT_CHARACTERS` | 24000; intervallo 8000–64000 |

Configurazione incompleta/invalida disabilita solo la generazione. Persistenza,
letture e altre capability restano accessibili. Il browser vede uno stato statico,
senza modello, request ID, configurazione o messaggi d'errore del provider.

La compose base rimane senza egress API. L'overlay opzionale
`infra/compose.llm.yaml` aggiunge ambiente API e rete di uscita. Va incluso
esplicitamente dopo `infra/compose.yaml`, con modello e chiave forniti dall'ambiente
operativo sicuro. Non fornire questo ambiente al container web. L'overlay offre
egress generale al container API: eventuali restrizioni di destinazione vanno
applicate dal gestore infrastrutturale. Non è stato eseguito alcun deploy.

Catena timeout: provider ≤45 s, claim ≤55 s, BFF 65 s, browser 70 s, Caddy 75 s
per il solo percorso attempts. Gli altri timeout proxy restano 30 s. La grace
di arresto esistente può interrompere un turno: il recupero per scadenza copre
anche questo caso. Prima di distribuire impostare la revisione attesa Alembic a
`20260905_0009`; gli esempi storici di altri gate non vengono applicati implicitamente.

## Migrazione, osservabilità e verifica

`20260905_0009` aggiunge turns/attempts e provenienza dei messaggi server, mantenendo
validi i messaggi user preesistenti. Vincoli scoped, sequenza unica, input unico,
chiave/numero/token tentativo unici, indice assistant unico per turno.
Downgrade a 0008 rifiutato se esistono turni o messaggi server, anche falliti:
nessuna cancellazione implicita di audit o risposte. Senza tali dati il rollback
ricostruisce lo schema user-only. Eventuale rollback con dati richiede un piano
operativo umano di conservazione: non è autorizzato da questa implementazione.

DB: stato, ID turno/tentativo, tempi e durata, modello richiesto/risolto, request ID,
usage input/output disponibili. Log strutturati: identificativi, stato di
pubblicazione, durata e usage; niente testo, prompt, credenziali o eccezioni raw.
Non abilitare `OPENAI_LOG=debug` o SQL echo per dati sensibili.

Harness: `test-domain conversations`, più identity/projects/runtime/boundaries
per i relativi confini. PostgreSQL reale per concorrenza e migrazione. Test
ordinari provider includono il vero SDK con trasporto HTTP simulato (serializzazione
Responses, parsing e 429/500 senza retry), oltre ai fake per gli output anomali;
non usano credenziali o rete LLM e non costituiscono integrazione live.
`npm run test:conversations` usa Playwright su build di produzione e server HTTP
sintetico locale; richiede prima `npm run build` e `npx playwright install chromium`.
Su Windows può usare Edge con `AFOS_BROWSER_EXECUTABLE` impostato al suo eseguibile.
Verifica creazione, errore invio/testo conservato, chiave stabile, errore generazione,
reload, retry, ripresa dal progetto e layout; screenshot in `artifacts/conversation-ui`.
La CI conserva screenshot e JUnit. La full suite API resta solo al gate CI.

Smoke live separato: `python apps/api/scripts/conversation_llm_smoke.py --confirm-live`.
Richiede un'API già configurata e `AFOS_SMOKE_API_BASE_URL`, `AFOS_SMOKE_SESSION_TOKEN`,
`AFOS_SMOKE_ORGANIZATION_ID`, `AFOS_SMOKE_WORKSPACE_ID`. Crea progetto/conversazione
sintetici, invia una domanda, genera e rilegge user/assistant; stampa solo ID/stato.
Lascia tali record per audit. Senza `--confirm-live` non scrive e non chiama provider.
Non è un test ordinario. Non eseguito in questa consegna: modello, chiave e ambiente
API live di smoke non sono configurati; i test UI sintetici non lo sostituiscono.

## Prossimo contratto

La ricerca documentata delle opportunità è il prossimo valore operativo:
descrizione impresa/investimento, discovery, lettura delle fonti, confronto motivato
e report persistito nella conversazione, anche senza Rule Pack.
Vedere il [report e contratto proposto](../agent/opportunity-research-v0-report.md)
e la [roadmap aggiornata](../roadmap.md). Nessun connettore è ancora implementato.

Il collegamento a `services/governed_evaluation.py::get_form/evaluate`, con
progetto+dossier e snapshot autoritativo, è successivo. Quando attivato conserverà
ID/hash snapshot e versioni, separazione dal giudizio LLM e rilascio umano del
dossier esterno. Nessun dossier fittizio o verifica deterministica attribuita
alla ricerca LLM.

Fonti ufficiali verificate prima dell'implementazione:
[Responses API Python](https://developers.openai.com/api/reference/python/resources/responses/methods/create),
[SDK Python, retry, timeout e request ID](https://developers.openai.com/api/reference/python).
