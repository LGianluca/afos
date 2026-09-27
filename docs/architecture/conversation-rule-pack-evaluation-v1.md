# Valutazione governata dalla conversazione

Contratto del primo blocco, esteso successivamente dalle
[evidenze documentali v1](conversation-document-evidence-v1.md).

Data: 27 settembre 2026. Candidato `feat/conversation-rule-pack-evaluation-v1`,
basato su `39857043cd4131f44cb04da53d4716aaa0a25ce9` della scheda dati confermati.
Sorgenti e diff rivisti senza eseguire applicazione, generatori o test.

## Flusso e responsabilità

La sezione «Valutazione con Rule Pack» permette di caricare la misura disponibile,
sceglierla esplicitamente, associare revisioni confermate ai fatti richiesti e
rivedere i valori tipizzati prima di valutare. Nessuna associazione deriva
automaticamente dal nome del bando cercato o dal report della conversazione.
Il form mostra fatti non forniti e requisiti che non accettano una dichiarazione.
Non ci sono chiamate LLM, nuove ricerche o caricamenti di documenti in questo flusso.

La policy condivisa `select_governed_pack` conserva il percorso dossier:
registry governato del server, un solo entry ACTIVE, intervallo di attivazione,
assurance almeno HUMAN_CONFIRMED, risoluzione coerente e periodo del pack valido.
Il client non carica pack né sceglie release arbitrarie. Assenza/incoerenza del
registry blocca preparazione e valutazione; il form non è un selettore di tutti
i bandi trovati dalla ricerca. Il percorso dossier conserva i suoi contratti.

Il catalogo deriva dal pack eseguibile: tipi, condizioni dei binding di
applicabilità/requisito e qualifiche di evidenza. Una mappatura usa soltanto una
revisione corrente CONFIRM di un campo nello stato CONFIRMED. Revoche, proposte
non confermate e campi REVIEW non sono utilizzabili. Il valore tipizzato può
differire dal testo originale: è un'interpretazione umana esplicita. Il server
valida tipo e provenienza, non la loro equivalenza semantica. Ogni modifica di
associazione/valore azzera la conferma nel form; l'LLM non partecipa alla mappatura.

Il valore originale non cambia. Sono conservati valore risultante, mappatura,
attore della mappatura e revisione originale completa. Nel FactSet l'evidenza è
HUMAN_DECLARATION/HUMAN_DECLARED dell'utente che rivede la mappatura; il suo ID
include revisione sorgente e fatto destinazione. Origine, autore e timestamp della
conferma precedente restano nello snapshot applicativo. Nessuna promozione a
DOCUMENT/HUMAN_VERIFIED o OFFICIAL_REGISTRY. La dichiarazione è ammessa solo se
tutti i binding accettano quella coppia di provenienza o non impongono una policy.

## Contratti HTTP

Prefisso: `/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}`.

| Metodo e percorso | Risultato |
| --- | --- |
| GET `/evaluation/form` | Pack, catalogo, scheda dati e impronta del contesto |
| POST `/evaluations` | Valutazione interna e snapshot persistito, con idempotenza |
| GET `/evaluations` | Sommari paginati per data/ID decrescenti |
| GET `/evaluations/{evaluation_id}` | Esito salvato, regole e revisioni mappate |

Il comando richiede `idempotency_key`, `pack_sha256`, `context_sha256`,
`human_confirmed: true` e al massimo cento `mappings`. Ogni mappatura contiene
`fact_id`, `field_key`, `revision_id` e `value` stringa. Sono rifiutati fatti
duplicati/estranei al catalogo, valori vuoti, campi extra e sorgenti non correnti.
Il BFF ammette solo questi percorsi/payload e mantiene i controlli esistenti su
sessione, origine, dimensione, JSON e chiavi duplicate.

Il catalogo decide il tipo. Booleani: `true`/`false`; interi canonici entro
±9007199254740991; decimali canonici fino a diciotto cifre intere e dodici
frazionarie; date ISO realmente valide. I decimali usano `Decimal`, mai float
o conversioni numeriche JavaScript. Testo massimo 1600 caratteri/6400 byte,
senza NUL o Unicode non serializzabile. Unità, IVA ed equivalenza semantica devono
essere riviste dall'utente; non vengono dedotte dal testo.

## Consistenza e governo dell'esito

Scope e permessi riusano Project: lettura READ_PROJECT, comando UPDATE_PROJECT e
progetto attivo. Una sola unità di lavoro e lock User → Session → Organization →
Workspace → Project → Conversation; sessione ricontrollata dopo i lock. Il form
blocca Conversation durante la raccolta. La scheda usa lo stesso helper del blocco
precedente senza una seconda transazione annidata.

Il comando rilegge scheda e registry: hash dell'entry e impronta di scheda/giorno
UTC devono coincidere col form. L'impronta copre revisioni, messaggi e proposte
visibili; anche il completamento di un report che modifica la scheda richiede
rilettura. Non è una verifica semantica completa: la finestra resta limitata ai
cinque report più recenti. Le date del core seguono il percorso governato
esistente; la UI mostra Europe/Rome. Le osservazioni dello snapshot hanno
precisione al secondo, coerente con il formato canonico `prepared_at`.

Stessa chiave/payload recupera il risultato salvato prima di risolvere nuovamente
il registry o controllare la freschezza. Scope, permessi e stato attivo restano
obbligatori. Chiave riusata con payload diverso o contesto superato produce 409.
Il client richiede rilettura e revisione; nessun reinvio automatico. Un esito di
rete incerto mantiene payload/chiave per retry manuale identico. Lasciare o
ricaricare la pagina perde le bozze in memoria; lo storico recupera i salvataggi.

Si riusano `prepare_pre_eligibility_case_from_executable_pack` e
`execute_governed_pre_eligibility_workflow`. Regole, qualifiche, hash canonici e
aggregazione restano quelli esistenti. Fatti omessi assenti dal FactSet, mai
sostituiti con false, zero o stringhe vuote. Valutazioni parziali ammesse anche
senza mappature: esiti PASS/FAIL/UNKNOWN/NOT_APPLICABLE/CONFLICT e aggregato del
motore. Il nuovo servizio non traduce automaticamente fatti mancanti in FAIL.

La UI espone esito, codici, regole, fatti non forniti, revisioni e hash snapshot.
Il risultato è storico: cambiare scheda o registry richiede una nuova valutazione.
Nessun rilascio, pubblicazione o creazione automatica di dossier persistente. Gli
artefatti dossier già costruiti dal workflow core sono conservati nell'audit
privato, senza esposizione pubblica dal nuovo percorso.

## Persistenza e limiti

`conversation_evaluations` conserva attore/data, idempotenza, sommario, dettaglio
pubblico e artefatto privato con richiesta, scheda esaminata, snapshot canonico,
entry selezionato e outcome completo. Hash SHA-256 applicativo dell'artefatto,
distinto dal digest canonico dello snapshot. L'ID del record è il case/evaluation
ID; conversazione e progetto sono derivati dal server. L'applicant ID segue la
convenzione esistente dell'organizzazione scoped. Il digest non è una firma o
garanzia contro amministratori DB.

Si aggiungono record senza endpoint update/delete. FK Conversation con cascata,
nessun trigger di immutabilità. Le revisioni originali sono copiate oltre al loro
ID. La lista legge soltanto sommari e usa cursori confinati alla conversazione.
Artefatto completo e metadati interni registry/release esclusi dalle risposte.
Lo storico funziona anche senza registry configurato e non riesegue il motore.

Limiti prima del salvataggio: 120000 byte per sommario, 2 MB per dettaglio, 8 MB
per artefatto JSON canonico. Vincoli DB con margine per la serializzazione JSONB.
Il superamento annulla l'operazione con errore sanitizzato. Migrazione
`20260927_0014` dopo `0013`, preparata e **non applicata**; downgrade rifiutato se
ci sono valutazioni. Aggiornati solo esempi ambiente, nessuna configurazione
operativa o dipendenza cambiata.

## Verifiche e seguito

Per istruzione dell'utente nessun test, lint, typecheck, build, smoke, migrazione,
provider o CI. Snapshot OpenAPI aggiornati editorialmente senza generatore o
confronto con l'applicazione avviata. Candidato da validare prima di merge/deploy.

Casi futuri, non eseguiti: registry assente/incoerente/scaduto, pack variato,
permessi/tenant, revoca concorrente, report completato, cambio giorno, provenienza
non ammessa, tipi invalidi, fatti omessi, esiti core, replay dopo cambio registry,
rollback, limiti JSON, paginazione e recupero UI dopo perdita della risposta.
Segue il collegamento alle evidenze documentali del progetto/dossier, poi
revisione e rilascio umano del dossier.
