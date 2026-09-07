# Checkpoint aggiornato — revisione e integrazione #73, 2026-09-07

Rilevazione post-merge: 2026-09-07T11:33:03Z (Europe/Rome: 13:33:03).
Questo aggiornamento supera lo stato operativo della fotografia storica sottostante.
Opportunity Research v0 è implementata, revisionata e integrata; smoke live pendente.

## Ripresa effettiva

- Worktree conservato: `C:\Users\lammi\Desktop\Projects\YepaResearch\afos-opportunity-research-v0`.
- Branch conservato: `feat/opportunity-research-v0`, upstream omonimo su origin.
- [PR #73](https://github.com/LGianluca/afos/pull/73): MERGED con merge commit,
  il 2026-09-07T11:32:34Z, senza bypass o cancellazione branch.
- HEAD applicativo verificato: `724b67c71c94d64d3e49cb874deedeb24bc3e5a1`.
- Merge/main remoto: `e3c626051c85250d1c1ad2d16a9c87b0510c6664`.
- Primo parent: `269329233f26a60c714e1d1b46acb55f4703e842`; secondo parent:
  esattamente l'HEAD verificato sopra.
- Tree approvato e tree integrato identici:
  `dd779b8b069eb36457885a08c75ec6b349940c62`; confronto Git senza differenze.

Il commit di questo aggiornamento è esclusivamente documentale, successivo al merge,
sul branch conservato: checkpoint e correzione email dell'esempio smoke. Non cambia
il codice integrato né fa parte del tree approvato della #73. Recuperarne lo SHA con
`git log -1 --format=%H -- docs/agent/checkpoint-20260905.md`.
Pubblicazione sullo stesso upstream, senza nuova PR o ulteriore merge su main.
Il riferimento locale `main` resta arretrato: non è stato spostato né usato come checkout.
Gli altri sette worktree restano sui riferimenti della fotografia storica.
PR #70 non integrata né modificata in questa attività.

## Revisione, correzione e gate

Revisione sostanziale di isolamento e autorizzazione tenant/progetto/conversazione,
report/fonti, vincoli/migration, DNS/IP fissato/TLS/redirect/limiti HTML-PDF,
separazione dati esterni e tool, provenienza citazioni, fatti/inferenze/stati temporali,
profilo senza registry con gate deterministici chiusi, claim/idempotenza/concorrenza,
timeout/risultati tardivi/retry, UoW separate dalle chiamate esterne, riapertura GET,
conservazione/cascade e verifiche esistenti. Nessuna assertion indebolita.

Blocco corretto rispetto a `59f3a00`: testo esterno NUL accettato dal report ma
rifiutato da JSONB al salvataggio poteva lasciare il turno RUNNING. Validazione
ricorsiva di testo e chiavi report/audit prima della finalizzazione, compreso UTF-8
non valido. Regresso coperto con PostgreSQL: FAILED senza artefatti e retry esplicito.
Aggiunta anche verifica upgrade con turno legacy, vincolo report e downgrade non
distruttivo. 41 test mirati ricerca/generazione e 10 di contratto/HTTP passati;
Ruff e diff verdi. Database sintetico locale arrestato; nessuna full suite duplicata.

[CI candidata 34114348273](https://github.com/LGianluca/afos/actions/runs/34114348273):
SUCCESS sull'esatto HEAD `724b67c71c94d64d3e49cb874deedeb24bc3e5a1`.
API: 3654 passati, 2 skip, zero errori/fallimenti (JUnit 3656 casi), 28m29s.
Skip: registry autorevole esterno non configurato e ramo senza primitive dir-fd
non applicabile al runner Linux. Ruff/harness verdi. Web: typecheck, build, BFF,
mutations e Playwright verdi, 2m00s. Nessuna review bloccante al controllo pre-merge.
Main risultava non protetta nella Branch API; endpoint rules non disponibile per
il piano GitHub (403). Merge ordinario con `--match-head-commit`, nessun `--admin`.

[CI automatica push su main 34117155466](https://github.com/LGianluca/afos/actions/runs/34117155466):
**IN_PROGRESS**, sul merge `e3c626051c85250d1c1ad2d16a9c87b0510c6664`, alla rilevazione
indicata. È uno stato osservato, non un esito verde. Non rilanciata né attesa con
polling continuo. Il gate pre-merge verde è quello distinto del candidato sopra.

## Prossimo passo e impedimenti

Seguire il [runbook ricerca aggiornato](../runbooks/opportunity-research-development-smoke.md),
sezione «Prossimo smoke dopo la revisione #73»: variabili effettive, file esterni,
bootstrap sintetico, comandi API/web e percorso manuale chat → ricerca → fonti →
report → reload senza rigenerazione. L'esempio bootstrap usa `afos-smoke@example.com`:
verificato offline; `.test` è rifiutato dalla policy email.

Budget proposto, ancora da concordare: 5 richieste Responses, 1 web_search,
3 fonti, zero retry; fino a 12 GET con redirect e 15 MB. Non è un budget monetario
automaticamente imposto da AFOS. Provider/modelli, accesso account, configurazione
esterna e tetto monetario saranno definiti nel prossimo passaggio, senza mostrare
segreti. Nessuna credenziale è stata richiesta, letta o configurata per lo smoke.

Nessun blocco applicativo residuo individuato. Lo smoke live resta da autorizzare
nei costi ed eseguire: i test offline non provano qualità semantica, accesso live o
latenza entro 45 s. Citazioni letterali non certificano interpretazione normativa;
no OCR/JS; archiviazione conserva i dati, nessun TTL o eliminazione backup implementati.
**Zero chiamate a pagamento, nessun deploy, intervento VPS o nuova funzionalità.**

---

# Fotografia storica — 2026-09-05 (superata dall'aggiornamento sopra)

Rilevazione: 2026-09-05T19:19:31Z (Europe/Rome: 21:19:31).
Sviluppo fermato per oggi. Opportunity Research non implementata.
Questo checkpoint è scritto esclusivamente nel worktree indicato sotto.

## Ripresa e riferimenti Git

Percorso esatto da riaprire:
`C:\Users\lammi\Desktop\Projects\YepaResearch\afos-opportunity-research-v0`

Branch verificato: `feat/opportunity-research-v0`.
Commit documentale già presente: `442dd756e3f82821bf948476b9926152e60ead12`
(contratto ricerca, roadmap e procedura smoke). È figlio diretto del merge #72.
Il commit di questo checkpoint aggiunge esclusivamente questo file; il suo SHA
si recupera con `git log -1 --format=%H -- docs/agent/checkpoint-20260905.md`.

Main su GitHub e origin/main locale:
`269329233f26a60c714e1d1b46acb55f4703e842`.
PR integrate più recenti nella first-parent history:

| PR | Merge | Contenuto |
| --- | --- | --- |
| #72 | 269329233f26a60c714e1d1b46acb55f4703e842 | Conversation LLM Slice v0 |
| #71 | 17ae728674d70fbce66b184e5da60e9f15ab83d8 | Conversazioni persistenti |
| #69 | d5e7b36 | Development harness |
| #68 | eae49c9 | Baseline alpha |

Il riferimento locale `main` è ancora
`2d41b92b3b53052891447b6b434222990ba4f0d8`: non è stato riallineato.
Per riprendere usare il worktree/branch sopra, non il riferimento locale arretrato.
Il worktree della sessione resta su `feat/conversation-llm-slice-v0` a
`5d980ca716b43caaf8c7bad36f3cb69bdd6b1ea2`; nessun cambio branch.

## Inventario worktree

Tutti sotto `C:\Users\lammi\Desktop\Projects\YepaResearch`.
Al controllo iniziale tutti risultano puliti per file tracciati e non tracciati
mostrati da Git; nessun file, inclusi quelli ignorati, è stato rimosso o spostato.

| Directory | Branch | HEAD prima del checkpoint |
| --- | --- | --- |
| afos | max | 2d41b92 |
| afos-baseline | chore/alpha-baseline-20260905 | 5d4b0c5 |
| afos-conversation-llm-slice-v0 | feat/conversation-llm-slice-v0 | 5d980ca |
| afos-conversation-persistence-v0 | feat/conversation-persistence-v0 | 60becef |
| afos-development-harness-v0 | feat/development-harness-v0 | 12e8cf3 |
| afos-history-cleanup | chore/alpha-history-cleanup-20260905 | 72e9a00 |
| afos-opportunity-research-v0 | feat/opportunity-research-v0 | 442dd75 |
| afos-piemonte-test-fixtures-v0 | perf/piemonte-test-fixtures-v0 | d3b9cba |

Nessun reset, stash, pulizia, rebase o allineamento degli altri worktree.
Pubblicazione richiesta: push normale con upstream di
`feat/opportunity-research-v0`, comprendente 442dd75 e questo checkpoint.
Nessun force push e nessuna nuova PR. In caso di errore conservare il commit locale
e riportare il motivo; verificare lo SHA remoto dopo un push riuscito.

## PR e CI: controllo unico, senza polling

- [PR #72](https://github.com/LGianluca/afos/pull/72): MERGED il
  2026-09-05T19:09:13Z, merge 269329233f26a60c714e1d1b46acb55f4703e842.
- [CI push del merge #72](https://github.com/LGianluca/afos/actions/runs/33986241725):
  IN_PROGRESS, nessuna conclusione ancora disponibile al controllo, sullo stesso
  SHA di main. Non attesa, rilanciata o interrogata nuovamente per il checkpoint.
- [PR #70](https://github.com/LGianluca/afos/pull/70): OPEN, non integrata,
  HEAD `d3b9cbac4bb031d6f232783dd0a36a8ba53e6572`.
  [CI #70](https://github.com/LGianluca/afos/actions/runs/33975918789):
  API e web SUCCESS. La PR rimane indipendente anche se la CI è verde.
- Evidenza precedente, distinta dalla CI push ancora in corso:
  [CI finale della PR #72](https://github.com/LGianluca/afos/actions/runs/33985064368)
  SUCCESS API/web su `5d980ca716b43caaf8c7bad36f3cb69bdd6b1ea2`.
  La precedente revisione non rilevava review bloccanti.

Gli stati sono una fotografia al momento del controllo, non una previsione
dell'esito dei run ancora attivi. Nessun test o merge eseguito per questo checkpoint.

## Implementato e verificato prima del checkpoint

Conversazioni persistenti legate al progetto, creazione e riapertura dalla UI,
messaggi user e risposta assistant salvati. Turni/tentativi con idempotenza,
claim e scadenze, retry esplicito, unicità della risposta, contesto limitato,
ruoli server-side e autorizzazione tenant alla finalizzazione.
Adapter OpenAI Responses opzionale: modello/chiave esterni, provider fuori dalle
transazioni, errori sanitizzati e log privi di prompt/contenuti/credenziali.

La revisione #72 ha corretto il CHECK della migration 0009 contro producer NULL
e la rivalidazione della sessione dopo l'attesa dei lock. I test dell'adapter
attraversano anche il vero SDK con trasporto HTTP simulato: non sono integrazione live.

Verifiche già effettuate, non ripetute oggi per il checkpoint:

- CI finale PR #72: 3590 test API passati, 2 skip, zero errori/fallimenti;
  tutti gli 80 test conversazionali passati senza skip.
- Skip: registry autoritativo opzionale non configurato e ramo di errore dir-fd
  non applicabile sul runtime Linux che dispone delle primitive richieste.
- Web: typecheck, build, BFF, mutations e Playwright con backend sintetico passati.
- Revisione locale: 15 test PostgreSQL di generazione, 17 test provider offline,
  Ruff e controllo diff passati. Nessuna full suite manuale duplicata.
- Commit documentale 442dd75: controlli documentali, collegamenti locali e UTF-8.

**implementazione e test offline completati; smoke live pendente**.

Lo smoke LLM reale non è stato eseguito. Non è dichiarata una alpha LLM validata
sul VPS. Modello e chiave restano configurazione esterna; la scelta del modello
è ancora rimandata. Il normale login UI gestisce la sessione senza estrazione
o copia di token in chat. Nessun segreto o dato cliente è incluso nel checkpoint.

## Ricerca opportunità: soltanto pianificata

La prossima attività è implementare ricerca con fonti e report persistito nella
conversazione, utilizzabile anche senza Rule Pack, secondo il contratto proposto.
Nessun connettore, parser o nuovo flusso di ricerca è stato implementato.

Percorso proposto: discovery con Responses, recupero server esplicito di pagine/PDF,
confronto motivato sulle evidenze e report versionato salvato atomicamente con
la risposta. Distinguere risultati del motore, fonti effettivamente lette e
conclusioni LLM; preferire fonti ufficiali e conservare URL/titoli/date/ancoraggi.
Distinguere aperto, chiuso, annuncio ufficiale, ipotesi e incertezze.
Una ricerca senza risultati non dimostra assenza assoluta di opportunità.
Fonti recuperate sempre UNTRUSTED_DATA; nessuna attestazione deterministica LLM.

Dipendenza reale da affrontare: create_configured_app e Compose richiedono oggi
il registry. La factory base può comporre i servizi senza registry; definire il
profilo ricerca senza allentare il fail-closed della valutazione governata.
Confermare contratto report/API, provider discovery, parser/versioni con ADR,
budget e retention. Prevedere fixture offline versionate e collaudo live separato.
Rule Engine e dossier governato restano sviluppi successivi del percorso;
nessun catalogo universale, vector database o moltiplicazione di agenti.

## Documenti da leggere alla ripresa

- [Roadmap operativa](../roadmap.md).
- [Report unico: revisione, contratto ricerca, soluzione e decisioni](opportunity-research-v0-report.md).
- [Procedura smoke LLM in sviluppo isolato](../runbooks/conversation-llm-development-smoke.md).
- [Architettura Conversation LLM Slice v0](../architecture/conversation-llm-slice-v0.md).

Nessun nuovo deploy, riallineamento o intervento VPS è stato effettuato.
La ripresa avviene nel worktree Opportunity Research; questo checkpoint non
autorizza merge, deploy, interventi VPS o esecuzione live automatica.
