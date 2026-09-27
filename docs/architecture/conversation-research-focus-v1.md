# Approfondimento di report e opportunità selezionati

Data: 27 settembre 2026. Candidato sul branch `feat/research-focus-v1`, basato
sulla PR #75, ancora non integrata. Nessuna nuova dipendenza o entità di dominio.

## Contratto

`POST .../conversations/{conversation_id}/turns` accetta due campi facoltativi:

| Campo | Significato |
| --- | --- |
| `research_report_turn_id` | UUID del turno che contiene il report salvato |
| `research_opportunity_index` | Indice intero 0–2 nell'array immutabile `opportunities`; null seleziona il report intero |

L'indice richiede il riferimento al report. La selezione è consentita solo con
`intent=conversation`. Entrambi i campi null/omessi mantengono il comportamento
precedente: ultimo report riuscito anteriore al messaggio e proiezione esistente.
I campi sono restituiti da `TurnRead` e conservati nel turno, non nel testo utente.
Gli snapshot OpenAPI sono aggiornati editorialmente; la rigenerazione non è stata
eseguita e rimane una verifica futura.

Il BFF valida UUID, indice e combinazione dei campi. Il servizio ripete la
validazione e, entro lo scope autorizzato, richiede un turno precedente della
stessa conversazione, riuscito e con report di ricerca. Un riferimento ad altra
conversazione o a un report assente restituisce il generico errore risorsa non
trovata; un indice fuori dall'array effettivo è una richiesta invalida.

La selezione entra nel fingerprint idempotente: stesso contenuto con una scelta
diversa e la stessa chiave è un conflitto. Il fingerprint delle richieste senza
selezione resta invariato. Ogni tentativo usa la selezione persistita nel turno e
ricontrolla il report nello scope corrente; non segue un eventuale report più nuovo.

## Proiezione del contesto

Per una selezione esplicita, la cronologia più vecchia viene ridotta per lasciare
almeno metà del limite caratteri alle fonti, quando la domanda più recente lo
consente. La domanda più recente resta intera; nessun messaggio salvato viene
modificato. Se neppure i metadati minimi entrano, il turno fallisce `context_limit`
prima dell'avvio di un tentativo provider.

Con un'opportunità selezionata si considerano soltanto le fonti collegate alle sue
evidenze. Gli estratti citati hanno precedenza; a parità, si usa il numero di parole
di almeno quattro caratteri in comune con la domanda. Gli ex aequo mantengono
l'ordine del report. La selezione dell'intero report considera tutte le fonti
salvate, comprese la quarta e la quinta. Questo ordinamento lessicale non è una
valutazione di ammissibilità o una garanzia di pertinenza semantica.

Si includono solo passaggi interi, con anchor, testo e metadati originali. Titolo
del bando e messaggi assistant precedenti non diventano evidenze. Una fonte può
parlare di più misure: il prompt richiede di distinguere quella selezionata.
Se il bando non ha evidenze collegate, il contesto lo dichiara e non aggiunge fonti
di altre opportunità. I metadati delle fonti e i campi di riepilogo del report
entrano soltanto nello spazio residuo. Un passaggio troppo lungo può essere omesso.

La proiezione include conteggi di fonti/passaggi omessi, anche quelli fuori ambito,
e nomi dei campi di riepilogo esclusi. L'audit salva selezione, hash del report e
del contesto, fonti/hash/anchor inclusi e questi conteggi. Il report immutabile
consente di ricostruire gli elementi esclusi senza duplicare tutti i testi nell'audit.
`http_requests=0` nel sotto-audit indica assenza di nuove acquisizioni di fonti;
la generazione LLM avviene comunque solo dopo l'invio o il retry esplicito.

## Interfaccia e persistenza

I pulsanti nel report impostano il contesto e portano il focus al messaggio, senza
inviare né sostituire la bozza. Il riepilogo mostra bando e data del report;
“Usa l'ultimo report” rimuove la selezione per il prossimo messaggio.
Durante un invio incerto la scelta resta congelata insieme alla chiave idempotente.
La riapertura recupera la scelta dell'ultimo turno persistito, anche se il report
non rientra nella prima pagina. Il riepilogo usa soltanto GET autorizzati; un errore
di caricamento non cambia silenziosamente il riferimento. Una nuova ricerca non
riceve questa selezione e, quando il suo turno è salvato, la rimuove dal compositore.
Una scelta non ancora inviata non viene salvata tra ricaricamenti della pagina.

Migrazione candidata `20260927_0012` dopo `20260907_0011`: due colonne nullable,
FK composta sulla stessa conversazione e vincolo su intent/indice/autoriferimento.
I turni esistenti rimangono senza selezione. Il downgrade rifiuta di eliminare
selezioni già persistite. Gli esempi `AFOS_EXPECTED_ALEMBIC_REVISION` sono aggiornati;
nessun database o ambiente effettivo è stato modificato. Prima di un futuro avvio
di questa versione occorre applicare la migrazione e allineare la configurazione
reale nell'ambito di un deploy autorizzato.

## Stato delle verifiche

Solo revisione statica dei sorgenti e del diff. Su indicazione dell'utente non
sono stati eseguiti test, lint, typecheck, build, CI, migrazioni o prove provider.
Restano da verificare quando autorizzato: isolamento tenant/conversazione,
idempotenza con selezione diversa, persistenza e vincoli PostgreSQL, proiezione
entro il limite, report con sole fonti, indice zero, fonte quarta/quinta, retry
con invio incerto, riapertura e compatibilità degli snapshot OpenAPI.
