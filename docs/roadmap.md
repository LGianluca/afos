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
| Leggibilità della chat | In sviluppo sul branch `feat/conversation-readability-v1` | Markdown, tabelle, elenchi e navigazione degli estratti citati |
| Approfondimento del bando selezionato | Proposto, da progettare | Scelta del report/opportunità e priorità alle fonti pertinenti |
| Risposte ancorate alle evidenze | Proposto, da progettare | Requisiti, date e importi strutturati e collegati agli estratti |
| Collegamento al Rule Engine | Successivo | Dati confermati dall'utente e Rule Pack approvati/versionati |
| Dossier dalla conversazione | Successivo | Artefatto collegato a progetto, conversazione e snapshot autoritativo |

Il [checkpoint corrente](agent/checkpoint-conversation-readability-20260927.md)
descrive il perimetro del blocco in sviluppo. La numerazione delle nuove PR sarà
assegnata da GitHub; i blocchi proposti non sono dichiarati implementati.

## Contratti e limiti conservati

La ricerca assistita conserva fonti, estratti, profilo e provenienza; non produce
esiti di ammissibilità. PASS/FAIL/UNKNOWN/NOT_APPLICABLE/CONFLICT restano esiti del
core deterministico. Il dossier esterno richiede revisione e rilascio umano.
La chat usa soltanto l'ultimo report precedente e passaggi entro il limite di
contesto. Il rendering non acquisisce fonti né cambia risposte o report salvati.
I limiti semantici osservati nella prova #74 restano aperti.

Contratti: [ricerca](architecture/adr-opportunity-research-v0.md),
[OpenRouter](architecture/adr-openrouter-provider-v0.md) e snapshot OpenAPI.
La configurazione dei provider e le credenziali restano esterne al repository.

## Flusso di sviluppo

Per indicazione dell'utente, sviluppo a blocchi senza esecuzioni continue delle
suite API/web. Per il blocco di leggibilità: controllo TypeScript e verifica
mirata del renderer; nessuna full suite, build, inferenza o prova live locale.
Aprire la PR quando il diff è consolidato. La CI automatica esistente resta il
gate sul candidato: parte su PR verso main e push a main; nessun rilancio manuale
o duplicazione locale delle suite. Dichiarare le verifiche non eseguite.

PR #70 segue un percorso indipendente. Il branch `feat/opportunity-research-v0`
conserva un commit documentale post-merge, `585e886`, da consultare se si recupera
la prova storica #73; non contiene funzionalità applicative mancanti in main.
Merge, deploy e interventi sul VPS richiedono autorizzazione esplicita.
