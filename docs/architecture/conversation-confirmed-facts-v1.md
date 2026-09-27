# Scheda dati della conversazione con conferma umana

Questo documento descrive il blocco della scheda. Il successivo
[collegamento governato](conversation-rule-pack-evaluation-v1.md) aggiunge la
mappatura esplicita e la valutazione, mantenendo separate le dichiarazioni originali.

Data: 27 settembre 2026. Candidato `feat/conversation-confirmed-facts-v1`, basato
su `6cf9943b89592dbbcdeab0431ae07bad69e15411` del candidato risposte strutturate.
Sola revisione dei sorgenti e del diff, senza esecuzione dell'applicazione.

## Perimetro e uso

La scheda nella chat raccoglie undici campi: soggetto richiedente, attività,
dimensione, sede legale, sede operativa, sede dell'investimento, territorio da
precisare, investimento, spese/IVA, importo EUR e tempi. Sono dichiarazioni della
singola conversazione, distinte dai fatti governati richiesti dai Rule Pack.
Non viene assegnato alcun esito di ammissibilità. Nessun collegamento automatico
al Rule Engine, nessun inserimento di questi dati nel contesto LLM e nessun
riuso tra conversazioni sono inclusi in questo blocco.

All'apertura, il server propone i dati dei profili dei cinque report di ricerca
riusciti più recenti, ordinati per sequenza del messaggio di input. Mostra fino
a cinque proposte per campo e segnala report/proposte omessi. Ogni proposta
richiede un messaggio utente della stessa conversazione, con sequenza non
successiva all'input del report, autore e citazione letterale non vuota presente
nel messaggio. Riferimenti non verificabili vengono esclusi. Le risposte assistant
non diventano proposte. Non si avviano nuove estrazioni o chiamate a provider.

La presenza della citazione non prova che valore e classificazione siano corretti.
L'interfaccia distingue `USER_DECLARED` da `INFERRED` ed espone valore, citazione,
autore e date. Il generico `territory` del profilo alimenta solo
`territory_context`: non identifica automaticamente una sede. Campi assenti dai
profili possono essere compilati manualmente, anche senza report.

L'utente sceglie una proposta oppure inserisce un valore, lo corregge se necessario
e spunta una conferma esplicita. La revoca rimuove il valore corrente confermato
aggiungendo una revisione; le proposte restano consultabili. Ogni campo conserva
storico paginato, autore e data delle conferme, correzioni e revoche.

## Contratti e persistenza

Prefisso: `/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}`.

| Metodo e percorso | Operazione |
| --- | --- |
| GET `/facts` | Scheda, permesso di modifica, proposte e stato di ogni campo |
| POST `/facts/{field_key}/revisions` | Conferma o revoca con nuova revisione |
| GET `/facts/{field_key}/history` | Revisioni più recenti prima, cursore confinato a conversazione e campo |

La scrittura richiede `idempotency_key`, `expected_revision`,
`expected_message_sequence` e `action` (`CONFIRM` o `REVOKE`). Una conferma
richiede `value`; la provenienza opzionale è identificata dalla coppia
`proposal_report_turn_id`/`proposal_fact_index`. Una revoca non accetta valore
o provenienza e richiede una conferma corrente. Il server rilegge report e
messaggio, verifica campo e indice e ricostruisce tutta la provenienza: il client
non sceglie autore, timestamp, citazione o hash.

`conversation_fact_revisions` conserva valore, revisione, attore, nome al momento
della conferma, data, sequenza esaminata, riferimenti a report/messaggio, proposta
originale, natura, citazione e hash SHA-256 del report serializzato e del messaggio.
Le chiavi esterne composte impongono la stessa conversazione per le fonti.
Chiavi uniche proteggono numero di revisione e idempotenza per conversazione/attore.
L'applicazione aggiunge righe; non esistono endpoint di modifica/cancellazione
dello storico. Questo non è un registro immodificabile da un amministratore DB:
non sono presenti trigger contro UPDATE/DELETE e la cancellazione della
conversazione prevede cascata.

La migrazione `20260927_0013`, successiva alla `0012`, è scritta ma non applicata.
Il downgrade rifiuta di cancellare uno storico non vuoto. I tre file di esempio
ambiente indicano la nuova revisione; nessuna configurazione attiva è stata
modificata. Gli snapshot OpenAPI sono aggiornati editorialmente come dati JSON,
senza avviare generatore, applicazione o suite di contratto.

## Autorizzazione, concorrenza e valori

Le letture richiedono `READ_PROJECT`; le scritture `UPDATE_PROJECT`, sessione
attiva e progetto attivo. Scope organizzazione/workspace/conversazione, errori
sanitizzati e header no-store seguono i confini esistenti. Il BFF ammette solo
i nuovi percorsi/campi dichiarati, riusando controlli di sessione, origine e JSON.
La transazione di scrittura segue i lock esistenti fino a Project e Conversation;
la sessione è ricontrollata dopo l'attesa dei lock. La lettura della scheda blocca
la conversazione durante la raccolta per non mescolare revisioni e messaggi.

Stessa chiave e stesso payload restituiscono la revisione già salvata, prima del
controllo delle versioni; stessa chiave con payload diverso produce conflitto.
Revisione o sequenza dei messaggi superate producono HTTP 409. La UI conserva la
bozza, rilegge la scheda e richiede una nuova revisione umana. Non risottomette
automaticamente. Su errore di rete conserva il payload e la chiave per un retry
manuale identico; un errore della GET successiva non annulla la conferma ricevuta.
Bozza e richiesta pendente sono solo in memoria: chiudere/ricaricare la pagina le
perde; le revisioni già persistite si recuperano dalla scheda e dallo storico.

Valori testuali: massimo 1600 caratteri/6400 byte, niente NUL o Unicode non
serializzabile in PostgreSQL. Gli importi viaggiano come stringhe decimali
non negative, fino a dodici cifre intere e due decimali, normalizzate a due
decimali con `Decimal`. Nessuna conversione tramite float o interpretazione di
testo libero, valuta o trattamento IVA: l'utente precisa questi aspetti.

Gli stati sono `MISSING`, `PROPOSED`, `DIFFERING_PROPOSALS`, `CONFIRMED`, `REVIEW`.
Le differenze confrontano testo ripulito/casefold o importi normalizzati. Un dato
confermato passa a `REVIEW` se una proposta diversa proviene da un messaggio
successivo alla sequenza esaminata o da un report completato dopo la conferma.
Il valore confermato non viene sovrascritto. La finestra limitata ai report e il
confronto testuale non garantiscono la rilevazione di ogni contraddizione; un
report completato durante una modifica può far riapparire `REVIEW` dopo il salvataggio.

## Verifiche ancora da eseguire

Per istruzione dell'utente: nessun test, lint, typecheck, build, smoke,
migrazione, accesso a provider o CI. Il codice non è validato per merge/deploy.
Alla futura riattivazione delle verifiche serviranno prove su permessi e tenant,
replay idempotente, scritture concorrenti, input decimali e Unicode, fonti fuori
scope, paginazione, migrazione, conflitti e recupero UI dopo errori di rete.
Questi sono casi previsti, non risultati di test.

Il blocco successivo deve mappare esplicitamente i dati ai fatti tipizzati di un
Rule Pack approvato/versionato e fissare uno snapshot delle revisioni utilizzate,
con revisione umana dei requisiti mancanti prima della valutazione deterministica.
