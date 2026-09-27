# Integrazione del percorso conversazionale AFOS

Revisione sorgenti: 27 settembre 2026. Candidato di consolidamento:
`fix/conversation-flow-consolidation-v1`, base `21a25ede5db16aa318ac3b960653feec68aa86c6`.
Questo documento prepara l'integrazione; non esegue test, migrazioni, PR, merge
o deploy. Le istruzioni dell'utente mantengono sospesi tutti i gate eseguibili.

## Catena verificata sul repository

`main` è a `f827cfcd5272411c46ccf0c5957de719531740b0` (baseline #74).
La PR #75 è aperta con HEAD `b2a6aa28ed2076f75f005da5b123e62dfd2681a8` e non è
stata aggiornata. Prima del consolidamento il candidato è avanti di 8 commit,
con 73 file diversi da main. Sono commit cumulativi, ognuno figlio del precedente:

| Ordine | Commit remoto | Blocco | Migrazione aggiunta |
| --- | --- | --- | --- |
| 1 | `b2a6aa28ed2076f75f005da5b123e62dfd2681a8` | Leggibilità e citazioni, PR #75 | — |
| 2 | `36b693b2eee5ced3699d2d8a90e46a3d7edc64e8` | Selezione del report/bando | `0012` |
| 3 | `6cf9943b89592dbbcdeab0431ae07bad69e15411` | Risposte ancorate agli estratti | — |
| 4 | `39857043cd4131f44cb04da53d4716aaa0a25ce9` | Dati confermati e revisioni | `0013` |
| 5 | `4b5792d1e13080777f3fc221cc2e7c830c713279` | Valutazione governata | `0014` |
| 6 | `23752a43f4500c6aa73f0a5f4a8333b78ab1e7c9` | Evidenze PDF verificate dall'utente | — |
| 7 | `e674ac9e04ad9fa75590af1f372ddeb9e4e392c2` | Dossier interno e revisione umana | `0015` |
| 8 | `21a25ede5db16aa318ac3b960653feec68aa86c6` | Rilascio e copia HTML | `0016` |
| 9 | HEAD del branch di consolidamento | Coerenza dei passaggi e piano di integrazione | — |

Il branch finale contiene la catena completa: non selezionare solo gli ultimi
commit di dossier/rilascio, che dipendono da schema, servizi, contratti e UI
precedenti. I numeri dei blocchi non sono numeri di nuove PR. #70 e il commit
documentale storico `585e886` sul branch di ricerca restano separati.

## Passaggi riletti e responsabilità

| Passaggio | Controllo nel sorgente | Persistenza o risultato |
| --- | --- | --- |
| Conversazione → report selezionato | Report SUCCEEDED della stessa conversazione, anteriore al messaggio, indice opportunità valido | Focus salvato nel turno |
| Contesto → risposta | Confronto del contesto con l'audit del tentativo; fonte, anchor e citazione letterale negli estratti forniti | Solo risposta validata; nessuna attestazione semantica automatica |
| Messaggi/report → scheda | Proposta legata a messaggio utente, citazione e sequenza; conferma/correzione/revoca esplicite | Revisione per campo, autore/data e provenienza |
| Scheda/PDF → valutazione | Scelta umana del pack, digest contesto/pack, revisione corrente, provenienza ammessa e valori tipizzati | Artefatto privato, snapshot e risultato deterministico |
| Valutazione → dettaglio/dossier | Hash dell'artefatto, identità della riga, uguaglianza dei risultati e sommario; nel dossier anche binding canonici del core | Proiezione del risultato storico, senza nuova valutazione |
| Dossier → revisione | Digest, revisione attesa, decisione, note e conferma | Storico REVIEWED/CHANGES_REQUESTED; nessuna variazione dell'esito |
| Revisione → rilascio | Ultima revisione REVIEWED, progetto attivo, digest, note e conferma separata | Una copia HTML esatta per revisione |
| Rilascio → download | READ_PROJECT, progetto attivo, revisione ancora corrente, snapshot e SHA-256 della copia | Download manuale; una nuova revisione blocca nuovi download precedenti |

I PDF sono verificati dall'utente: il percorso salva pagina, estratto, valore e
metadati senza estrazione automatica. La scelta del bando nella chat non imposta
il Rule Pack. Nuove valutazioni non ereditano revisioni o rilasci. Le copie già
scaricate non sono revocabili. La resa HTML e la stampa PDF restano da verificare.

## Correzioni del consolidamento

1. La UI della valutazione ora riceve una versione del contesto dalla conversazione
   e dalla scheda. Conferme/revoche locali, nuove risposte/report noti alla pagina
   e differenze osservate rileggendo la scheda rendono da rinnovare la preparazione.
   Le associazioni restano visibili, ma il nuovo invio richiede rilettura e nuova
   conferma. Una lettura del form conclusa dopo una variazione conserva la versione
   di partenza e rimane bloccata. Una richiesta incerta mantiene chiave e payload:
   il retry recupera lo stesso salvataggio, anche dopo cambi di contesto.
2. Dettaglio e replay della valutazione riusano il controllo di integrità estratto
   dal dossier. Non basta più che il JSON sia formalmente valido: devono coincidere
   artefatto, risultato, sommario, conversazione, valutazione, autore, data e hash
   snapshot. Corruzioni o disallineamenti producono un 503 sanitizzato. Il dossier
   conserva in aggiunta i controlli canonici; forma e digest della proiezione non
   cambiano. Rimane la lettura dei vecchi artefatti applicativi v1/v2.
3. Le letture di scheda, preparazione della valutazione e file acquisiscono i lock
   di autorizzazione dall'inizio della transazione, usando READ_PROJECT. Seguono
   User → Session → Organization → Workspace → Project, quindi eventuali Dossier/
   Document e infine Conversation. La sessione è ricontrollata dopo l'attesa.
   Le letture ordinarie degli storici mantengono il loro percorso senza lock.
4. Gli storici rifiutano sommari che indicano una conversazione/valutazione diversa
   da quella autorizzata. Il download verifica anche il numero della revisione
   riportato nel sommario del rilascio. Lo storico delle valutazioni resta leggero:
   non carica né rivalida l'intero artefatto prima dell'apertura del dettaglio.

Non è introdotta una sincronizzazione in tempo reale fra browser diversi.
Le modifiche esterne non ancora lette, i documenti e i cambi del registry restano
coperti dal confronto server dei digest al comando. Il nuovo coordinamento UI
non modifica risultati, revisioni o copie già salvati, né invoca provider o motore.

## Sequenza di integrazione proposta

| Fase | Lavoro concreto | Stato attuale |
| --- | --- | --- |
| Conservazione | Salvare il consolidamento sul branch senza PR, con `[skip ci]`; leggere ref e Actions | Autorizzata in questo blocco |
| Validazione | Preparare checkout completo dell'HEAD candidato e database isolato; verificare la matrice sotto quando l'utente riabilita i gate | Sospesa |
| PR cumulativa | Portare l'intera catena in una sola PR verso main e riferirla alla #75 già inclusa; gestire allora la PR duplicata | Non aperta; richiede ripresa autorizzata della CI |
| Revisione e merge | Valutare evidenze sull'HEAD esatto e autorizzare l'integrazione | Non eseguiti |
| Ambiente di destinazione | Rilevare versione e schema effettivi, predisporre recupero, applicare migrazioni in ordine e aggiornare API/web coordinati | Non consultato né modificato |

Una sola PR cumulativa evita una sequenza di PR sovrapposte e relativi cicli CI.
Non aggiungere commit alla #75 finché la CI è sospesa. Il workflow attuale parte
su push a main e PR verso main; non cambiare workflow o protezioni per aggirarlo.
Il commit `[skip ci]` sul branch è una precauzione aggiuntiva. Il merge e il
deploy richiedono comunque una successiva autorizzazione esplicita.

## Schema e compatibilità operativa

La catena preparata è `20260907_0011` → `20260927_0012` → `0013` → `0014` →
`0015` → `0016`. Nessuna delle nuove migrazioni è stata applicata in questa sessione.

| Revisione | Dati introdotti | Dipendenza applicativa |
| --- | --- | --- |
| `0012` | Focus su report/opportunità nei turni | Letture/scritture del modello ConversationTurn aggiornato |
| `0013` | `conversation_fact_revisions` | Scheda e provenienza dei fatti |
| `0014` | `conversation_evaluations` | Valutazioni e artefatti storici |
| `0015` | `conversation_dossier_reviews` | Revisione umana del dossier |
| `0016` | `conversation_dossier_releases` | Copie rilasciate e download |

Il backend aggiornato richiede lo schema aggiornato: non basta attivare le nuove
sezioni web. Il consolidamento non aggiunge migrazioni, endpoint, dipendenze o
variabili ambiente. Il servizio di valutazione composto dal factory comprende
anche dossier/rilascio; il registry attivo serve per nuove valutazioni, non per
rileggere gli artefatti storici. La configurazione e i budget provider restano
quelli della ricerca esistente. Nessuna richiesta provider è necessaria per la
validazione con fixture.

Le migrazioni rifiutano il downgrade quando eliminerebbe dati presenti. Dopo
scritture reali, un ritorno alla versione precedente non va progettato come un
semplice downgrade automatico: il piano operativo deve conservare quei dati e
la compatibilità fra schema e applicazione. Qui non è stato eseguito alcun rollback.

## Matrice delle verifiche da riattivare

Queste sono verifiche future, **non risultati di test**. Gli snapshot OpenAPI
dei blocchi precedenti sono stati editati come dati e non confrontati con l'app.

| Area | Casi che determinano il comportamento atteso |
| --- | --- |
| Autorizzazioni | Tenant/ID/cursori estranei; viewer può leggere ma non scrivere; sessione scaduta durante un'attesa; revoca permessi e archiviazione concorrenti |
| Ricerca | Focus appartenente ad altro turno/conversazione; estratto non fornito; contesto alterato; riferimenti corretti ma sintesi semanticamente errata da distinguere |
| Scheda | Proposta corretta/revocata; revisione e sequenza superate; nuovo report; retry identico e chiave riusata con payload diverso |
| UI e concorrenza | Cambio dato mentre il form è pronto o in lettura; rilettura scheda con variazioni; payload incerto congelato; nessuna nuova chiamata automatica al motore/provider |
| Valutazione | Pack assente/cambiato; fatto non ammesso; prove miste; PDF sostituito/archiviato; tipizzazione; nessun riuso della revisione superata |
| Persistenza | Rollback prima del commit; artefatto/hash/dettaglio/sommario incoerenti; v1/v2 storici; storico paginato; replay senza registry |
| Revisione e rilascio | Digest/revisione superati; revisori concorrenti; un rilascio per revisione; nuova revisione blocca copia precedente; hash HTML alterato |
| Esportazione | Unicode, testo simile a HTML, contenuti lunghi, stampa, nome/hash file, download autorizzato e rete incerta |
| Contratti e composizione | BFF, router, factory, schemi OpenAPI full/v1/v2 e catena Alembic su database isolato |

La sola lettura dei sorgenti non certifica questi casi. Nessun test API/web,
lint, typecheck, build, smoke, avvio applicativo, preview, provider, migrazione
o CI è stato eseguito nel consolidamento.
