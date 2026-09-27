# Dossier interno e revisione dalla conversazione

Questo contratto descrive il blocco di revisione interna. La successiva estensione
[rilascio e copia esportabile](conversation-dossier-release-v1.md) aggiunge
operazioni separate senza cambiare il significato di REVIEWED.

Data: 27 settembre 2026. Candidato `feat/conversation-internal-dossier-v1`, base
`23752a43f4500c6aa73f0a5f4a8333b78ab1e7c9` delle evidenze documentali.
Estende [valutazione](conversation-rule-pack-evaluation-v1.md) ed
[evidenze PDF](conversation-document-evidence-v1.md). Sola revisione sorgenti/diff;
nessuna esecuzione applicativa, test o CI.

## Dossier consultabile

Ogni valutazione completata conserva già nell'artefatto privato un dossier
governato v1, prodotto dal workflow deterministico. Il nuovo percorso ne espone
una proiezione interna con requisiti, classificazioni, riferimenti normativi,
evidenze usate/disponibili, azioni canoniche, fatti mancanti e limiti. La UI è
accessibile dal risultato appena salvato e dai dettagli dello storico valutazioni.

Non si richiama il motore, non si rigenera il dossier e non si consulta il registry
corrente. L'ID del dossier è quello deterministico del core, distinto dall'UUID
del contenitore Dossier dell'intake documentale. Non si crea un secondo contenitore
né si copia automaticamente una valutazione in altre conversazioni.

La proiezione include i valori e le prove conservati nel dettaglio della
valutazione: originali dichiarati, revisioni, autori, PDF, hash, pagina ed estratto.
Ogni requisito collega le evidenze usate al relativo inventario. Le azioni sono
quelle del dossier canonico; non vengono introdotte nuove raccomandazioni LLM.
Riferimenti normativi ed estratti sono testo, senza HTML attivo.

Il PDF è riapribile attraverso il download autorizzato esistente. Prima di
mostrare il link, la UI confronta ID, dossier, stato AVAILABLE, revisione e hash
con la copia storica. Se il documento è cambiato o non disponibile, restano
consultabili i riferimenti conservati, senza sostituzione con un file diverso.
URL temporanei restano in memoria. Questo confronto riguarda i metadati
registrati, non una nuova lettura/hash dei byte; la verifica del testo resta umana.

## Contratti HTTP

Prefisso: `/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/evaluations/{evaluation_id}`.

| Metodo e percorso | Risultato |
| --- | --- |
| GET `/dossier` | Contenuto storico, digest della proiezione, ultima revisione e facoltà di revisione |
| POST `/dossier/reviews` | Nuova revisione umana persistente, con idempotenza |
| GET `/dossier/reviews` | Storico paginato per numero di revisione decrescente |

Il comando richiede `idempotency_key`, `expected_revision`, `content_sha256`,
`decision`, `notes` e `human_confirmed: true` esplicito. Note obbligatorie, non
vuote, massimo 2000 caratteri/8000 byte, senza NUL o Unicode non serializzabile.
`expected_revision` parte da zero ed è limitato a 2147483646. Sono rifiutati campi
extra, query non ammesse, chiavi JSON duplicate e valori non conformi anche nel BFF.
Lista con cursore UUID confinato alla valutazione e limiti della paginazione Project.

| Stato | Significato |
| --- | --- |
| UNREVIEWED | Nessuna revisione applicabile alla proiezione corrente |
| REVIEWED | L'utente ha completato la revisione interna e ne ha registrato le note |
| CHANGES_REQUESTED | L'utente richiede correzioni, descritte nelle note |

La revisione non modifica PASS/FAIL/UNKNOWN/NOT_APPLICABLE/CONFLICT o l'aggregato.
Anche un risultato negativo o non determinabile può essere revisionato: REVIEWED
non significa ELIGIBLE. Nuove note producono una revisione successiva; nessun
update/delete della precedente. Correggere fatti o prove richiede una nuova
valutazione, con un nuovo dossier e un nuovo storico. Le revisioni non si ereditano.

## Integrità e autorizzazione

La lettura rivalida l'hash dell'artefatto applicativo, lo snapshot canonico e il
dossier governato. Confronta dettaglio, sommario, identità di conversazione,
valutazione, organizzazione e progetto, pack, hash snapshot/documenti/fatti,
esito, regole e fatti mancanti. Dati incoerenti producono un errore sanitizzato,
senza pubblicare artefatti parziali. Sono ammessi gli artefatti applicativi v1 e
v2 già prodotti dai blocchi precedenti; i default documentali storici restano validi.

`dossier_sha256` è il digest del core. `content_sha256` identifica invece la
proiezione `afos.conversation-dossier/v1` esaminata dall'utente, comprese prove e
limitazioni. Stato corrente, permessi e revisioni non entrano in questa impronta.
Il contenuto è limitato a 3 MB prima della risposta. Il digest è un controllo di
integrità, non una firma o protezione da un amministratore che riscriva i dati.
L'artefatto integrale, registry/release e coordinate storage rimangono privati.

READ_PROJECT consente dossier e storico; UPDATE_PROJECT con progetto attivo
consente il comando. Autore e data sono derivati dal server. Il servizio riusa
la medesima unità di lavoro Project: User → Session → Organization → Workspace →
Project → Conversation, con sessione ricontrollata dopo i lock. La valutazione
è letta soltanto dentro la conversazione autorizzata, prima di accedere alle
revisioni. Le scritture sono serializzate dal lock del progetto/conversazione.

Non si introduce un ruolo di revisore distinto né obbligo di doppia revisione:
un utente con UPDATE_PROJECT può revisionare anche la propria valutazione.
Questo è un giudizio interno, separato dall'approvazione del Rule Pack e da un
futuro rilascio esterno. Dossier PDF archiviati, nuovi messaggi o cambi del pack
non riscrivono il risultato storico. Un progetto archiviato resta consultabile
ma non consente nuove revisioni o replay di scrittura.

Il comando confronta sia digest sia revisione attesa. Un aggiornamento concorrente
produce 409 e richiede rilettura e nuova conferma. La stessa chiave e lo stesso
payload recuperano la revisione originaria prima del confronto con lo stato
corrente; una chiave riusata diversamente produce 409. Il replay è una ricevuta
storica, non necessariamente l'ultima revisione. Se una futura proiezione cambia
digest, la revisione precedente resta visibile ma lo stato ritorna UNREVIEWED.

La UI non invia comandi automaticamente. Cambiare decisione o note azzera la
conferma. Un errore di rete incerto conserva payload e chiave per il retry manuale;
il contenuto del form resta bloccato. Uscire perde la bozza, ma lo storico permette
di recuperare un salvataggio riuscito. Dopo un salvataggio serve rilettura prima
di una nuova revisione. Nessuna operazione di rilascio, export o invio esterno.

## Persistenza e seguito

Migrazione `20260927_0015` dopo `0014`, preparata e **non applicata**. La tabella
`conversation_dossier_reviews` conserva ID, valutazione, revisione, digest del
contenuto, decisione, note, conferma, autore/nome storico, data, idempotenza e hash
della richiesta. Vincoli unici per revisione della valutazione e per chiave
dell'attore; limiti DB su note, decisione, conferma e hash. FK con cascata dalla
valutazione; append-only applicativo, senza trigger di immutabilità. Downgrade
rifiutato se esistono revisioni. L'artefatto valutato non viene aggiornato.

Le migrazioni precedenti `0012`–`0014` restano non applicate. Nessuna dipendenza
o configurazione operativa aggiunta. Snapshot OpenAPI aggiornati come dati,
senza generatore né verifica contro l'applicazione. Nessun test, lint, typecheck,
build, smoke, migrazione, provider o CI per istruzione dell'utente.

Casi futuri da verificare: permessi e tenant, ID/cursori estranei, progetto
archiviato, artefatto/hash/binding incoerenti, dossier v1/v2, registry assente,
revisioni concorrenti, replay storico, rollback, note invalide, prove miste,
PDF modificato/indisponibile, rete incerta e ripresa dallo storico. Candidato
non validato per merge/deploy.

Prossimo blocco proposto: rilascio umano esplicito e copia esportabile del dossier,
legati alla revisione e allo snapshot, mantenendo distinta la revisione interna
dall'autorizzazione a usare il documento all'esterno.
