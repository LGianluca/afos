# Ripresa AFOS: dossier interno e revisione umana

Checkpoint storico. Il seguito è descritto nel
[checkpoint rilascio ed export](checkpoint-conversation-dossier-release-20260927.md).

Data: 27 settembre 2026. Branch `feat/conversation-internal-dossier-v1`.
Base remota: `23752a43f4500c6aa73f0a5f4a8333b78ab1e7c9`, evidenze PDF.
La catena comprende valutazione, scheda dati, risposte strutturate, selezione del
bando e PR #75. Nessuna nuova PR; `main` resta alla baseline #74.

## Vincoli vigenti

L'utente ha autorizzato questo prossimo passo mantenendo sospesi test API/web,
lint, typecheck, build, smoke, migrazioni, provider e CI. Solo lettura, editing e
revisione di sorgenti/diff. Salvare su branch senza PR, con `[skip ci]`; non
aggiornare #75 o main, non integrare, distribuire o accedere al VPS. Workflow e
protezioni invariati. La quota Actions esaurita resta un'ipotesi, non una causa
verificata del precedente errore.

## Candidato implementato

- Dossier apribile da ogni valutazione salvata e dal suo storico, riusando il
  dossier governato già persistito senza rivalutare o consultare il registry.
- Requisiti, riferimenti normativi, azioni, fatti mancanti, limiti e prove;
  collegamenti dalle regole alle evidenze utilizzate.
- Riapertura autorizzata dei PDF quando i metadati coincidono con lo snapshot.
- Revisione interna con note, conferma esplicita, autore/data e decisione
  REVIEWED oppure CHANGES_REQUESTED, senza modificare esiti o rilasciare all'esterno.
- Storico persistente per valutazione, numero di revisione, digest del contenuto,
  protezione da aggiornamenti concorrenti e retry manuale idempotente.
- Proiezione pubblica controllata, distinta dall'audit privato e dal Dossier
  dell'intake documentale; vecchi artefatti applicativi v1/v2 leggibili.

Il [contratto](../architecture/conversation-internal-dossier-v1.md) descrive API,
autorizzazioni, consistenza, limiti e verifiche future. UPDATE_PROJECT abilita la
revisione interna, anche per l'autore della valutazione; nessuna doppia revisione
o qualifica professionale viene attestata. REVIEWED non implica ammissibilità.
I riferimenti PDF sono storici e la verifica del contenuto resta umana.

Migrazione `20260927_0015` preparata e **non applicata**, come le precedenti
`0012`–`0014`. Nessuna nuova dipendenza. Snapshot OpenAPI editati come JSON,
senza avvio dell'applicazione o generatori.

## Verifiche e prosecuzione

Sorgenti e diff rivisti; nessuna verifica applicativa eseguita. Il candidato
richiede validazione prima di merge/deploy. Dopo il salvataggio remoto leggere
lo stato Actions del commit senza avviare o rilanciare workflow.

Prossimo blocco: rilascio umano esplicito e copia esportabile, legati alla
revisione e allo snapshot del dossier. Il rilascio è distinto dalla revisione
interna; questo commit non pubblica documenti né esegue invii esterni.
