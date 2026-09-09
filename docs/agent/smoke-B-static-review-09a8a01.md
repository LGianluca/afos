# Smoke B — revisione statica e procedura proposta

8 settembre 2026. Documento locale NON committato, fuori dal worktree candidato.
HEAD revisionato: 09a8a012e4c23e5c7e697422da88847dc931c493.
Worktree: C:\Users\lammi\Desktop\Projects\YepaResearch\afos-opportunity-research-v0\artifacts\pr74-provider-diagnostics.
Nessun test, polling CI, chiamata live, grant, modifica runtime o file tracciato.
Autorizzazione live corrente: soltanto prova A, subordinata alla CI verde.
Prova B NON autorizzata da questa preparazione; nessuna conversazione creata.

## Revisione statica per fase

I percorsi seguenti sono relativi al worktree candidato.

| Passaggio | Contratto e controlli nel codice | Limite / valutazione |
| --- | --- | --- |
| Messaggio → profilo | services/research_drafting.py:profile e services/opportunity_research.py:ResearchRunner._generate: message_id user esistente, quote contigua letterale, USER_DECLARED value contenuto nella quote; conflitti impediscono campi confermati | Coerente con il messaggio sintetico. ATECO non obbligatorio nel contratto; i sei campi possibili sono territory/activity/size/investment/amount/timing. Non correggere il messaggio per adattarlo al modello |
| Profilo → Exa | adapters/exa_discovery.py:discovery_query ordina territorio/investimento/tempi prima dei restanti campi; usa solo dichiarazioni, 220 caratteri per campo e data UTC, nessun LLM aggiuntivo | Troncamento deterministico per profili lunghi: rischio di perdita di dettagli, non dimostrato sul profilo sintetico preparato |
| Exa → SearchHit | exa_discovery.py:search_hits: results deve essere lista entro il limite; [] valido; URL obbligatorio HTTPS senza credenziali; title assente/null/vuoto usa URL; altri campi non richiesti; deduplica URL, snippet vuoto | id, requestId e costo non sono obbligatori. Un elemento malformato fa fallire tutta la risposta: scelta fail-closed, non recupero parziale. Un URL pubblico http viene rifiutato, coerentemente con il reader HTTPS-only |
| SearchHit → reader | adapters/research_sources.py:IsolatedSourceReader.read: subprocess con ambiente minimo, nessuna chiave; timeout fonte include attesa slot/processo | Nessuna chiamata provider. Il reader rimane separato dalla discovery; Exa non attesta l'acquisizione |
| Redirect/HTML/PDF | adapters/research_source_worker.py:public_target/acquire/parse_document: HTTPS porta 443, DNS pubblico e connessione pinned, ogni redirect rivalidato, massimo 4 richieste HTTP per fonte | Fino a 3 redirect prima della quarta risposta finale; niente downgrade, cookie, JS o OCR. 403/404 → INACCESSIBLE; PDF protetto/scansionato/HTML dinamico → UNSUPPORTED; errori/timeout → ERROR. Non inventare testo mancante |
| Fonti → confronto | ResearchRunner._generate: massimo fonti configurate; testo complessivo tagliato; almeno una fonte con passages per chiamare compare | Tutte le piste illeggibili → fallimento tecnico incomplete_output. Almeno una leggibile → confronto possibile; fonti parziali/errori rendono il report PARTIAL. Se confronto fallisce dopo fonti lette, può essere salvato un report PARTIAL con le fonti |
| Confronto → evidenze | research_drafting.py:compare richiede source_id/anchor/quote e distingue SOURCE_FACT/INFERENCE/UNVERIFIED. opportunity_research.py:ResearchReport.evidence_matches verifica quote letterale e fonte READ/PARTIAL | Verifica la provenienza, non l'implicazione semantica della claim. Date e condizioni devono essere controllate dall'operatore nel testo originale |
| Completamento confronto | adapters/openrouter_research.py:_structured e adapters/openrouter.py:complete: finish_reason=stop, assistant senza tool call/refusal, JSON Comparison valido | La modifica narrativa di edf77adc vale solo per discovery; profilo/confronto richiedono contenuto. length/tool_calls/error restano rifiutati. Nessuna continuazione o retry automatici |
| Report → persistenza | conversation_orchestrator.py:_validated_research_result/finalize; db/conversations.py e db/models/conversations.py: stessa transazione per assistant/attempt/turn/report; indice unique assistant per turno | Nessuna transazione DB attorno alla rete. Report schema <=131072 byte, DB JSONB <=150000, audit limiti separati; nessuna migrazione necessaria |
| Finalizzazione e ritardi | conversation_orchestrator.py:generate usa timeout orchestratore, controlla deadline.expired(); finalize recupera scaduti e verifica claim_token/tentativo RUNNING | Risultato tardivo non pubblicato. Sessione/principal verificati nuovamente alla finalizzazione: sessione scaduta può impedire persistenza anche dopo costi provider. Verificare sessione prima dell'invio |
| Persistenza → UI/reload | conversationWorkspace.tsx:send salva turno e avvia una generazione; refresh e useEffect fanno GET. researchReport.tsx carica report salvato con GET | Reload non genera. Ricarica report ripete solo GET. PARTIAL, informazioni mancanti e nessuna opportunità sono rappresentati distintamente; non premere Riprova risposta durante questo protocollo |

## Problemi dimostrati, rischi e proposta minima (nessun edit)

1. **Lacuna deterministica su CONFLICT, non blocco di trasporto.**
   services/research_drafting.py:compare chiede entrambe le evidenze per CONFLICT;
   services/opportunity_research.py:ResearchReport.evidence_matches non impone
   tale requisito per questo stato (controlla l'ufficialità solo per OPEN,
   OFFICIALLY_ANNOUNCED e CLOSED). Può quindi validare un CONFLICT senza le due
   evidenze contrapposte. Proposta futura minima: requisito esplicito su claim
   temporal_status e almeno due riferimenti distinti per CONFLICT, mantenendo
   quote e fonti validate; la contraddizione semantica resta revisione umana.
   Nello smoke segnalarlo come difetto qualitativo, non accettare etichetta da sola.

2. **Durata acquisizione non misurata per fase nell'audit attuale.**
   research_sources.py:read restituisce acquired_at e Source, ma non duration_ms;
   ResearchRunner aggiunge audit solo di profile/discovery/comparison. Non si può
   riportare una durata esatta per ogni fonte dai soli record. Proposta minima
   futura: metadati monotonic start/end/duration e source_id, senza testo o URL
   nei log. Per B riportare n/d per la durata fonte non acquisita; intervallo
   derivato fra fasi solo come stima esplicitamente etichettata.

3. **Limiti di contesto non equivalgono a budget token.**
   Smoke configurato per 20000 caratteri complessivi; HTML massimo 12000 per
   pagina, PDF massimo 20 pagine con passages da 12000 e limite complessivo.
   _structured invia profilo + Source completi + schema e istruzioni.
   OpenRouter limita il payload serializzato a 100000 byte; output pagato a
   4000 token, sebbene il chiamante richieda 6000. Nessuna tokenizzazione locale.
   Caratteri, byte JSON ed espansione Unicode/escape non sono equivalenti:
   input lecito secondo i limiti dei campi può superare il cap trasporto e
   fermarsi prima del POST confronto. Non dimostrato per le fonti future di B.
   Proposta minima se osservato: costruzione degli estratti con budget sul
   payload serializzato e preservazione degli anchor, senza aumentare i limiti
   o troncare le quote citate. Il troncamento output si valuta da finish_reason,
   non dal solo numero di token. Nessun limite cambiato ora.

4. **BFF: configurazione indispensabile, non difetto dimostrato dello smoke.**
   apps/web/src/lib/api/attemptTimeout.ts: valore assente → 65000 ms; richiede
   AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS=370 nell'ambiente del processo web.
   Non basta averlo nel JSON letto soltanto dall'API. Procedura sotto lo imposta
   esplicitamente. Browser ricerca è 380000 ms; niente modifica frontend.

5. **Parziale non significa fallimento tecnico.** Con almeno una fonte letta,
   timeout/errore provider confronto può produrre turn SUCCEEDED + report PARTIAL.
   Una validazione finale delle citazioni fallita, invece, produce FAILED:
   non viene salvato un report con evidenze inventate. Una lista opportunità
   vuota dopo confronto valido è un esito distinto da compare non raggiunto.

Conclusione: nessun blocco universale del percorso B dimostrato dalla revisione.
L'assenza di test/live in questa attività non certifica il funzionamento futuro.
La riuscita della sola A non verifica fonti, confronto, persistenza o UI.

## Procedura B — preparata, NON eseguita

### Condizioni necessarie

- CI verde sull'esatto candidato 09a8a012e4c23e5c7e697422da88847dc931c493.
- Prova A riuscita: risultati normalizzati utilizzabili; se A ha zero risultati,
  il contratto tecnico funziona ma non è dimostrata la disponibilità di piste
  utili a coprire acquisizione/confronto. Non inventare risultati attesi.
- Nuova autorizzazione B esplicita e credito Exa separato verificato; budget
  monetario operativo USD 0,10 comprende spesa storica e entrambe le prove.
- API smoke ferma, nessun turno attivo, lock owner.lock libero. Identificare
  esattamente eventuali processi API/web dedicati prima di arrestarli; lasciare
  servizi condivisi intatti. Nessuna assunzione su PID memorizzati in passato.

### Snapshot e applicazione locale

Directory runtime esistente:
C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0.
Prima dell'applicazione registrare HEAD/stato Git, hash ledger, numero grant e
prenotazioni, residui distinti; SQL read-only per vecchia conversazione e turno,
numero messaggi/tentativi/report e assenza RUNNING/PENDING. Conservare gli ID.
Vecchi ID: conversazione 4a1fc5f6-d551-4849-b206-33fdd6526348,
turno 8991625b-faae-48c2-b5c3-db49046defb1, esaurito 3/3.

Nel runtime pulito, dopo le condizioni/autorizzazioni:

```powershell
git status --short
git checkout --detach 09a8a012e4c23e5c7e697422da88847dc931c493
git rev-parse HEAD
```

Fermarsi su modifiche locali: nessun reset/stash automatico, pulizia artifacts,
cancellazione worktree o sovrascrittura config. Nessuna migrazione/bootstrap.
La nuova versione non introduce dipendenze: riutilizzare venv/node_modules.

DB esistente: artifacts\openrouter-smoke\data nel runtime, porta 55439.
Binario disponibile: C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe.
Verificare `pg_ctl status -D <directory-esistente>`; soltanto se spento avviare
con `pg_ctl start -D <directory-esistente>` usando configurazione conservata.
Mai initdb, nuova directory o modifica porta. PostgreSQL già attivo resta attivo.

### Grant B separato (soltanto dopo autorizzazione B)

Capienza necessaria per tutte le fasi: **+2 POST OpenRouter/+1 POST Exa/+1 ricerca**.
Sono tre POST provider totali, non tre OpenRouter. Massimo tre fonti, fino a
quattro GET ciascuna per redirect: al massimo dodici GET di acquisizione,
indipendenti dai POST pagati. Nessun tool web OpenRouter, fallback o retry.

Operazione proposta, NON invocata: caricare PersistentSmokeBudget sotto
ledger_lock e chiamare esattamente una volta:

```python
budget.grant_services(
    "exa-smoke-B-09a8a01-once",
    openrouter_posts=2, exa_posts=1, searches=1,
)
```

Usare il ledger ESISTENTE e epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0.
Il metodo è idempotente per ID/quantità; non chiamare grant legacy, non riutilizzare
l'ID A e non concedere budget all'avvio. Se dopo A il residuo è 0/0/0, atteso
prima B 2/1/1. Verificare prima e dopo quantità/storico reali, senza assumerli.
Prenotazioni non equivalgono a esecuzione remota; nessun rimborso su errore.

### Avvio API/web dedicati

File esterno già esistente:
C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json.
Non stamparlo. Controlli allowlist: discovery exa, web tool disabled, endpoint
streamlake/fp8, modello deepseek/deepseek-v4-flash (0423), zero retry/fallback,
key presenti, risultati/fonti 3, limiti token invariati, testo 20000.
Timeout ricerca 100/330/340/355/370/380, chat 100/110/125/140/150.

Comando API da eseguire nel runtime soltanto dopo autorizzazione B:

```powershell
& '.\.venv\Scripts\python.exe' scripts/openrouter_local_api.py api `
  --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json' `
  --ledger 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json' `
  --epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0 `
  --enable-live
```

Per avvio automatizzato usare Start-Process -WindowStyle Hidden con argomenti
equivalenti, log locali protetti e PID registrato; il launcher mantiene il lock
per l'intera vita. Non avviare un secondo consumer del ledger.

Nel processo web dedicato, da runtime\apps\web, impostare esclusivamente valori
server/BFF non segreti e compilare l'artefatto candidato una volta se necessario:

```powershell
$env:AFOS_API_BASE_URL='http://127.0.0.1:8000'
$env:AFOS_BFF_ATTEMPT_TIMEOUT_SECONDS='140'
$env:AFOS_BFF_RESEARCH_ATTEMPT_TIMEOUT_SECONDS='370'
npm.cmd run build
npm.cmd start
```

Questi comandi sono preparati, non eseguiti ora. Non importare EXA_API_KEY o
OPENROUTER_API_KEY nell'ambiente web. Per background usare finestra nascosta,
non -Wait. Nessuna full suite per applicare il candidato già verificato.
Controllare versione checkout/build/processi, readiness API, pagina web/sessione,
capienza 2/1/1 e zero prenotazioni aggiunte dal solo avvio. Non chiamare attempt.

### Nuova conversazione e singolo invio

Aprire http://localhost:3000 e il progetto smoke già esistente
18fe5af6-278a-438f-a8b3-af1fd62f544e. Con sessione valida creare **Nuova
conversazione** dalla UI. Annotare il nuovo ID, verificare cronologia vuota;
non usare la vecchia conversazione Yepa o il turno esaurito.

Selezionare **Cerca bandi e opportunità**. Incollare soltanto `content` dalla
fixture versionata evaluation/opportunity-research/v0/synthetic-smoke-profile.json
(messaggio sotto). Non incollare l'ID fixture: la UI genera il nuovo message_id.
Premere **Invia una sola volta**. Il codice esegue POST turno e poi POST tentativo;
queste sono richieste browser/BFF, NON i tre POST provider. Niente Riprova risposta.

> Caso interamente sintetico per uno smoke test: non descrive Yepa Research né altre aziende reali. Considera esclusivamente questo profilo.
> Impresa manifatturiera ipotetica che produce componenti meccanici; per il test è dichiarata piccola impresa, con 12 addetti. Sede dell’investimento: Torino, Piemonte, Italia. Investimento: acquisto e implementazione di un sistema ERP e formazione del personale al suo utilizzo. Importo complessivo: 40.000 EUR. Avvio previsto: gennaio 2027; investimento non ancora avviato, per ipotesi di test. ATECO specifico e altri requisiti economici/amministrativi non verificati.
> Cerca opportunità aperte oppure ufficialmente annunciate alla data della ricerca, pertinenti a questo investimento. Usa fonti ufficiali e distingui fatti documentati, inferenze e dati non verificati. Riporta fonti, date, condizioni, scadenze e informazioni mancanti; non attestare l’ammissibilità.

Non scegliere un bando atteso né correggere il profilo a posteriori per farlo
corrispondere alle piste. Attendere l'esito; il cooldown non implica lavoro attivo.

### Verifica read-only dopo l'invio e reload

Registrare IDs nuovo turno/tentativo/messaggio/report. SQL/GET di sola lettura:
un messaggio user e al massimo un assistant; un tentativo, stato coerente,
report/audit sullo stesso turno e nessun RUNNING residuo. Vecchi record invariati.
Per un percorso con fonti leggibili e confronto completo: due nuove prenotazioni
OpenRouter e una Exa, una ricerca. Se si arresta prima, usare il consumo effettivo
e non attribuire tutte le chiamate previste; [] Exa salta reader/confronto.

Salvare snapshot ledger/count/hash e conteggi messaggi. Ricaricare la pagina una
volta, aprire report e fonti/estratti. Verificare che le richieste siano GET,
nessun nuovo tentativo/assistant/evento ledger. Il pulsante Ricarica report è
GET, non Riprova risposta. Non esportare cookies o header nelle evidenze.

## Checklist esito

- [ ] Tecnico: fase raggiunta, HTTP, normalizzazione, persistenza unica, reload
  senza rigenerazione, nessuna elaborazione attiva e nessun retry.
- [ ] Pertinenza: territorio Torino/Piemonte, piccola manifattura/12 addetti,
  ERP e formazione, EUR 40000 e avvio gennaio 2027; discrepanze dichiarate.
- [ ] Date/condizioni: quote confrontate con estratti e fonte pubblica originale;
  apertura futura distinta da misura oggi aperta; proroghe/sospensioni e data
  ricerca considerate; fonte ufficiale effettivamente qualificata. Nessuna
  aspettativa inventata sulla presenza di bandi specifici.
- [ ] Supporto: ogni claim controllata semanticamente; quote esatta non basta
  a provarne il significato. Inferenze e non verificati espliciti, domande su
  requisiti ignoti; nessuna ammissibilità deterministica attribuita al modello.
- [ ] Esito: COMPLETED tecnico non significa opportunità pertinenti garantite;
  PARTIAL correttamente dichiarato non è automaticamente errore tecnico;
  zero risultati Exa, zero opportunità dopo confronto e confronto non raggiunto
  sono tre situazioni distinte. CONFLICT richiede revisione delle due evidenze.
- [ ] Metriche: durata profile/discovery/comparison dall'audit, durata turno
  separata; fonti n/d se non misurate. Token/costo modello disponibili; Exa
  estimated_cost_usd distinto da cost_usd ignoto, mai null=zero. Totali noti
  e componenti ignote distinti; budget operativo USD 0,10 non garantito da AFOS.

Documento da includere nel prossimo checkpoint dopo revisione; non certifica
CI verde, prova A riuscita, budget B concesso o applicazione locale.
