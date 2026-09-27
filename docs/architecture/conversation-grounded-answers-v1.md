# Risposte strutturate con riferimenti agli estratti

Data: 27 settembre 2026. Candidato `feat/evidence-grounded-answers-v1`, basato
su `36b693b2eee5ced3699d2d8a90e46a3d7edc64e8` (`feat/research-focus-v1`).
Implementazione richiesta dall'utente; sola revisione statica, nessun test eseguito.

## Comportamento

Le nuove risposte conversazionali che ricevono un report salvato sono redatte in
quattro categorie: requisiti, importi/agevolazione, scadenze/tempi e documenti.
Sono disponibili una categoria aggiuntiva per altri aspetti della domanda e
richieste di chiarimento. Il meccanismo vale per il report scelto esplicitamente
e per l'ultimo report usato in assenza di selezione.

Ogni punto ha una natura esplicita:

| Natura interna | Etichetta mostrata | Condizione strutturale |
| --- | --- | --- |
| `SOURCE_FACT` | Dalla fonte | Almeno una citazione letterale presente nel contesto |
| `INFERENCE` | Interpretazione da verificare | Almeno una citazione letterale presente nel contesto |
| `MISSING` | Non documentato negli estratti disponibili | Nessuna citazione; il testo descrive il dato da chiarire |
| `CONFLICT` | Possibile discordanza tra estratti | Almeno due citazioni distinte per fonte, anchor o testo |

Queste etichette non sono esiti del Rule Engine. La validazione prova la presenza
letterale delle citazioni, non che la sintesi sia implicata da quelle citazioni,
che riguardi la misura corretta o che una discordanza sia reale. Il messaggio
mostra questo limite; il prompt richiede di non confondere bandi o informazioni
utente con fonti documentali. L'assenza di un dato nel contesto non dimostra che
manchi nel bando integrale. Non viene certificata l'ammissibilità.

## Contratto interno e provider

Il contratto Pydantic privato è `afos.grounded-answer/v1`; il prompt passa a
`conversation-v0.4`. Le quattro categorie principali richiedono 1–2 punti,
`other` ne consente 0–2 e `questions` 0–3. I testi hanno massimo 360 caratteri;
ogni punto ha fino a tre riferimenti e ogni citazione 8–280 caratteri.
Sono ammesse al massimo sei citazioni distinte nella risposta complessiva.
Campi extra, chiavi JSON duplicate, valori non JSON, testo nullo o surrogate
non codificabili sono rifiutati. Il JSON grezzo non viene mostrato né salvato
come messaggio assistant.

OpenAI Responses riceve uno schema JSON strict con la stessa modalità già usata
dal provider di ricerca. OpenRouter riceve `json_object` e lo schema nel prompt,
come il percorso strutturato di ricerca esistente. La validazione applicativa è
comune e necessaria per entrambi. Non c'è fallback a risposta libera o correzione
con una seconda chiamata. Una mancata compatibilità del modello viene trattata
come errore del tentativo; non viene cambiato provider o modello automaticamente.

Le conversazioni senza report continuano a usare il testo libero. La generazione
dei report di ricerca usa il proprio contratto preesistente. Nessun cambiamento
ai limiti di token, ai timeout, alle credenziali, ai budget o al numero di retry.
Le istruzioni/schema aggiungono testo al prompt; i limiti del payload provider
restano attivi. L'adeguatezza del budget di output è da verificare in futuro.

## Validazione e salvataggio

La generazione resta esterna alla transazione. Al salvataggio, dopo i controlli
di autorizzazione e del claim attivo, il servizio confronta l'audit del contesto
ricevuto con quello salvato all'avvio del tentativo. Un contesto diverso, assente
o malformato viene rifiutato. Per ogni citazione verifica:

1. La fonte è presente nella proiezione effettivamente inviata al modello.
2. La fonte è `READ` o `PARTIAL` e contiene l'anchor indicata.
3. La citazione non è vuota ed è una sottostringa letterale di quel passaggio.

Non è sufficiente che una fonte o un passaggio esistano nel report completo:
gli elementi omessi dal contesto non sono citabili. Titoli, snippet, profilo e
messaggi assistant precedenti non possono soddisfare il controllo.

Il server produce Markdown con sezioni ed etichette proprie, numeri delle fonti
per ogni punto e un elenco finale degli estratti citati. URL, titolo e data di
acquisizione provengono dalla fonte salvata; il modello non controlla gli URL.
I link attivi sono HTTPS senza credenziali o caratteri di controllo ASCII.
Testi e citazioni sono sottoposti a escape Markdown e il renderer frontend
preesistente conserva HTML inattivo e immagini non caricate.

La risposta formattata deve rientrare negli 8.000 caratteri/32.000 byte del
messaggio esistente. Se non entra, viene rifiutata interamente, senza tagliare
citazioni o pubblicare una risposta parziale. Il messaggio e lo stato riuscito
sono salvati nella transazione autorizzata esistente. Le vecchie risposte non
vengono riscritte e la rilettura non avvia generazioni.

In caso di rifiuto il turno e il tentativo diventano `FAILED/invalid_output`,
senza messaggio assistant. Il messaggio utente rimane salvato e la chat spiega
che formato/riferimenti non hanno superato i controlli. Il retry resta manuale
e soggetto ai limiti esistenti. Modello, request ID, token e metadati di costo
disponibili restano registrati anche se una risposta ricevuta viene rifiutata.

L'audit del tentativo aggiunge `grounded_answer`: versione, stato, hash della
risposta formattata e riferimenti con hash delle citazioni, oppure un codice di
rifiuto scelto dal server. Nessun prompt o JSON grezzo entra nei log. L'audit
`saved_research` preesistente conserva hash e riferimento del report/contesto.

## Persistenza e verifiche differite

Si usano `ConversationMessage.content` e `ConversationTurnAttempt.provider_audit`
esistenti: nessuna nuova entità, colonna, migrazione, dipendenza o API pubblica.
La struttura JSON è un contratto di redazione interno, non un dataset di fatti
autorizzati per il Rule Engine. Il messaggio Markdown rimane l'artefatto persistito.

Il branch include la migrazione `20260927_0012` del blocco precedente, ancora da
applicare in un eventuale deploy autorizzato. Gli snapshot OpenAPI sono quelli
del blocco precedente, non rigenerati né verificati in questa sessione.

Nessun test, lint, typecheck, build, migrazione, chiamata provider o CI è stato
eseguito, su indicazione dell'utente. Restano da verificare quando autorizzato:
formato dei due provider e budget token; JSON invalido/duplicato; quote alterate;
source/anchor assenti; passaggi omessi; distinzioni MISSING/CONFLICT; Markdown
ostile; limiti del rendering; contesto mutato; rifiuto atomico con metadati d'uso;
reload/retry; conversazioni senza report e generazione ricerca preesistente.
