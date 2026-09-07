# Primo Cerca bandi: profilo rifiutato dalla validazione di provenienza

Conversazione `4a1fc5f6-d551-4849-b206-33fdd6526348`, turno
`8991625b-faae-48c2-b5c3-db49046defb1`, tentativo numero 1
`216c896b-cfc6-4337-a76e-0f37fb25b004`. Runtime a24edee. Evidenze raccolte con
query PostgreSQL read-only e proiezioni dei log; hash dei record e ledger
preservati prima degli edit. Nessuna inferenza, ricerca, riavvio o reset.

Claim 2026-09-07 19:33:36.642633 UTC; chiamata profilo 19:33:36.655119 UTC;
finalizzazione 19:34:05.904404 UTC. Durata tentativo 29261 ms. Deadline
19:39:31.642633 UTC, non raggiunta. API attempts HTTP 200 e BFF HTTP 200 in
circa 29,3 s: risposta applicativa FAILED/invalid_output consegnata normalmente.

| Fase | Stato | Durata | POST / Exa consumati | Evidenza |
| --- | --- | --- | --- | --- |
| Estrazione profilo | Trasporto e parsing/schema completati | HTTP 29244 ms | 1 / 0 | StreamLake HTTP 200, response_complete=true, structured_mode=json_schema |
| Discovery OpenRouter/Exa | Non raggiunta | — | 0 / 0 | Nessuna prenotazione Exa o chiamata discovery |
| Acquisizione fonti | Non raggiunta | — | 0 / 0 | Reader si trova dopo discovery |
| Confronto/report | Non raggiunta | — | 0 / 0 | Nessun confronto o report generato |
| Validazione/persistenza | Provenienza profilo fallita; errore e audit persistiti | Non misurata separatamente; totale 29261 ms | 0 / 0 | FAILED/invalid_output, un messaggio user, zero assistant |

Endpoint richiesto streamlake/fp8; upstream StreamLake, modello
deepseek/deepseek-v4-flash 0423. 754 input token, 585 output, 0 reasoning;
costo USD 0,000170477944; 2723 byte risposta. Request ID
`gen-1788809616-exnZIUz6AfU2SYbIyhYd`. Audit calls contiene solo il profilo,
con transport_status SUCCEEDED: non equivale alla validazione semantica riuscita.

## Causa dimostrata e limiti della diagnosi

Il metadata structured_mode viene aggiunto dopo la validazione dello schema
Profile; la call viene aggiunta all'audit del runner dopo il ritorno di profile.
Prima di discovery, gli unici rami invalid_output di questo percorso verificano:
quote contenuta nel messaggio user identificato; per USER_DECLARED, value
contenuto letteralmente in quote. Il fallimento è quindi nella provenienza del
profilo, non in JSON malformato, timeout, rifiuto provider, acquisizione o budget.

Non è possibile distinguere retroattivamente ID del messaggio errato, citazione
non letterale o valore normalizzato/non letterale: il profilo non è conservato
e l'audit storico non registra il vincolo fallito. Nessun contenuto è inventato
o ricostruito. Le istruzioni al provider già richiedevano estratti e valori
letterali; non è provato un difetto funzionale del validatore, né va allentato.

Difetto diagnostico preciso: tutte le violazioni vengono appiattite sul solo
invalid_output. Correzione circoscritta aggiunge all'audit esistente stage
profile_provenance, codice fisso unknown_user_message / quote_not_literal /
declared_value_not_literal, field enum e indice 0..11; conserva request ID.
Nessun valore, citazione, prompt o segreto aggiunto. Guard invariati, zero retry.
21 test offline runner passati, comprese tre regressioni dei codici e assenza
di discovery/reader/confronto dopo la violazione; Ruff verde, nessuna full suite.
La correzione resta nel worktree dedicato, non applicata al runtime.

## Stato e recupero

Non esiste una tabella/entity research run separata: l'esecuzione ResearchRunner
è correlata a turno/tentativo, con calls nell'audit. Research_report e
research_audit sul turno sono null; non sono persistiti profilo, fonti o report
intermedi. Restano messaggio, errore e metadata della call. Zero turni
PENDING/RUNNING e zero altre transazioni DB applicative attive alla verifica.
La chiamata locale è terminata; nessuna evidenza di lavoro remoto ancora attivo,
ma il suo stato corrente non viene interrogato.

Consumo del tentativo: 1 POST / 0 Exa. **Residuo effettivo 2 POST / 1 Exa**;
grant +2 storico conservato, nessuna variazione durante la diagnosi.
Il limite del turno è separato: tentativo 1 di massimo 3. Un retry con nuova
chiave sul medesimo turno è supportato finché resta ultimo e autorizzato,
ma ripete profilo -> discovery -> letture -> confronto. Replay della stessa
chiave non esegue una nuova chiamata. Non esiste resume delle fasi.

Un percorso completo con retry richiede altri **3 POST / 1 Exa**, se profilo
valido e fonti leggibili. Se il profilo fallisce consuma solo 1 POST; se mancano
campi restituisce NEEDS_INFORMATION dopo 1 POST. Con soli 2 POST disponibili,
profilo e discovery potrebbero completarsi e le fonti essere lette, ma il
terzo POST sarebbe bloccato dal budget: con fonti leggibili il runner può
restituire PARTIAL, non il confronto completo richiesto.

Percorso minimo proposto: applicare in modo controllato la diagnostica prima
di un tentativo futuro; se il dettaglio OpenRouter rende disponibile l'output
del profilo, confrontarlo in sola lettura con il messaggio usando gli stessi
guard, senza registrare contenuti nei log. La disponibilità del corpo non è
garantita. Un retry completo richiederebbe autorizzazione separata per almeno
**+1 POST / +0 Exa** e un unico retry manuale sul turno esistente. Non è una
garanzia che l'estrazione successiva rispetti i vincoli. Nessun incremento,
cambio modello/routing/timeout o nuovo tentativo eseguito qui; nessun recupero
manuale di record. Budget monetario operativo USD 0,10 invariato, non tetto
garantito da AFOS.
