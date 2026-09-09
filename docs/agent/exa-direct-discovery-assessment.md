# Discovery Exa diretta — valutazione, non implementazione

8 settembre 2026. Pubblicato edf77adc sul branch PR74 feat/openrouter-provider-v0
e sul branch docs/pr74-close-20260907. Non risolve il finish_reason live e non
è applicato al runtime. Nessuna inferenza, ricerca, grant, test o modifica runtime
in questa valutazione. Residuo 0 POST/0 ricerche.

## Riscontro sulla generazione esistente

GET https://openrouter.ai/api/v1/generation con l'ID già noto
gen-1788858200-17ebXZZkmuviFFCLYw2g e autenticazione dello smoke: **HTTP 404**.
Nessun corpo di completamento o tool call recuperato. Non è il 404 storico della
discovery: il probe aveva HTTP 200. Non dedurre cancellazione, mancata esecuzione
o causa del 404 dal solo stato. Nessun contatto al supporto, logging esteso o retry.
EXA_API_KEY non presente nella configurazione protetta dello smoke; non cercate
altre credenziali personali né presunta assenza di un account Exa dell'operatore.

## A oppure B

| Percorso | Cosa manca | Impatto |
| --- | --- | --- |
| A: server tool OpenRouter | Corpo/tool_calls, ID e risultati correlati; conferma ufficiale della semantica tool_calls al limite 1 e della continuazione eventualmente necessaria | Meno codice nuovo, ma blocco esterno non dimostrabilmente risolto. Nessun altro retry nella configurazione attuale |
| B: Exa diretto | Chiave e credito Exa, piccolo adapter HTTP e wiring, contabilità multi-provider | Protocollo ricerca autonomo, niente finish_reason né loop del modello nella discovery; verificabile separatamente |

Raccomandazione: B, perché il seam discover(profile, limits) esiste già e
ResearchRunner consuma SearchHit, non narrativa discovery. Nessun framework,
agente nuovo, Exa Answer/Agent o migrazione del report. DeepSeek via OpenRouter
resta per profilo e confronto; assemblaggio report resta locale.

## Contratto esterno verificato

[Search API ufficiale](https://exa.ai/docs/reference/search): POST
https://api.exa.ai/search, autenticazione x-api-key con **chiave Exa separata**.
Proposta minima: query derivata deterministicamente dal profilo validato,
type=auto, numResults=3, contents.text=false e contents.highlights=false.
Niente summary, subpages, additionalQueries o outputSchema. Risultati results[]
con url/title/id, requestId e costDollars quando disponibili. Normalizzare
url/title in SearchHit, snippet vuoto e rank locale. results mancante/malformato
è errore, lista vuota è discovery senza piste. costDollars è stima, non fattura.
Nessun affidamento al campo deprecato resolvedSearchType.

[Prezzi ufficiali](https://exa.ai/pricing): Search standard USD 7/1000 richieste
fino a 10 risultati: USD 0,007 per la richiesta proposta da tre risultati.
Non usare Deep/Agent né riassunti. Credito OpenRouter non considerato spendibile
su Exa; credito effettivo e fatturazione della chiave nuova vanno verificati nel
dashboard Exa prima del live. Limiti pubblicati: Starter 10 QPS, PAYGO fino a
25 QPS; account reale non verificato. AFOS invia una richiesta seriale, zero retry,
non aumenta i limiti e registra 429 come fallimento. Budget operativo USD 0,10
condiviso fra servizi resta un accordo operativo, non un tetto garantito da AFOS.

Nessuna chiamata a /contents: IsolatedSourceReader acquisisce le fonti originali.
I metadati Exa sono UNTRUSTED_DATA e piste, mai evidenze lette o stati ufficiali.
Nessun filtro publishedDate per inferire apertura di bandi: apertura/annuncio
dipendono dalle fonti acquisite e dal controllo di provenienza esistente.

## File e lavoro strettamente necessari

1. **Nuovo apps/api/app/adapters/exa_discovery.py**: httpx2 già presente,
   endpoint HTTPS fisso, nessun SDK nuovo. Timeout totale 100 s massimo con
   cancellazione ereditata dal runner; niente redirect/retry. Risposta limitata
   in byte, JSON e campi validati, deduplicazione e massimo tre piste. URL
   HTTPS validi senza credenziali; DNS/SSRF e redirect verificati dal reader.
   Audit consentito: provider=exa, phase=discovery, HTTP/durata/requestId,
   numero risultati, richiesta contabilizzata, costo stimato Decimal/null;
   error tag da allowlist, niente corpo/query/chiave nei log. Distinguere
   prenotazione locale, richiesta inviata, risposta valida e addebito noto.
2. **apps/api/app/api/lib/research_config.py**: selettore proposto
   AFOS_RESEARCH_DISCOVERY_PROVIDER=openrouter|exa, default precedente;
   EXA_API_KEY richiesta solo per exa. Nessun fallback se assente. Non legare
   più l'abilitazione Exa diretta ad AFOS_OPENROUTER_WEB_SEARCH=exa.
   DeepSeek/routing e timeout ricerca 100/330/340/355/370/380 invariati.
3. **apps/api/app/services/opportunity_research.py**: piccolo Protocol
   WebDiscovery con la firma già esistente, senza cambiare schema SearchHit,
   runner, provenienza, report o transazioni.
   **apps/api/app/adapters/openrouter_research.py**: annotare l'iniezione con
   quel Protocol anziché il tipo concreto OpenRouterWebDiscovery.
4. **scripts/openrouter_smoke_ledger.py**, launcher locale e budget wiring:
   oggi ogni reservation costa implicitamente un POST OpenRouter; non chiamare
   consume(1) per Exa spacciandolo per POST modello. Aggiungere eventi espliciti
   per servizio, con compatibilità di lettura dello storico immutato, lock e
   prenotazione atomica prima di I/O. Adeguare anche il validatore fermo a tre
   grant: il quarto grant del probe è già registrato e NON va duplicato.
   Accettare budget zero all'avvio senza grant impliciti. Usare 0 POST OpenRouter
   +1 ricerca Exa per discovery diretta e riportare anche il totale HTTP pagato.
5. **infra/config/openrouter.env.example**, documenti operativi e test:
   soli nomi/configurazioni fittizie, default preservato; documentare nuovo
   selettore, chiave separata e significato dei contatori. Nessuna chiave web.
   Test in famiglia test_conversation_* per rientrare nel catalogo harness,
   oltre ai test ledger esistenti. Nessun cambio BFF/UI o migrazione DB prevista.

La verifica di audit aggregato deve distinguere i servizi: sommare i costi noti
di Exa e OpenRouter senza inventare token Exa o trattare costo assente come zero.
Il controllo di cancellazione del runner mantiene la scadenza complessiva;
nessuna fase la rinnova, nessuna transazione DB durante rete esterna.

## Piano di verifica, non eseguito

1. Implementazione e regressioni offline con MockTransport: richiesta esatta,
   chiave separata e assente, 200 con risultati/vuoto, risposta malformata,
   duplicati/URL ostili, 401/402/429/5xx, timeout/cancellazione, limite byte,
   zero retry, audit sanitizzato e costi Decimal. Ledger: storico/quarto grant
   conservati, budget zero blocca prima della rete, restart non ripristina nulla.
   Runner con fixture: ricerca→reader→confronto, citazioni inventate rifiutate,
   risultati tardivi scartati. Non full suite locale.
2. Solo dopo nuova autorizzazione e disponibilità Exa: prova isolata adapter
   reale con profilo sintetico già preparato; **0 POST OpenRouter, 1 POST Exa /
   1 ricerca**, costo nominale USD 0,007. Zero profilo, fonti o report. Verificare
   richiesta contata una volta, SearchHit validi o risultato vuoto esplicito.
3. Solo se isolata positiva: singolo invio manuale supportato con profilo
   sintetico completo, **2 POST OpenRouter +1 POST Exa**, quindi tre POST pagati
   totali e una ricerca. Acquisizione di massimo tre fonti mediante reader
   esistente (ulteriori HTTP non provider, limitati dalle regole del reader).
   Verificare risposta/report persistiti una volta e reload senza altre chiamate.
   Il turno precedente resta esaurito: servirà un nuovo turno tramite normale UI,
   mai reset. Nessun nuovo turno creato durante questa valutazione.

Per entrambe le prove in sequenza occorrerebbero complessivamente **2 POST
OpenRouter +2 POST Exa / 2 ricerche**, quattro POST pagati totali. Nessun grant
applicato o autorizzazione implicita: residuo resta 0/0. Parte Exa nominale
USD 0,014, più i due costi modello e spesa storica da riconciliare prima del live.
La disponibilità dei crediti Exa e l'esito di fonti/confronto non sono garantiti.
