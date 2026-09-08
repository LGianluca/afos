# Prossimo smoke completo con cattura sintetica esplicita

Preparazione soltanto: budget 0 OpenRouter / 0 Exa / 0 ricerche, API ferma.
Necessari per un successivo incarico autorizzato: +2 POST OpenRouter, +1 POST
Exa e +1 ricerca, registrati una sola volta senza reset. Budget operativo
USD 0,10 invariato, non tetto garantito da AFOS. Nessuna prova pagata qui.

## Gate e applicazione locale futura

1. Richiedere CI verde sull'esatto HEAD candidato della PR74. Applicare quel
   commit al worktree runtime solo dopo autorizzazione, preservando PostgreSQL,
   dati, audit e ledger. Non reinizializzare nulla e non riaprire vecchi turni.
2. Verificare API ferma, lock libero e assenza di richieste attive. Grant separato
   esplicito per questa prova, nessuna concessione automatica dal launcher.
3. Conservare deepseek/deepseek-v4-flash 0423, solo streamlake/fp8, Exa diretto,
   OpenRouter web search disabled, reasoning disabled, zero fallback/retry,
   massimo tre fonti e limiti token invariati (confronto 4000).
4. Timeout ricerca: connettore 100 s, runner 330 s, orchestratore 340 s,
   tentativo 355 s, BFF 370 s, browser 380 s. Chat invariata.
5. Avviare la sola API smoke con il flag di cattura seguente e il web dalla
   stessa versione tramite scripts/smoke_b_web.py --start-web. Verificare
   health/readiness/sessione e residuo 2/1/1 senza inferenza.

```powershell
# Dalla root del runtime aggiornato, SOLO quando autorizzato:
& .\.venv\Scripts\python.exe scripts/openrouter_local_api.py api `
  --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json' `
  --ledger 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json' `
  --epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0 `
  --enable-live `
  --synthetic-research-capture 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-capture-01'
```

Il flag richiede API locale live, Exa diretto e ledger esistente. Non modifica
la configurazione esterna. La cartella deve essere nuova e fuori da qualsiasi
worktree; viene creata esclusivamente al primo messaggio corrispondente.
Non eliminarla per riprovare. Senza flag non viene installata alcuna cattura.

## Un solo invio UI

Aprire http://localhost:3000, creare una nuova conversazione e selezionare
Cerca bandi e opportunità. Usare il content completo di
evaluation/opportunity-research/v0/synthetic-smoke-profile.json, già riportato
in docs/agent/smoke-B-static-review-09a8a01.md. Un solo invio manuale.
Non usare la conversazione con contesto Yepa né la fixture corta dell'isolata.

La cattura accetta soltanto un contesto con un messaggio user corrispondente
al caso concordato, al netto degli spazi bianchi; conserva il testo effettivo
e il suo message_id. Non cattura messaggi diversi né ulteriori generazioni.
Non altera il normale comportamento di quei messaggi e non concede budget.

## Artefatti e replay

La cattura esplicita vive soltanto nel launcher locale. Conserva fuori Git:

- fixture/manifest/schema e profilo validato (scritto quando il runner ha
  superato la provenienza e sta per invocare discovery);
- SearchHit normalizzati Exa con audit, distinti da evidenze acquisite;
- ogni Source restituita dal reader e, separatamente, l'elenco Source/passages
  effettivamente passato al confronto dopo i limiti complessivi di testo;
- richiesta serializzata e risposta limitata del confronto, HTTP e integrità
  stream; mai header di autenticazione. Segreti noti rimossi dalle catture;
- input di assemblaggio e diagnostica completa del validatore per questo solo
  caso sintetico, outcome del runner e dei controlli finali;
- report.json soltanto dopo validazione finale riuscita. Non significa ancora
  che il commit DB sia riuscito: persistenza/reload vanno verificati a parte.

Se una fase fallisce prima del confronto, la cattura contiene quanto già
acquisito e l'audit, non una risposta inventata. Un rifiuto report conserva
gli input e i motivi senza salvare un report invalido come valido.

Il replay dell'isolata è riutilizzato con profilo, hit e Source catturati.
Non richiama profilo, Exa o reader: alimenta le fasi precedenti con gli oggetti
salvati e la risposta già ricevuta a un MockTransport. Ricostruisce la
richiesta esatta (inclusa as_of) e verifica uguaglianza byte per byte prima
della trasformazione/validazione. Richiede lo stesso SHA del capture.

```powershell
& .\.venv\Scripts\python.exe scripts/comparison_report_probe.py `
  --expected-head HEAD_DEL_CAPTURE `
  --replay 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-capture-01' `
  --output 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-replay-01'
```

Il replay non prova acquisizione/persistenza live e non annulla un errore di
trasporto. Non dispone di output se il modello non l'ha restituito.

## Valutazione successiva allo smoke

Verificare audit per fase, 2 POST modello +1 Exa/ricerca al massimo, report
valido completo/parziale oppure motivazione del rifiuto. Distinguere successo
tecnico da pertinenza e correttezza semantica; controllare date/condizioni e
citazioni sulle fonti lette. Un PARTIAL dichiarato può essere tecnicamente
valido. Verificare un solo messaggio assistant persistito e reload mediante
GET senza nuove prenotazioni o richieste provider. Non ritentare in caso di
errore: analizzare capture e replay prima di qualsiasi altra inferenza.

## Verifiche di questa modifica

3 test dedicati cattura completa (adapter OpenRouter/Exa reali con HTTP e reader
simulati), replay del successo e del rifiuto, esclusione utenti non sintetici;
9 regressioni probe/replay; 4 launcher. Ruff e diff --check. Nessuna full suite
locale duplicata; CI completa sull'HEAD pubblicato come gate applicativo.
