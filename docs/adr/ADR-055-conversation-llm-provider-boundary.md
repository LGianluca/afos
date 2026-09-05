# ADR-055 — Conversation LLM provider boundary

Stato: adottato per Conversation LLM Slice v0, su richiesta di implementazione.

Il dialogo persistente deve produrre una risposta LLM reale senza trasferire al
modello decisioni di ammissibilità, autorizzazione, gestione di turni o strumenti.

Decisione: port `LLMProvider` tipizzato e adapter unico OpenAI Responses con SDK
Python ufficiale fissato a 3.8.0. SDK runtime motivato da gestione asincrona,
contratto Responses, errori tipizzati e request ID; evita un client HTTP applicativo
duplicato. Retry SDK disabilitato e configurazione esplicita del modello.
Il lock runtime aggiunge openai/httpx2/httpcore2/jiter/sniffio/truststore e aggiorna
idna a 3.19 perché httpx2 richiede almeno 3.18; i restanti pin restano invariati.
Nessun secondo provider e nessun fake nel runtime.

Orchestrazione separata in tre transazioni corte con autorizzazione finale e claim
scadibili. Persistenza unica per risposta; nessuna promessa exactly-once delle
richieste esterne. Il costo di un retry ambiguo resta un limite esplicito.

Playwright è una nuova dipendenza esclusivamente di sviluppo web, motivata dalla
verifica browser richiesta di invio, reload, retry e layout. Usa un server HTTP
sintetico e non aggiunge dipendenze al container di produzione.

Conseguenze: nessuna funzionalità deterministica dipende da disponibilità o chiave
LLM. Per futuri tool servirà un contratto e dispatch mediato esplicito; questo ADR
non autorizza framework agentici, nuovi artefatti, merge o deploy.
