# Ripresa AFOS: valutazione governata dalla conversazione

Checkpoint storico. Il [checkpoint corrente](checkpoint-conversation-document-evidence-20260927.md)
descrive l'estensione alle prove documentali implementata nel blocco successivo.

Data: 27 settembre 2026. Branch `feat/conversation-rule-pack-evaluation-v1`.
Base remota: `39857043cd4131f44cb04da53d4716aaa0a25ce9` della scheda dati.
La catena include scheda, risposte strutturate, selezione del bando e PR #75 aperta.
Il branch corrente non ha PR; `main` resta alla baseline #74.

## Istruzione vigente

L'utente ha approvato il prossimo step mantenendo la sospensione di test/API/web,
lint, typecheck, build, smoke e CI. Nessuna migrazione, chiamata provider o prova
applicativa. Conservare il lavoro su branch dedicati senza PR; non aggiornare
la #75 o main, non integrare né distribuire. Workflow e protezioni invariati.
Il sospetto di quota Actions esaurita resta una causa non verificata.

## Candidato implementato

- Scelta esplicita della misura risolta dal registry governato del server,
  riusando la policy esistente di un solo pack attivo valido.
- Catalogo dei fatti e mappatura umana di revisioni confermate, con valori
  tipizzati e presa visione dei fatti non forniti.
- Dichiarazioni ammesse solo dove la policy del pack le consente;
  nessuna promozione a evidenza documentale o di registro.
- Riutilizzo della preparazione canonica e del workflow deterministico,
  con snapshot persistente e audit privato di input, provenienza, pack e outcome.
- Impronte del contesto/pack, idempotenza, rilettura su conflitto e retry manuale
  con identica richiesta dopo esito di rete incerto.
- Storico e dettaglio recuperabili senza rivalutare; risultati interni,
  senza rilascio dossier o trasferimenti automatici tra conversazioni.

Il [contratto del blocco](../architecture/conversation-rule-pack-evaluation-v1.md)
descrive API, limiti e casi ancora da verificare. Il valore interpretato può
differire dal testo sorgente: è una nuova dichiarazione umana tracciata, non una
conversione semantica certificata dal server. L'aggancio alle evidenze documentali
del dossier non è ancora implementato nel percorso conversazionale.

Migrazione `20260927_0014` dopo `0013` preparata, **non applicata**; anche `0012`
e `0013` rimangono non applicate in questa sessione. Solo esempi ambiente
aggiornati. Snapshot OpenAPI editati come dati senza generazione o verifica
contro l'applicazione. Nessuna modifica alle regole, ai provider o ai budget.

## Verifiche e ripresa

Sola lettura dei sorgenti e del diff. Nessun test o controllo applicativo:
il candidato non è validato per merge/deploy. Salvare con `[skip ci]` come
precauzione aggiuntiva su branch senza PR e leggere Actions per verificare
l'assenza di esecuzioni, senza avviarne o rilanciarne alcuna.

Prossimo blocco proposto: collegamento alle evidenze documentali del progetto/
dossier con riferimenti autorizzati, verifica della provenienza e mantenimento
dei fatti mancanti quando la prova richiesta non è disponibile. La revisione e
il rilascio umano del dossier restano un passaggio distinto e successivo.
