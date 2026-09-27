# Evidenze documentali nella valutazione conversazionale

Questo contratto è esteso dal [dossier interno e revisione v1](conversation-internal-dossier-v1.md).

Data: 27 settembre 2026. Candidato `feat/conversation-document-evidence-v1`,
basato su `4b5792d1e13080777f3fc221cc2e7c830c713279`.
Estende il [blocco di valutazione](conversation-rule-pack-evaluation-v1.md).
Sorgenti e diff rivisti; nessuna esecuzione applicativa o test.

## Flusso e significato della verifica

La sezione «Valutazione con Rule Pack» permette di selezionare un dossier attivo
del progetto della conversazione e preparare il catalogo dei suoi PDF disponibili.
Per ciascun fatto l'utente può scegliere una dichiarazione confermata oppure un
PDF, secondo le provenienze ammesse da tutti i binding della regola. L'utente
indica pagina, estratto e valore tipizzato, e dichiara di averli verificati nel PDF.
Ogni modifica dei dati della prova azzera la conferma; resta anche la revisione
finale delle associazioni prima del comando esplicito di valutazione.

Il PDF è apribile tramite il download autorizzato già esistente. La UI confronta
ID, dossier, stato, revisione e hash restituiti dal download con il form prima di
mostrare il link temporaneo. Il link resta in memoria e non entra nel payload,
nel contesto identificato dal digest o negli artefatti di valutazione.

Pagina, estratto e corrispondenza semantica del valore sono attestazioni umane.
Questo blocco non estrae testo, non conta le pagine e non confronta l'estratto con
i byte del PDF. L'hash proviene dalla registrazione del documento, verificata dal
flusso di completamento upload; valutazione e download non riesaminano i byte
dello storage. Nessuna attestazione di correttezza semantica automatica.
Documenti ed estratti restano dati non fidati e non alimentano il contesto LLM.

## Contratto additivo

Prefisso invariato: `/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}`.

| Operazione | Estensione |
| --- | --- |
| GET `/evaluation/form?dossier_id={uuid}` | Dossier opzionale, `document_scope` e `accepts_document` per fatto |
| POST `/evaluations` | `dossier_id` opzionale e `document_mappings`, oltre alle dichiarazioni esistenti |
| GET `/evaluations/{evaluation_id}` | Copia del catalogo esaminato e delle prove documentali usate |
| GET `/evaluations` | Sommari e paginazione invariati |

Ogni mappatura documentale contiene `fact_id`, `document_id`, `page` intero da 1
a 100000, `value`, `quote` e `human_verified: true` esplicito. Testo non vuoto,
massimo 1600 caratteri/6400 byte per valore ed estratto, senza NUL. I tipi e le
unità restano quelli del catalogo governato; denaro tramite `Decimal`.
Massimo cento fatti complessivi tra dichiarazioni e documenti, senza duplicati.
Le due provenienze sono alternative per lo stesso fatto; il dossier è obbligatorio
se sono presenti mappature documentali. Campi extra e query duplicate sono rifiutati.

Il server risolve il dossier nello stesso organization/workspace/project della
conversazione. Sono offerti soltanto documenti `AVAILABLE`, `application/pdf`,
con dimensione positiva e coordinate storage registrate. Upload incompleti,
documenti archiviati/quarantinati/falliti e registrazioni legacy sono esclusi.
Il catalogo è limitato ai primi cento PDF ordinati per UUID; `truncated` segnala
gli ulteriori documenti. La UI offre elenco paginato dei dossier e accesso alla
gestione upload già esistente. Non vengono introdotti endpoint storage.

## Consistenza, provenienza e snapshot

Il comando richiede UPDATE_PROJECT, progetto attivo e sessione valida. La lettura
richiede READ_PROJECT. Per acquisire lo snapshot, l'ordine dei lock del comando è
User → Session → Organization → Workspace → Project → Dossier → Document →
Conversation; il form blocca Project, Dossier, Document e Conversation. Si riusano
le conversioni e gli scope dell'intake. Il comando ricontrolla la sessione dopo
i lock prima di valutare.

L'impronta del contesto include l'intero catalogo visibile: dossier, nome, data,
documenti con ID, hash, revisione, tipo, dimensione e timestamp. Cambiamenti che
alterano questo contesto dopo la preparazione producono 409 e richiedono nuova
lettura e conferma. Non vengono esposti o salvati bucket, chiavi storage o URL
temporanei. Senza dossier resta l'impronta precedente della scheda e del giorno UTC.

Il server ammette `DOCUMENT/HUMAN_VERIFIED` soltanto se ogni binding del fatto
consente esplicitamente quella coppia; non promuove dichiarazioni o prove verso
altre qualifiche. Fatti privi di prova o provenienza acquisibile restano assenti
dal FactSet. Regole, aggregazione ed esiti canonici non cambiano.

Lo snapshot canonico contiene soltanto i documenti effettivamente usati e le
osservazioni con documento, pagina e qualifica. La versione del contenuto è `1`,
come nell'intake corrente: `revision` è il contatore dei metadati della
registrazione, conservato separatamente. Nome completo, hash, revisione,
timestamp originali, estratto, valore interpretato, autore e data della verifica
sono copiati nel dettaglio persistente. Il `source_label` del catalogo core è
limitato a cento caratteri. Ricezione e osservazione del core hanno precisione al
secondo, coerente con `prepared_at`; i timestamp originali restano nell'audit.

## Compatibilità e persistenza

Nessuna nuova tabella o migrazione. Si riusa `conversation_evaluations` del blocco
precedente. L'artefatto privato passa a `afos.conversation-evaluation/v2` e include
anche il contesto documentale; restano i limiti di dimensione e il digest
applicativo. Non esistono endpoint di modifica del risultato storico.

Le letture dei dettagli precedenti valorizzano `document_scope` a null e
`document_mappings` a lista vuota. Il fingerprint omette questi nuovi default
nelle richieste prive di dossier e documenti, preservando il replay delle vecchie
richieste. Un replay identico legge il risultato già salvato prima di risolvere
registry o dossier correnti, mantenendo autorizzazione e progetto attivo.
Lo storico non richiede che il dossier originario sia ancora attivo.

## Verifiche mancanti e seguito

Per istruzione dell'utente: nessun test, lint, typecheck, build, smoke, migrazione,
provider o CI. Snapshot OpenAPI editati come dati, senza generatore o verifica
contro l'applicazione. Il candidato richiede validazione prima di merge/deploy.
Le migrazioni `0012`, `0013` e `0014` della catena restano non applicate.

Casi da verificare quando autorizzato: isolamento tenant/progetto, dossier
archiviato, stati documento, revisione/hash variati, catalogo troncato, cambio
contesto concorrente, pagina/valore/estratto invalidi, provenienza non ammessa,
fatti duplicati, snapshot con prove miste, vecchi dettagli/replay, rollback,
download fallito/scaduto e retry UI con risposta di salvataggio persa.

Il risultato rimane una valutazione interna. Prossimo blocco: dossier consultabile
dalla conversazione con collegamento allo snapshot e revisione umana esplicita.
Il rilascio esterno resta un passaggio distinto e supervisionato.
