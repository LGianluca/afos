# Roadmap operativa AFOS

Aggiornata il 2026-09-07. Questa sequenza sostituisce la precedente indicazione
di collegare subito la conversazione al dossier. Le capability deterministiche
già presenti restano disponibili; la sequenza riguarda il prossimo valore operativo.

| Blocco | Stato e risultato atteso | Gate |
| --- | --- | --- |
| Conversazione persistente | Base #71: progetto come contesto e messaggi recuperabili | Contratti tenant-scoped e persistenza |
| Conversation LLM Slice v0 | #72: implementazione e test offline completati; smoke live pendente | CI sullo SHA integrato; smoke locale separato, nessuna alpha LLM dichiarata sul VPS |
| Ricerca documentata opportunità v0 | Implementata per revisione: profilo conversazionale, discovery Responses, HTML/PDF limitati, report persistito e riapribile, avvio research senza registry | Revisione PR e CI sull'HEAD consegnato; smoke reale ancora pendente |
| Collegamento al Rule Engine | Successivo: usare solo Rule Pack approvati/versionati quando esistono, conservando input e provenienza | PASS/FAIL/UNKNOWN/NOT_APPLICABLE/CONFLICT solo dal core deterministico |
| Dossier governato | Successivo: artefatto legato a progetto/conversazione e snapshot autoritativo | Revisione e rilascio umano prima dell'uso esterno |

Il [report unico del prossimo blocco](agent/opportunity-research-v0-report.md)
contiene esito dell'implementazione autorizzata e proposta storica. Il contratto effettivo
è nell'[ADR](architecture/adr-opportunity-research-v0.md) e negli snapshot OpenAPI.
Il [runbook ricerca](runbooks/opportunity-research-development-smoke.md) descrive
configurazione e smoke reale separato; nessun merge o deploy implicito.

La ricerca assistita non certifica ammissibilità né completezza del mercato:
preferenza a fonti ufficiali, distinzione fra risultati di ricerca e documenti
letti, stati temporali motivati, incertezze e copertura esplicite.
Fonti e documenti sono dati non fidati. Nessun catalogo universale, vector database
o moltiplicazione di agenti in questo blocco.

La scelta del modello e le credenziali restano configurazione esterna e rimandata;
la loro assenza non blocca progettazione e test offline.
[Procedura smoke Conversation LLM](runbooks/conversation-llm-development-smoke.md).

PR #70 segue il proprio percorso indipendente. Nessun merge implicito di #70,
deploy o intervento VPS è parte di questa roadmap.
