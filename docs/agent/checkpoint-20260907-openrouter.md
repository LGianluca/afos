# Checkpoint OpenRouter provider v0 — 2026-09-07

## Correzione gate API 34225277091 — 8 settembre

Run su 57defcef6beb8384e1d807b3d2e7316aa6591074: artifact api-pytest-junit
e log API concordano, 4 failure / 0 error / 2 skip su 3857 casi.
Tutti i fallimenti sono in tests/test_conversation_openrouter_persistence.py,
test_configured_app_chat_clarification_research_reload_and_private_audit,
nelle quattro combinazioni timeout ricerca 45/330 e modello
deepseek/deepseek-v4-flash:free / deepseek/deepseek-v4-flash.
Traceback comune alla riga 184: assert len(audits[-2]["calls"]) == 3;
AssertionError: assert 4 == 3. Nessun altro test fallito nel JUnit.

Riprodotti tutti e quattro localmente, prima della modifica, con identico
traceback su PostgreSQL 17 temporaneo separato (porta 55440, database
afos_ci_repro). Il database dello smoke non è stato usato dalle fixture.
Causa: aspettativa obsoleta del test dopo 0ad180c, che aggiunge un evento
source_acquisition ai tre eventi provider. Non flakiness, problema ambiente
o quarta chiamata modello. Il comportamento applicativo è corretto.

Correzione minima nel solo test: sequenza esatta profile/discovery/
source_acquisition/comparison; esattamente tre eventi provider e tre POST;
discovery con una ricerca; metadati reader persistiti controllati esattamente
(stato/HTTP/indice, durata non negativa, caratteri acquisiti e conservati).
Invariati controlli su cinque richieste totali, budget, reload senza nuove
richieste, autorizzazione e privacy audit. Nessuna assertion eliminata per
accettare un comportamento scorretto; distinzione esplicita degli eventi.

Verifica dopo modifica: 4 casi prima falliti +6 regressioni reader/report,
10 passed, zero skip, Ruff e diff --check verdi. Nessuna full suite locale.
Fixture PostgreSQL temporanea arrestata dopo la verifica; dati di test e
artifact CI conservati in artifacts/smoke-resume/ci34225277091-*.
API smoke ancora ferma; ledger SHA256 invariato
376ed78df682811f899d0eab89f8d28d4d9a57b74206eb396a01bc61de64a6bc,
residuo 0/0/0. Nessun grant o avvio live. Preparazione autorizzata ma sospesa
fino al candidato verde; nuovo HEAD e CI riportati nella PR, senza polling.

## Isolata confronto riuscita; completo con cattura ancora da eseguire — 8 settembre

Consolidati 0ad180c (diagnostica rifiuto report/reader) e c08a3ec (probe e
chiarimenti prompt confronto) nel candidato PR74, preservando la base cdd645d.
Non attribuire al prompt la soluzione del precedente rifiuto live B: il
vincolo preciso rimane sconosciuto perché output e Source non furono conservati.

Prova isolata autorizzata eseguita una volta su c08a3ec: HTTP 200, stop/native
stop, 38759 ms, DeepSeek V4 Flash 0423 / StreamLake, input 1667/output 1657,
reasoning 0, costo USD 0.000441346486. Request ID
gen-1788869141-NDB13RGNW3vd8EzHTZmX. Report sintetico COMPLETED con una
opportunità OPEN; confronto, trasformazione e validazione superati. Replay
offline validated. Non è una ricerca completa né prova su fonti reali.

Artefatti fuori Git, credenziali assenti verificate:
C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\comparison-report-isolated-01
e C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\comparison-report-replay-01.
Grant isolated-comparison-c08a3ec-once applicato una volta e consumato.
Residuo 0 OpenRouter / 0 Exa / 0 ricerche. Ledger SHA256
376ed78df682811f899d0eab89f8d28d4d9a57b74206eb396a01bc61de64a6bc.

API arrestata ordinatamente (CTRL+C alla sola console dedicata) prima del
probe e lasciata ferma. PostgreSQL e web conservati; runtime cdd645d non
aggiornato. Dati e audit applicativi invariati durante l'isolata. Nessun
nuovo grant/avvio/inferenza nella preparazione del candidato successivo.

Il prossimo smoke completo è predisposto con cattura sintetica esplicita,
disattivata per default, e replay delle fonti effettivamente inviate al modello.
Procedura: [full-smoke-capture-runbook.md](full-smoke-capture-runbook.md).
Occorrono futura autorizzazione, CI verde sull'esatto HEAD e budget separato
2 POST OpenRouter / 1 POST Exa / 1 ricerca. Un solo invio manuale in nuova
conversazione, quindi verifica persistenza/reload; nessun retry automatico.
Budget operativo USD 0,10 invariato, non tetto garantito da AFOS.

## Prova A riuscita e preparazione B autorizzata — 8 settembre 2026

Prova A eseguita una volta su 09a8a012e4c23e5c7e697422da88847dc931c493 dopo
CI 34215377507 verde: Exa HTTP 200, 1596 ms, tre SearchHit, una richiesta ricerca
attestata, zero OpenRouter. estimated_cost_usd=0.007, costo effettivo null.
Request ID 8d7a68ea000cc79e9260a03ea719186a. Titoli/URL restano piste non acquisite;
nessuna opportunità fissata nel codice. Residuo dopo A 0/0/0.

Integrato 51ef2b81cd00ce089ec1ebdad4ef4ad5af362fcf tramite cherry-pick 1564aa3:
albero identico verificato, nessun conflitto o differenza applicativa, quindi
nessun test ripetuto. Branch separato e documento preparatorio conservati.
Registrato una sola volta il grant autorizzato exa-smoke-B-09a8a01-once:
+2 POST OpenRouter/+1 POST Exa/+1 ricerca. Residuo verificato **2/1/1**;
grant, prenotazione e osservazione A preservati, storico precedente immutato.
Budget monetario operativo USD 0,10 invariato, non tetto garantito da AFOS.

Applicazione locale subordinata alla CI verde del nuovo HEAD pubblicato.
Alla preparazione API ferma, PostgreSQL porta 55439 e web precedente porta 3000
attivi; nessun servizio modificato. Nessun invio B o nuova conversazione creati.
Dopo CI: applicare candidato, avviare API col ledger esistente e web con
scripts/smoke_b_web.py (370 s espliciti), verificare sessione/config/residui;
creare nuova conversazione sul progetto smoke e predisporre il content della
fixture synthetic-smoke-profile.json per un solo invio manuale Cerca bandi.
I turni esauriti restano invariati. Stato CI e HEAD esatti riportati nella PR.

## Guard smoke B su branch separato — 8 settembre 2026

Base 09a8a012e4c23e5c7e697422da88847dc931c493, branch
fix/smoke-b-contract-guards nel worktree artifacts/smoke-b-contract-guards.
Candidato A, runtime e PR #74 non modificati. Nessun push o nuova CI richiesta.
CONFLICT richiede due riferimenti temporali distinti e validi (source_id,
anchor, quote); non certifica contraddizione semantica. Il limite del payload
serializzato, già precedente alla prenotazione, ora restituisce audit esplicito
context_limit/serialized_payload_exceeds_limit con zero POST. Nessun taglio fonti.
Launcher/preflight web B dedicato applica 370 s BFF e rifiuta configurazioni
incompatibili; nessun avvio in questa attività. 9 test API e 3 test script
mirati passati, Ruff e gate harness verdi; non eseguita full suite.
Conservata copia integrale della [preparazione statica](smoke-B-static-review-09a8a01.md)
come documento storico; istruzioni B aggiornate nel [runbook](exa-direct-runbook.md).
Nessun live, grant, reset o misura aggiuntiva del reader.

## Correzione preparazione Exa — 8 settembre 2026

Run 34213247284 su 6c2704b: web verde, API fermata dal gate harness per I001
in scripts/openrouter_local_api.py. Rimossa soltanto la riga vuota nel blocco
import segnalato; identico comando CI pr-ready --scope harness passato dalla
directory apps/api. Nessuna modifica o esclusione del gate; nessuna suite aggiuntiva.
Configurazione esterna riparata con una sola virgola: JSON valido, chiave Exa
presente, discovery exa e server tool OpenRouter disabled. Valori preservati,
file esterno non incluso in Git. Nessun grant, chiamata provider o riavvio.
Il comando del runbook risolve lo SHA candidato con git rev-parse HEAD; usare
il nuovo HEAD pubblicato e non 6c2704b per il successivo preflight/probe.

## Implementazione Exa diretta — 8 settembre 2026

Branch feat/pr74-exa-direct-discovery, base 73da277; conserva edf77adc e tutti
i checkpoint precedenti. Discovery server-side Exa indipendente, query dal
profilo, credenziale separata, ledger per servizio con storico immutato;
reader/provenienza e report riutilizzati. [ADR](../architecture/adr-exa-direct-discovery.md)
e [runbook con preflight e prove separate](exa-direct-runbook.md).
Nessun live, grant o modifica runtime: residuo **0 POST/0 ricerche**, turno
esaurito preservato. L'implementazione non dichiara risolto il protocollo del
vecchio server tool. Passati 170 test API pertinenti (contratto Exa, OpenRouter,
ledger, reader e scadenza) e 4 test launcher/probe; Ruff verde. La fixture body
sovradimensionato ha richiesto ID breve per Windows; rieseguiti solo i casi
interessati. Nessuna full suite locale. CI del candidato riportata nella PR.

## Discovery isolata e verifica completamento — 2026-09-08

[Esito e limite della diagnosi](openrouter-isolated-discovery-completion.md):
probe singolo su 4f9e460, HTTP 200/31245 ms, tre citazioni strutturate,
finish_reason=tool_calls, conteggio ricerca null; AFOS rifiuta finish_reason_not_stop.
Corpo/tool_calls non conservati: nessuna ricostruzione del live. Corretto offline
il requisito narrativo superfluo per discovery conclusa con stop, aggiunta
diagnostica tool_calls limitata; non dichiarato risolto il blocco storico.
Residuo corrente **0 POST/0 ricerche**, turno esaurito preservato, API arrestata.
Nessun nuovo live o grant. Le sezioni seguenti conservano lo storico.

## Contratto discovery verificato — 2026-09-08

[Normalizzazione della risposta e fonti ufficiali](openrouter-discovery-response-contract.md):
il conteggio web_search_requests è opzionale nel protocollo. Corretto il rifiuto
automatico quando mancante: servono comunque attestazioni url_citation strutturate;
conteggio sconosciuto resta null, limite prenotato invariato. Diagnostica 9709477
inclusa, 31 test pertinenti passati. Runtime non aggiornato, nessun probe live;
**residuo 1 POST / 0 ricerche**, turno esaurito invariato. Aggiornato l'atteso del
probe; il testo sotto conserva le conclusioni storiche precedenti alla verifica.

## Terzo tentativo ricerca — 2026-09-08

[Diagnosi e verifica discovery isolata](openrouter-third-research-failure.md):
runtime edf1eef, profilo passato; discovery auto HTTP 200 in 46,499 s ma risposta
rifiutata incomplete_output nel client. Conteggio ricerca sconosciuto e
finish_reason storico non acquisito: distinguere i due guard con nuova diagnostica.
Fonti/report non raggiunti, turno esaurito invariato; **residuo 1 POST / 0 ricerche**.
Nessun nuovo live. Probe della sola discovery preparato offline, non end-to-end;
richiederebbe 1 POST/1 ricerca e autorizzazione separata. Storico seguente conservato.

## Preparazione autorizzata del retry — 2026-09-08

[Stato operativo e gate CI](openrouter-discovery-retry-preparation.md): PostgreSQL
esistente riavviato, hash SQL/audit identici alla chiusura; turno ricerca con due
tentativi su tre e sessioni valide. Grant esplicito +2 POST/+1 ricerca registrato
una sola volta: **residuo corrente 3 POST / 1 ricerca**. Storico e consumi intatti.
Il nuovo supporto ledger deve essere incluso nella versione con CI verde prima
dell'avvio API/web. Il vecchio launcher non va riutilizzato sul ledger esteso.

## Ripresa diagnostica — 2026-09-08

[Confronto ufficiale discovery e correzione offline](openrouter-discovery-compatibility-20260908.md):
StreamLake dichiara auto=true/required=false; corretto tool_choice della discovery
a auto, con guard usage/fonti invariati. Questo non ricostruisce il 404 storico.
CI della chiusura fallita; corretti i due blocchi harness/import Node con verifiche
mirate. API/web restano spenti; oggi anche PostgreSQL spento, directory dati presente.
Ledger/config/marker identici alla chiusura: **1 POST / 0 ricerche**, nessun grant.
Nessuna modifica applicata al runtime b19be596, nessuna riattivazione live.
Il seguito conserva integralmente il checkpoint storico del 7 settembre.

## Chiusura sessione — 2026-09-07, stato da cui riprendere

Questa sezione è il riepilogo corrente; budget/proposte nelle sezioni successive
sono storici. Nessun test, inferenza o nuova ricerca eseguiti per la chiusura.

- **Chat live riuscita**, risposta assistant unica e reload senza nuovo POST:
  turno 66e301db-5d39-4822-a498-7aa854205c5e, StreamLake HTTP 200, 20,037 s,
  215 token input / 180 output, costo USD 0,00005094845.
- **Secondo tentativo ricerca: profilo superato**, schema e provenienza validi
  con prompt opportunity-research-v0.2. Tentativo
  1d5c7172-7e26-4958-bde0-b3898cb7a765 del turno
  8991625b-faae-48c2-b5c3-db49046defb1, conversazione
  4a1fc5f6-d551-4849-b206-33fdd6526348.
- **Discovery HTTP 404 in 83 ms**, codice OpenRouter 404, errore applicativo
  unavailable. Causa specifica ancora sconosciuta: motivazione testuale non
  acquisita. Acquisizione fonti, confronto e report non raggiunti. Nessun
  profilo intermedio salvato per riprendere dalla discovery.
- **Residuo 1 POST / 0 ricerche**. Ledger originale con grants +2 e +1 e tutte
  le prenotazioni conservate. Exa è prenotato dal limite locale prima del POST;
  esecuzione e addebito effettivi di Exa non sono provati dal 404 o dall'audit.
  Nessun rimborso o reset. Budget operativo USD 0,10, non tetto garantito da AFOS.

### Versioni e percorsi

- PR di riferimento: [#74 LGianluca/afos](https://github.com/LGianluca/afos/pull/74),
  branch pubblicato `feat/openrouter-provider-v0`.
- Branch locale del checkpoint: `docs/pr74-close-20260907`.
- **Percorso da riaprire per il lavoro**:
  `C:/Users/lammi/Desktop/Projects/YepaResearch/afos-opportunity-research-v0/artifacts/pr74-provider-diagnostics`.
- Worktree dello smoke, preservato in detached HEAD:
  `C:/Users/lammi/Desktop/Projects/YepaResearch/afos-openrouter-provider-v0`.
- Ultima versione runtime, ora arrestata:
  `b19be596056a44f9dc99b762ae485727277c85e4`.
- Commit inclusi nella pubblicazione di chiusura: checkpoint chat ddb7a20,
  diagnostica 6f99186, contratto/fixture 8dd0cdb, grant +1 b19be59,
  diagnosi/regressione 404 **8044a63aea99ffce7602a4178bc1ced2626a4723**.
  Nessun branch o worktree eliminato.

### Servizi e materiale locale conservato

Prima dell'arresto: zero turni PENDING/RUNNING, zero altre transazioni DB
applicative attive. Arrestati solo API e web dedicati; nessun listener sulle
porte 8000/3000. **Inferenza live disabilitata tramite arresto dell'API**:
nessun processo server con capacità provider attivo. Non è stata cancellata
la chiave né modificata la configurazione protetta; nessuna riattivazione
automatica. Il marker iniziale continua a impedire un nuovo avvio live ordinario.

PostgreSQL smoke su 127.0.0.1:55439 conservato e attivo, stesso PID 243176;
database, volumi/directory dati e audit preservati. Configurazione esterna
protetta conservata. Ledger nel worktree smoke:
`artifacts/openrouter-smoke/resume-8e2a970/budget.json`.
Stato di chiusura locale: `artifacts/openrouter-smoke/closed-20260907.json`.
I file processes/runtime descrivono anche i PID storici: non interpretarli
come processi ancora attivi senza verificarne l'identità.

Snapshot e prove operative restano locali in
`C:/Users/lammi/Desktop/Projects/YepaResearch/afos-opportunity-research-v0/artifacts/smoke-resume`;
log e launcher di ripresa rimangono negli artefatti dello smoke. Questi file,
credenziali, configurazioni protette e dati DB **non sono pubblicati**. Le
evidenze necessarie alla decisione e le regressioni sono nei documenti/codice
tracciati. Non esistono modifiche di implementazione da recuperare da log locali.

### CI e primo passo della prossima sessione

Dopo la pubblicazione, controllare **una sola volta** la CI dell'esatto HEAD
della PR. Annotare SHA/run/stato nell'addendum di chiusura della descrizione PR,
senza attendere, fare polling o creare commit solo per rincorrere il run.
Questo checkpoint non certifica una CI ancora non conclusa; addendum e consegna
riportano l'unica osservazione effettuata.

Primo passo: verificare la richiesta discovery e la compatibilità ufficiale
del server tool openrouter:web_search/Exa con endpoint streamlake/fp8 e policy
dell'account. Recuperare, se disponibile, il dettaglio sanitizzato del 404
delle 19:55:32 UTC, inclusi motivazione e request ID. Il successo dell'inferenza
profilo non certifica supporto al server tool. Non cambiare routing/modello o
budget per tentativi. **Nessun nuovo retry prima di chiarire il blocco**;
nessun riavvio live implicito alla riapertura del worktree.

Riferimenti: [diagnosi 404](openrouter-second-research-failure.md),
[contratto profilo](openrouter-profile-contract-review.md),
[preparazione ricerca](openrouter-full-research-smoke.md).
Difetto Markdown letterale già registrato: resta fuori scope.

## Secondo tentativo ricerca — aggiornamento delle 21:55 Europe/Rome

Runtime b19be596, prompt v0.2: il profilo supera schema e provenienza. Discovery
HTTP 404 in 83 ms, codice provider 404; errore finale unavailable. Consumo locale
2 POST e 1 uso Exa prenotato, esecuzione/costo effettivo Exa non dimostrati.
**Residuo attuale 1 POST / 0 Exa**. Nessuna modifica runtime o nuovi invii.
[Diagnosi e informazione mancante prima di ulteriori tentativi](openrouter-second-research-failure.md).

## Primo smoke ricerca fallito — aggiornamento delle 21:34 Europe/Rome

Chat riuscita conservata. Primo Cerca bandi: un solo POST profilo HTTP 200,
schema valido ma provenienza non conforme; FAILED/invalid_output prima di
discovery, nessuna ricerca Exa. **Residuo attuale 2 POST / 1 Exa** dopo il grant
esplicito +2 e il consumo del profilo. Nessun reset o modifica runtime durante
la diagnosi. [Evidenze per fase, correzione diagnostica e recupero](openrouter-first-research-failure.md).
Le proposte di budget precedenti sotto sono storiche, non autorizzazioni nuove.

## Primo smoke chat live riuscito — aggiornamento delle 21:08 Europe/Rome

Questo aggiornamento supera le indicazioni storiche di stato/budget riportate
nelle sezioni successive. Verifica in sola lettura: nessuna inferenza, retry,
ricerca, riavvio o suite eseguita per registrare il checkpoint.

- Versione live `0a5278732c7d84ece308698faf8464c90947c7f3`.
- Conversazione `2f08b627-5647-428f-b7bc-d4d1a2347d8a`.
- Nuovo turno `66e301db-5d39-4822-a498-7aa854205c5e`: SUCCEEDED, un tentativo,
  nessun errore. Tentativo `f8d27d22-df58-4bef-8361-05e6367a4bcc`.
- Claim 2026-09-07 19:08:10.129182 UTC, finalizzazione 19:08:30.182936 UTC;
  durata tentativo 20053 ms, connettore 20037 ms, BFF circa 20,1 s, HTTP 200.
- Risposta assistant `14a5a1a4-ecd5-4d06-8330-743dae4772e2`, sequenza 3,
  collegata allo stesso turno/tentativo, persistita una sola volta (632 caratteri).
  Totale conversazione: 2 messaggi user e 1 assistant. Visibilità UI confermata
  dall'operatore; contenuto non copiato nel checkpoint.
- Audit e log concordano: endpoint richiesto `streamlake/fp8`, upstream
  StreamLake, modello `deepseek/deepseek-v4-flash` 0423, response_complete=true,
  1520 byte risposta; validazione completata prima della persistenza.
- Usage: 215 token input, 180 output, 0 reasoning. Costo registrato
  **USD 0,00005094845**. Request ID `gen-1788808090-zbkmlDwFQyhD2YGCyZKA`.
- Dopo il POST riuscito i log BFF registrano un GET della pagina conversazione
  e un GET dei turni, senza altri POST attempts. Una sola chiamata provider
  nei nuovi log, una sola nuova prenotazione nel ledger: reload senza inferenza
  nell'intervallo osservato. Nessun turno PENDING/RUNNING alla verifica.
- Turno precedente esaurito e tre tentativi falliti conservati. Registro
  originale: 4 POST disponibili alla prima ripresa meno 3 prenotazioni;
  **residuo effettivo 1 POST e 1 ricerca**, nessun reset.

## Prossimo smoke Cerca bandi: preparazione, non autorizzazione all'esecuzione

Il percorso completo nel codice richiede **3 POST OpenRouter e 1 ricerca Exa**:

1. Estrazione profilo: 1 POST, nessuna ricerca.
2. Discovery: 1 POST con il tool Exa, al massimo 1 uso nel profilo smoke.
3. Lettura fino a 3 fonti tramite reader isolato: richieste HTTP alle fonti,
   nessun POST OpenRouter e nessuna ulteriore ricerca Exa.
4. Confronto/report: 1 POST, nessuna ricerca.

Il confronto richiede fonti leggibili. Se mancano territorio, attività o
investimento univoci dichiarati dall'utente, il flusso termina dopo il primo
POST con NEEDS_INFORMATION: non è uno smoke di tutte le fasi. Gli errori
possono interrompere prima; il budget non viene rimborsato e non ci sono retry
automatici. Il tool può effettuare query interne non osservabili: il limite
locale riguarda l'uso Exa dichiarato, non un numero verificato di query interne.

**Budget attuale insufficiente: proposta +2 POST, +0 ricerche**, portando il
residuo da 1/1 a 3/1 per un unico percorso completo senza retry. La concessione
va registrata esplicitamente e il meccanismo locale di ledger va adattato per
conservare le prenotazioni storiche: non cancellare o reinizializzare il file.
Con il solo POST rimasto si consumerebbe il profilo senza poter fare discovery.

Timeout ricerca ancora invariati: connettore 45 s per chiamata, runner 45 s
**totali** per profilo + discovery + letture + confronto, orchestratore 45 s,
deadline 55 s; reader 8 s per fonte in sequenza (massimo 24 s per 3 fonti).
Il ramo discovery/letture/confronto riserva 2 s dal totale per concludere.
BFF/browser attuali 140/150 s non estendono questi limiti backend.
Tre fasi anche soltanto da 20,037 s richiederebbero circa 60,1 s prima delle
letture: è un esempio basato sulla chat osservata, non una previsione dei tempi
di ricerca. Il precedente cancelled a circa 45 s rafforza il rischio; il
profilo ricerca può produrre JSON più lungo (cap pagato 4000 token per fase).

Proposta temporale da approvare prima dello smoke completo, non applicata:
100 s per POST, 330 s runner ricerca (3×100 + 3×8 + 6 di margine), 340 s
orchestratore ricerca, 355 s deadline, BFF 370 s e browser 380 s sul percorso
ricerca. Conservare i tempi chat e il reader a 8 s. Non garantisce completion
entro il cap: i tempi di ricerca non sono misurati e 4000 token potrebbero
richiedere più di 100 s. È un limite operativo proposto, non una stima certa.

Non basta impostare AFOS_RESEARCH_TIMEOUT_SECONDS: ResearchLimits rifiuta valori
oltre 45 e research_config riusa lo stesso valore per client e runner; i limiti
massimi di orchestratore/deadline e BFF sono oggi 110/125/140. Occorre una
modifica mirata che separi i budget ricerca e mantenga invariati quelli chat,
con regressioni offline prima di applicarla. Verificare anche la conservazione
dell'audit attraverso i timeout interni del ResearchRunner, senza ricostruire
audit storici. Nessuna di queste modifiche è stata applicata qui.

## Difetto UI registrato per intervento successivo

Gli asterischi `**` del Markdown assistant sono mostrati letteralmente (segnalato
dall'operatore). `conversationWorkspace.tsx` rende attualmente `<p>{m.content}</p>`
come testo. Da trattare con una correzione circoscritta del rendering Markdown
sicuro/accessibile; nessuna modifica UI, dipendenza o redesign in questo checkpoint.

## Worktree e base (storico)

Worktree `C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0`,
branch `feat/openrouter-provider-v0`, da origin/main aggiornato:
`e3c626051c85250d1c1ad2d16a9c87b0510c6664`, merge #73.
Il worktree opportunity resta conservato sul commit documentale post-merge
`585e8866a548cf040d648bee2133ab43b20664a3`. PR #70 indipendente.

## Consegna

Adapter OpenRouter Chat Completions con chiave dedicata, modello iniziale esclusivo
`deepseek/deepseek-v4-flash:free`, nessun fallback o retry implicito.
Istruzioni di profilo/confronto condivise con OpenAI, strumenti web separati e
disabilitati per default. Discovery Exa server tool solo con opt-in esplicito e
budget finito; annotazioni trasformate in piste, fonti acquisite dal reader AFOS.
Validazione locale JSON/report obbligatoria, controlli deterministici invariati.

Migration `20260907_0011` aggiunge audit privato e limitato al tentativo:
modello richiesto/effettivo, upstream, durata, usage e costo sconosciuto quando assente.
Compatibilità dati legacy e downgrade senza perdita verificati.
Nessuna modifica a contratti pubblici o UI.

- [ADR e fonti ufficiali](../architecture/adr-openrouter-provider-v0.md)
- [Runbook unico Windows/PowerShell](../runbooks/openrouter-development-smoke.md)
- [Configurazione senza segreti](../../infra/config/openrouter.env.example)
- [Fotografia catalogo pubblico](../../evaluation/openrouter/v0/catalog-observation.json)

## Verifica e gate

HTTP simulato e PostgreSQL dedicato verificano chat, chiarimenti, ricerca senza
registry, fonti, report e reload senza nuove richieste; isolamento, revoca/scadenza,
retry, nessuna transazione durante HTTP e audit non esposto nelle API.
I test OpenAI e i controlli esistenti sono conservati.

Domini harness conversations/runtime/boundaries: **601 passati, 7 skip Windows
previsti**. Identity/projects: **440 passati**. Verifica finale HTTP OpenRouter: **37 passati**.
Nove blocchi PowerShell verificati sintatticamente senza eseguirli.
Lint/harness e gate remoti sono registrati nella PR. Nessuna full suite locale duplicata.
La CI completa API/PostgreSQL e web resta obbligatoria sull'esatto HEAD della PR:
SHA candidato, run e risultato finale sono nella descrizione PR e nella consegna,
senza creare un nuovo commit soltanto per annotare la CI del commit precedente.
Questo file, prima della pubblicazione, non certifica un gate remoto non concluso.

## Impedimento live e prossimo passo

Alla rilevazione 2026-09-07T15:32:17.8990436Z il catalogo non elenca il modello
richiesto e la risorsa endpoint esatta restituisce `endpoints: []`.
L'identificativo è riconosciuto nei metadata, ma endpoint gratuiti e capacità
generazione/tools/JSON/limiti effettivi non sono confermati. Nessuna sostituzione.

Primo passo: ricontrollare i soli metadata pubblici e, se il modello è disponibile,
configurare insieme chiave dedicata, ambiente locale e budget discovery.
Proposta smoke con soli dati sintetici: 5 POST provider, fino a 1 ricerca Exa e
3 fonti, zero retry; stima discovery USD 0.007 alla tariffa documentata, non costo
effettivo né limite monetario totale. Il limite totale va concordato prima del live.

Nessuna inferenza, ricerca esterna live o chiamata a pagamento eseguita.
Nessun merge, deploy o intervento VPS autorizzato da questo incarico.
Branch/worktree da conservare dopo la PR.


## Ripresa paid e preparazione locale

Autorizzato dallo stesso utente il passaggio alla variante pagata dello stesso
DeepSeek V4 Flash; nessun merge. Base della ripresa PR #74:
e13d8084b3bc6518b02fb52db3accd6d8f155cfd, CI 34140033434 verde
(3696 passati, 2 skip previsti, web verde), nessuna review remota presente.

Modello verificato deepseek/deepseek-v4-flash, canonical 20260423, endpoint
deepinfra/fp8; prezzi 0.09/0.18 USD/M input/output. Il limite free storico sopra
non blocca più questa variante autorizzata. Compatibilità live ancora da provare.
Codice corretto per accettare il paid id, endpoint fisso, reasoning disabilitato,
output limitato e guard atomico del singolo smoke. OpenAI preservato.

Verifica nuova: conversations/runtime/boundaries 606 passati e 7 skip Windows
previsti, 41 test HTTP inclusi; Ruff e 7 test harness/launcher verdi.
Nessuna full suite locale duplicata. Nuovo HEAD e CI completa finale registrati
nella PR #74 e nella consegna, senza commit ulteriori per rincorrere il run.

Stack locale pronto: PostgreSQL 17 su 55439, migration 0011, utenza sintetica,
API 8000 ready e web 3000. Login ordinario browser verificato senza invii o ricerca.
Config esterno C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/config.json;
chiave assente alla preparazione, password sintetica presente nel file protetto.
Node 22.23.2 locale al worktree. Nessuna configurazione o database VPS.

Il launcher Start esclude la chiave; RestartApi -EnableLive va eseguito SOLO
dopo inserimento personale della chiave e conferma separata del budget.
Proposta 5 POST/1 Exa/3 fonti/zero retry, USD 0.10 come budget da concordare,
stima esemplificativa USD 0.01447; nessun tetto monetario aggregato garantito da AFOS.
Tutti i comandi, login e richiesta sintetica nel runbook unico aggiornato.
Nessuna inferenza, discovery, merge, deploy o azione sulla PR #70 eseguita.

Arresto/ripartenza reali dello stack preparatorio verificati: corretto il confronto
fra separatori Windows nel controllo di ownership del processo web. Il run sul
candidato intermedio 41e9809 è stato annullato perché superato da questa correzione;
la CI finale deve verificare il nuovo HEAD riportato nella PR.
