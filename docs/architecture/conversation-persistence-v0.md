# Conversation Persistence v0

Contratto implementato su richiesta approvata Conversation Persistence v0.
Project resta il contenitore persistente del contesto, dentro Organization e
Workspace. Project 1:N Conversation; Conversation 1:N ConversationMessage.
Nessun dossier viene creato o richiesto. La migration `20260905_0008` aggiunge
solo le due tabelle, senza nuove dipendenze.

## Avvio e ripresa

Prefisso API: `/v1/organizations/{organization_id}/workspaces/{workspace_id}`.
Il BFF espone gli stessi percorsi sotto `/api/afos`, mediante allowlist:

| Metodo | Percorso relativo | Contratto |
| --- | --- | --- |
| POST | `/conversations` | `idempotency_key` UUID obbligatoria; `project_id` UUID opzionale/null |
| GET | `/projects/{project_id}/conversations` | Elenco del progetto, paginato |
| GET | `/conversations/{conversation_id}` | Dettaglio con collegamento al progetto |
| POST | `/conversations/{conversation_id}/messages` | `idempotency_key` UUID e `content`; autore/ruolo non accettati |
| GET | `/conversations/{conversation_id}/messages` | Cronologia persistente, paginata |

Con progetto omesso, il servizio crea un Project con nome normalizzato
`Nuova conversazione <UUID>` e la conversazione in una sola Unit of Work.
Il browser conserva il `project_id` restituito. Organization e Workspace devono
essere gi? disponibili nel contesto autorizzato. Non vengono creati nuovi tenant.
La ripresa usa dettaglio e cronologia dal database, anche dopo riavvio del processo.
POST restituisce 201 sia alla prima scrittura sia al replay, con la stessa risorsa.

## Autorizzazione e dati

Sessione server-side e principal attivo verificati in ogni operazione; gli ID del
client non conferiscono accesso. Riutilizzo delle regole Project: owner/admin e
manager/contributor possono scrivere; viewer pu? leggere; non membri ricevono
404. Tenant/workspace inattivi e nuove scritture su progetto archiviato producono
409. Il replay della creazione restituisce la risorsa gi? creata anche se il
progetto ? stato successivamente archiviato, dopo aver riverificato l'accesso.
La lettura dei progetti archiviati resta disponibile. Errori sanitizzati con
l'envelope Project v1 esistente e autenticazione con envelope Auth v1.

Contenuto UNTRUSTED_DATA: nessuna interpretazione o logging del testo. Solo ruolo
`user`, assegnato dal server e vincolato anche nel database. Limiti: body 1 MiB,
contenuto 1?8000 caratteri e massimo 32000 byte UTF-8; rifiutati testo solo spazi,
NUL e Unicode non valido. Nessun campo extra; pagine 1?100 (default 50), con
`cursor` UUID esclusivo. Header `no-store` e `nosniff`.

## Atomicit?, idempotenza e ordine

Chiave di creazione unica per organization/workspace/utente, indipendente dalla
sessione. Hash SHA-256 del payload semantico versionato (project_id o assenza).
Chiave messaggio unica per conversazione/utente; hash del testo UTF-8 esatto.
Il riuso con payload diverso restituisce 409; chiavi e hash non sono esposti nelle
risposte. Nessuna scadenza delle chiavi in v0. Non cambiare la chiave durante retry.

Le mutazioni riusano l'ordine di lock User -> UserSession -> Organization ->
Workspace -> Project -> Conversation, incluse le membership secondo l'adapter
Project. Le chiavi persistenti e i vincoli UNIQUE restano la protezione database;
i lock serializzano verifica e scrittura anche fra processi o sessioni diverse.
Rollback comprende progetto automatico, conversazione, messaggio e contatore.
Questa granularit? serializza le scritture nel workspace: scelta conservativa v0.

`next_sequence` nella conversazione viene incrementato sotto lock; UNIQUE su
(conversation_id, sequence). L'ordine dei messaggi ? la sequenza, non il timestamp
n? l'UUID. Il cursore messaggio risolve la sequenza solo nella conversazione
richiesta (400 se sconosciuto/estraneo). Elenco conversazioni ordinato per UUID,
come Project; non ? uno snapshot e nuove conversazioni possono richiedere refresh.

FK composita organization/workspace/project impedisce associazioni cross-tenant;
FK messaggio/conversazione mantiene il collegamento al contesto. FK autore,
vincoli su hash, ruolo, lunghezza e sequenza completano l'integrit?. Downgrade
rimuove prima i messaggi, poi le conversazioni; preserva le tabelle precedenti.

## Estensione e capacit? assenti

`ConversationService` e il port `ConversationTransaction` sono il punto di
integrazione futuro. I record immutabili sono restituiti dopo commit/chiusura UoW:
un orchestratore potr? leggere il contesto tramite operazioni autorizzate e
lavorare senza tenere transazioni aperte durante chiamate provider. Per ruoli
assistant/system/tool servir? un contratto server separato e una migration.

Questa PR rende disponibili persistenza, API e BFF. UI conversazionale, risposte
LLM, provider, tool loop, streaming, generazione dossier ed estrazione documentale
restano assenti. Nessuna chat agentica funzionante viene dichiarata.

## Verifica

Dominio harness `conversations`; boundary collegati `projects identity runtime
boundaries`. Test PostgreSQL reali per atomicit?, vincoli, concorrenza e ripresa;
HTTP/BFF per contratto, limiti, ruolo, isolamento e sanitizzazione. CI API include
questi test nella suite completa con PostgreSQL 16; web usa Node 22. Nessuna full
suite locale, chiamata LLM o servizio esterno nei test applicativi.
