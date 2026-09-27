# Roadmap operativa AFOS

Aggiornata il 2026-09-27 dopo lettura del repository remoto. Baseline `main`
`f827cfcd5272411c46ccf0c5957de719531740b0`: PR #74 integrata il 9 settembre,
[CI della baseline riuscita](https://github.com/LGianluca/afos/actions/runs/34343787262).
La versione in esecuzione su PC/VPS e le modifiche locali non pubblicate non sono
state verificate. Le note operative precedenti restano evidenze storiche.

| Blocco | Stato | Risultato |
| --- | --- | --- |
| Conversazione persistente | Integrata, #71 | Progetto come contesto, messaggi recuperabili |
| Conversation LLM Slice v0 | Integrata, #72 | Turni, tentativi e risposte persistenti |
| Ricerca documentata opportunità v0 | Integrata, #73 | Profilo, discovery, acquisizione HTML/PDF e report riapribile |
| OpenRouter e approfondimento delle fonti | Integrato, #74 | Discovery Exa diretta, riuso dell'ultimo report, audit e blocco budget |
| Leggibilità della chat | PR #75 aperta, CI fallita prima degli step | Markdown, tabelle, elenchi e navigazione degli estratti citati |
| Approfondimento del bando selezionato | Implementato su `feat/research-focus-v1`, senza test/CI né PR | Scelta persistita del report/opportunità e priorità alle evidenze collegate |
| Risposte ancorate alle evidenze | Implementato su `feat/evidence-grounded-answers-v1`, senza test/CI né PR | Requisiti, importi, date e documenti con citazioni letterali controllate prima del salvataggio |
| Scheda dati confermati | Implementata su `feat/conversation-confirmed-facts-v1`, senza test/CI né PR | Proposte dai messaggi, conferma/correzione/revoca umana, provenienza e storico per campo |
| Collegamento al Rule Engine | Implementato su `feat/conversation-rule-pack-evaluation-v1`, senza test/CI né PR | Scelta del pack governato attivo, mappatura umana tipizzata, valutazione e snapshot persistente delle revisioni |
| Evidenze documentali dalla conversazione | Implementato su `feat/conversation-document-evidence-v1`, senza test/CI né PR | PDF del dossier del progetto, pagina/estratto/valore verificati dall'utente e snapshot della provenienza |
| Dossier interno dalla conversazione | Implementato su `feat/conversation-internal-dossier-v1`, senza test/CI né PR | Dossier storico, requisiti e prove collegati, revisioni umane con note e storico |
| Rilascio ed esportazione del dossier | Implementato su `feat/conversation-dossier-release-v1`, senza test/CI né PR | Rilascio umano distinto dalla revisione, HTML persistito e download autorizzato |
| Consolidamento del percorso completo | Implementato su `fix/conversation-flow-consolidation-v1`, senza test/CI né PR | Preparazioni UI da rinnovare dopo modifiche note, controllo condiviso degli artefatti e letture consistenti; integrazione documentata |

Il [checkpoint corrente](agent/checkpoint-conversation-flow-consolidation-20260927.md)
descrive il perimetro del blocco in sviluppo. La numerazione delle nuove PR sarà
assegnata da GitHub; i blocchi proposti non sono dichiarati implementati.

## Contratti e limiti conservati

La ricerca assistita conserva fonti, estratti, profilo e provenienza; non produce
esiti di ammissibilità. PASS/FAIL/UNKNOWN/NOT_APPLICABLE/CONFLICT restano esiti del
core deterministico. Il dossier esterno richiede revisione e rilascio umano.
La chat in main usa l'ultimo report precedente. Il candidato consente anche la
scelta esplicita di un report/bando della stessa conversazione, entro i limiti di
contesto. Il rendering non acquisisce fonti né cambia risposte o report salvati.
Il nuovo candidato struttura le risposte e controlla i riferimenti letterali;
questa validazione non dimostra la correttezza semantica della sintesi.
I limiti semantici osservati nella prova #74 restano aperti.
La scheda conserva dichiarazioni umane relative alla singola conversazione;
non costituisce verifica documentale e non alimenta il contesto LLM. Il candidato
di valutazione permette una mappatura umana esplicita verso il catalogo governato,
senza riuso automatico tra conversazioni. Le proposte coprono solo i
profili dei cinque report più recenti; le differenze segnalate sono confronti
testuali, non una rilevazione completa delle contraddizioni.
La selezione riusa la policy esistente: un solo pack attivo, approvato e risolvibile.
Il bando discusso in chat non determina automaticamente il pack. Requisiti che
non ammettono le provenienze acquisibili restano non forniti; il motore mantiene
i suoi esiti canonici. Le prove PDF richiedono verifica umana di pagina, estratto
e valore: non vengono estratte o confrontate automaticamente col documento.
Il catalogo è confinato al dossier selezionato nel progetto della conversazione.
Il dossier conserva il risultato storico e permette revisioni interne esplicite:
REVIEWED non implica ammissibilità né rilascio esterno. Una nuova valutazione
ha un proprio dossier e non eredita la revisione precedente. La migrazione
`0015` aggiunge lo storico delle revisioni; come `0012`–`0014`, è solo preparata.
Il rilascio è un comando separato con conferma umana, note e copia HTML esatta;
una nuova revisione blocca nuovi download delle copie precedenti, senza poter
ritirare file già scaricati. Nessuna generazione PDF lato server o trasmissione
esterna. Anche la migrazione `0016` è preparata e non applicata.
Il consolidamento richiede la rilettura della preparazione dopo variazioni note
a scheda/conversazione e conserva il retry originale in caso di rete incerta.
La [sequenza di integrazione](runbooks/conversation-flow-integration.md) elenca
la catena cumulativa e le verifiche sospese. Non sono state aggiunte migrazioni.

Contratti: [ricerca](architecture/adr-opportunity-research-v0.md),
[OpenRouter](architecture/adr-openrouter-provider-v0.md) e snapshot OpenAPI.
La configurazione dei provider e le credenziali restano esterne al repository.

## Flusso di sviluppo

Indicazione corrente dell'utente: proseguire senza avviare test locali, lint,
typecheck, build o CI. I controlli già eseguiti sul blocco di leggibilità sono
storici e non si estendono ai nuovi candidati. Conservare i blocchi successivi
su branch senza PR aperte: il workflow parte su PR verso main e push a main.
Non aprire PR né aggiornare la #75 per evitare nuove esecuzioni; nessun rilancio
manuale. La causa ipotizzata per il fallimento della CI #75 è la quota esaurita,
non confermata. Dichiarare verifiche mancanti e migrazioni non applicate.

PR #70 segue un percorso indipendente. Il branch `feat/opportunity-research-v0`
conserva un commit documentale post-merge, `585e886`, da consultare se si recupera
la prova storica #73; non contiene funzionalità applicative mancanti in main.
Merge, deploy e interventi sul VPS richiedono autorizzazione esplicita.
