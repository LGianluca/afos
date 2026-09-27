# Rilascio umano e copia esportabile del dossier

Data: 27 settembre 2026. Candidato `feat/conversation-dossier-release-v1`, base
`e674ac9e04ad9fa75590af1f372ddeb9e4e392c2`. Estende il
[dossier interno](conversation-internal-dossier-v1.md). Sola revisione dei
sorgenti e del diff: nessuna esecuzione applicativa, test, preview o CI.

## Flusso umano

Il dossier salvato deve avere come ultima revisione REVIEWED e il digest del
contenuto corrente. Un utente con UPDATE_PROJECT, in un progetto attivo, può
registrare un rilascio con note obbligatorie e una conferma distinta da quella
di revisione. Una revisione consente una sola copia rilasciata. Autore, nome
storico e data vengono dal server; nessuna operazione automatica alla lettura.

Anche NOT_ELIGIBLE o NOT_DETERMINABLE possono essere revisionati e rilasciati:
la copia riporta l'esito originale e i limiti, senza trasformarlo in ammissibilità.
Non si attesta una qualifica professionale, una doppia revisione o la separazione
fra autore, revisore e responsabile del rilascio. La stessa persona autorizzata
può svolgere questi passaggi. Il rilascio non è una decisione amministrativa.

La copia HTML è autonoma e stampabile dal browser, anche tramite Salva come PDF.
AFOS non genera un PDF in questa versione. Il file comprende requisiti, fonti
normative, prove e provenienza, azioni, fatti mancanti, limiti, autori e hash.
Le limitazioni che descrivevano la fase interna sono conservate in una sezione
esplicitamente riferita alla revisione precedente al rilascio.

Tutti i valori variabili sono sottoposti a escaping. Nessuno script, font,
asset remoto, link a storage o contenuto HTML delle fonti è inserito nella copia;
il CSS è locale e una meta CSP limita le risorse caricabili. Non si allegano i
PDF originali e non si invia nulla a destinatari esterni. Il browser avvia il
download solo su richiesta e verifica SHA-256, nome e tipo della copia ricevuta.

## Contratti HTTP

Prefisso: `/v1/organizations/{organization_id}/workspaces/{workspace_id}/conversations/{conversation_id}/evaluations/{evaluation_id}/dossier`.

| Metodo e percorso | Risultato |
| --- | --- |
| POST `/releases` | Rilascio umano e copia esatta persistiti nella stessa transazione, 201 |
| GET `/releases` | Storico paginato, revisione corrente, digest e disponibilità di rilascio/download |
| GET `/releases/{release_id}/file` | Copia autorizzata: JSON con filename, media_type, content e export_sha256 |

Il comando richiede `idempotency_key`, `review_id`, `content_sha256`, `notes`
e `human_confirmed: true`. Note non vuote, massimo 2000 caratteri/8000 byte;
sono rifiutati NUL, Unicode non serializzabile, campi extra, JSON con chiavi
duplicate, query non ammesse e tipi non conformi. BFF con percorsi UUID espliciti
e validazione corrispondente. Nessun URL pubblico o signed URL per la copia.
Il contenuto HTML è restituito come stringa JSON, non reso sotto l'origine AFOS.

Lo storico restituisce soltanto i sommari e usa cursori UUID confinati alla
valutazione, ordinati per data e ID decrescenti. `review_id` può essere nullo;
`can_release` considera permessi, progetto, revisione, digest e copie già create.
`download_available` è informativo: ogni richiesta del file ripete i controlli.

## Consistenza e autorizzazione

La scrittura riusa la UoW e i lock User → Session → Organization → Workspace →
Project → Conversation; ricontrolla la sessione dopo i lock. Valutazione e
rilascio sono letti soltanto dentro la conversazione autorizzata. Il download
usa lo stesso ordine di lock mantenendo READ_PROJECT, quindi è disponibile
anche a chi può soltanto leggere. Progetto attivo e ultima revisione vengono
controllati sotto lock, serializzando download, archiviazione e nuove revisioni.
Lo storico resta leggibile anche se il progetto è archiviato.

Il rilascio confronta ID della revisione corrente, decisione REVIEWED e digest.
Una nuova revisione, anche REVIEWED, impedisce nuovi download dei rilasci
precedenti. CHANGES_REQUESTED, archiviazione del progetto o perdita dei permessi
impediscono nuovi download. Una proiezione con digest diverso richiede nuova
revisione e rilascio. I file già ottenuti non sono revocabili; la copia invita a
verificare lo stato in AFOS prima dell'uso. Non si introduce un'azione separata
di ritiro. Cambi di fatti, PDF o Rule Pack non aggiornano automaticamente il
risultato storico: richiedono nuova valutazione, revisione e rilascio.

La stessa chiave e payload recuperano il sommario del rilascio originario, anche
se nel frattempo è comparsa una nuova revisione; il replay non concede accesso
alla copia. L'autorizzazione e il progetto attivo sono richiesti anche per il
replay. Chiave riusata con payload diverso, revisione superata o copia già creata
con altra chiave producono 409. Nessun duplicato in caso di richieste concorrenti.

La UI congela chiave e payload in caso di rete incerta e offre retry manuale.
Dopo un salvataggio o un rifiuto definitivo richiede la rilettura dello stato;
l'errore resta visibile. Modificare note azzera la conferma. Uscire dalla pagina
perde la richiesta incerta in memoria: consultare lo storico prima di ripetere.

Il contenuto revisionato, la revisione pubblica, il sommario del rilascio e
l'HTML esatto sono conservati. Il download rivalida l'artefatto originale e la
proiezione, confronta le copie persistite con contenuto/revisione correnti e
verifica SHA-256 dell'HTML. Non rigenera il file, non richiama il motore, non
consulta il registry corrente né rilegge i byte dei PDF. I riferimenti PDF
restano quelli storici e la verifica di pagina/estratto è umana. Queste impronte
non sono firme digitali né protezione contro un amministratore che riscriva
coerentemente dati e hash.

## Persistenza e verifiche rinviate

Migrazione `20260927_0016` dopo `0015`, preparata e **non applicata**. La tabella
`conversation_dossier_releases` conserva gli ID, autore/data, chiave/hash della
richiesta, sommario, snapshot del contenuto e della revisione, HTML e hash export.
Unicità per valutazione/revisione e per valutazione/attore/chiave. FK verso
valutazione e revisione con cascata, autore con RESTRICT. Indice per lo storico.
Limiti DB su JSON e HTML: 80 KB per sommario/revisione e 6 MB per contenuto/HTML;
il servizio conserva il limite ereditato di 3 MB sulla proiezione e rifiuta
HTML oltre 6 MB. Append-only applicativo, nessun endpoint update/delete o trigger
di immutabilità. Downgrade rifiutato in presenza di rilasci.

Restano non applicate anche `0012`–`0015`. Nessuna dipendenza o configurazione
operativa aggiunta. Snapshot OpenAPI full/v1 editati come dati JSON, senza
generatore o confronto contro l'applicazione. Non sono stati eseguiti test API/web,
lint, typecheck, build, smoke, preview HTML, migrazioni, provider o CI.

Casi da validare quando autorizzati: permessi e revoche concorrenti; ID/cursori
estranei; progetto archiviato; revisioni concorrenti; idempotenza e rollback;
note invalide; copie/hash alterati; vecchi dossier v1/v2; rete incerta; download
e stampa con contenuti lunghi e caratteri speciali. Il candidato non è validato
per merge/deploy. Prossimo lavoro proposto: consolidare l'intero percorso e
preparare una sequenza di integrazione, mantenendo sospesi i gate eseguibili.
