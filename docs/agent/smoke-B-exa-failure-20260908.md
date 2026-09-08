# Smoke B Exa diretto: rifiuto locale dopo confronto

Runtime verificato cdd645d61fed444aa3721de0906fef62dc752736. Diagnosi senza
nuove richieste esterne, retry, grant, reset o modifica runtime.

Conversazione 9ede0552-b662-4192-92ba-42c3e5377b77, progetto distinto
86cb3c6e-8d75-4e26-982f-a53f2787a13e. Turno
dbed1035-197a-4032-8c6b-1c6879b7917a, messaggio
f84fcd8f-d5c9-47ef-b42f-9e160567fa33; tentativo 1
ab94aefa-b447-47b1-8984-593cddc0b6a2. Messaggio equivalente alla fixture
sintetica al netto degli spazi bianchi; testo utente non modificato.
08/09/2026 Europe/Rome: avvio 13:37:27.793, finalizzazione 13:38:34.012,
66218 ms, FAILED / invalid_output. Deadline 13:43:22.793 non raggiunta.

| Fase | Evidenza persistita / log | Durata | Consumo B |
|---|---|---:|---|
| Profilo | HTTP 200, stop/native stop, schema e provenienza superati, prompt v0.2 | 10101 ms | 1 OpenRouter |
| Exa | HTTP 200, ricerca attestata, search_requests=1 | 4592 ms | 1 Exa / 1 ricerca |
| Reader | Ciclo terminato prima del confronto, almeno una fonte con passages; dettagli individuali non conservati | non misurata; finestra complessiva circa 1675 ms inclusa orchestrazione | GET non contabilizzati come POST provider |
| Confronto | HTTP 200, stop/native stop, response_complete=true, schema Comparison superato | 49804 ms | 1 OpenRouter |
| Report | Rifiuto locale successivo al confronto, invalid_output; motivo specifico perso | non misurata; circa 19 ms dalla risposta alla finalizzazione, non durata esclusiva validatore | 0 |
| Persistenza | Fallimento e audit salvati, report/research_audit assenti | non separata | 0 |

Il BFF registra un solo POST attempts HTTP 200 in 66 s: successo del trasporto
dell'esito FAILED, non successo del report. API e audit concordano. Non timeout,
non 429/404 Exa, non esaurimento preventivo budget. Nessun turno attivo al controllo.

Profilo: 936 input / 513 output / 0 reasoning, USD 0.000173844972,
request ID gen-1788867447-4n7JdgOLhc3DDjyrQfuC.
Confronto: 8438 input / 2240 output / 0 reasoning, USD 0.001144612308,
request ID gen-1788867463-DZLKTi9DN6bkP1jsGWlW.
Entrambi deepseek/deepseek-v4-flash via streamlake/fp8, provider restituito
StreamLake. Payload confronto effettivo 31036 byte, sotto 100000; risposta
10145 byte. Nessuna evidenza di troncamento o timeout.
Exa request ID 5eeb92cbde49a8af2cdea158af8d6eba, costo effettivo null,
stima restituita USD 0.007; nessun finish_reason o usage token applicabile.
Somma costi OpenRouter USD 0.001318457280; con stima Exa USD 0.008318457280,
non addebito definitivo complessivo e non tetto garantito.

Residuo 0 OpenRouter / 0 Exa / 0 ricerche. Storico A e grant B conservati.
Ledger SHA256 a2125a110be39624676d8b0226d19cc52df9a91139c73d63a4c340dc7500045e.

## Limite della diagnosi e difetto dimostrato

ResearchRunner aggiunge comparison all'audit soltanto dopo il ritorno del
provider e la validazione Comparison. Il ramo finale costruisce ResearchReport;
ValueError/ValidationError viene ridotto a invalid_output senza motivo. Non
sono conservati il draft del confronto, i SearchHit o le Source quando il
report fallisce. Il reader comunica via pipe, disabilita i log del worker e
non conserva cache delle fonti. I log API hanno solo metadati OpenRouter.
Non sono recuperabili da questi artefatti URL, HTTP/esito/caratteri di ogni
singola fonte, né il riferimento respinto. Non riusare gli URL della prova A
come se fossero quelli di B. Fonti di B: numero esatto ignoto, massimo tre,
almeno una leggibile. Nessun output perduto ricostruito come reale.

Un errore di evidenza, stato temporale, dimensione report o testo incompatibile
resta possibile: nessuno specifico vincolo è dimostrato per il live. La
perdita della diagnostica è invece riproducibile con fixture sintetiche.

## Correzione separata, runtime invariato

Branch fix/pr74-report-validation-diagnostics, base cdd645d. Il report conserva
solo codici applicativi allowlisted (evidence_not_literal, unread_source,
unsupported_claim, unverified_temporal_status, conflict_evidence_not_distinct,
duplicate_source, report_size_limit, invalid_research_text; fallback
report_schema_invalid). Nessun input/ctx/loc o messaggio arbitrario Pydantic
serializzato. Validatori invariati. Reader audit aggiunge indice locale,
durata, stato/HTTP e caratteri acquisiti/conservati: niente URL, query o testo.
Questa correzione non recupera il motivo storico e non modifica l'esito del
report respinto. Non promuove un report invalido a parziale.

Verifica: 33 test in test_conversation_research.py, Ruff sui due file modificati
e diff --check passati. Fixture sintetiche, inclusi riferimenti errati e quote
inventate; test della gestione/diagnostica del fallimento, non una correzione
dimostrata della risposta live. Nessuna full suite o CI nuova.

## Prova minima successiva

Per la diagnostica non serve altra chiamata: la regressione offline basta.
Per riprodurre esattamente il rifiuto storico occorrono draft Comparison e
Source/passages dello stesso tentativo; questi non sono negli artefatti locali.
Un eventuale export già esistente può essere validato offline senza provider.
Se non disponibile, una futura prova controllata può isolare compare +
ResearchReport, con profilo e Source sintetici fissi già validati: massimo
1 POST OpenRouter, 0 Exa, 0 acquisizioni live, zero retry. Non è una replica
del vecchio output né smoke end-to-end e richiede autorizzazione/budget separati.
Nessuna ragione per ripetere profilo e discovery per verificare questo boundary.
