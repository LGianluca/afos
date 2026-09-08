# Exa diretto — configurazione e due prove separate

## Addendum B, soltanto branch fix/smoke-b-contract-guards

Queste modifiche NON sono nel candidato A 09a8a01 e NON sono applicate al runtime.
Usare dopo revisione/integrazione separata; nessuna nuova CI richiesta qui.
Il documento preparatorio originale è conservato in
[smoke-B-static-review-09a8a01.md](smoke-B-static-review-09a8a01.md), senza
riscriverne le conclusioni storiche. Per l'avvio web B sostituire l'avvio nudo
`npm start` proposto nel documento con il launcher seguente (dalla root del
worktree/versione B, quando autorizzata):

```powershell
# Solo preflight: nessun avvio o richiesta di rete.
python scripts/smoke_b_web.py --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json'
# Solo dopo autorizzazione e artefatto web costruito dalla versione B:
python scripts/smoke_b_web.py --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json' --start-web
```

Preflight e launcher condividono la stessa proiezione dell'ambiente: BFF ricerca
370 s, BFF chat 140 s, API locale 127.0.0.1:8000. Un valore esplicito diverso
nel JSON causa errore, non fallback a 65 s; se assente viene impostato 370 s
nell'ambiente del processo web. Le chiavi provider non sono inoltrate. Il JSON
non viene modificato. Il launcher API e il probe A rimangono invariati.

Il payload di confronto viene misurato dopo serializzazione completa UTF-8
(schema, messaggi, routing e strumenti inclusi), prima della prenotazione e
dell'HTTP. Sopra 100000 byte: context_limit con conteggio/limite e http_requests=0;
nessuna riduzione dei passages o consumo del budget. Il runner mantiene la
gestione esistente dei risultati parziali con fonti valide, soggetti ai limiti
del report stesso. CONFLICT richiede almeno due triple distinte
(source_id, anchor, quote) nelle claim temporal_status: ogni riferimento deve
passare la validazione esistente. È controllo strutturale, non prova semantica.

## Runbook precedente (stato della base 09a8a01)

Implementazione PR74 su branch feat/pr74-exa-direct-discovery, discendente da
73da277/edf77adc. Runtime esistente NON aggiornato; API arrestata. Turno ricerca
8991625b-faae-48c2-b5c3-db49046defb1 ancora esaurito; nessun reset o grant.
Residuo live attuale: **0 POST OpenRouter / 0 POST Exa / 0 ricerche**.

## Configurazione esterna, a cura dell'operatore

File esistente: **C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json**.
Inserire personalmente la proprietà stringa EXA_API_KEY con la chiave Exa;
non inviarla in chat, non copiarla nel repository e non stamparla.
Servono account/credito Exa separati: chiave e credito OpenRouter non valgono.

Per preparare il percorso diretto impostare, mantenendo le altre proprietà:

```json
{
  "AFOS_RESEARCH_DISCOVERY_PROVIDER": "exa",
  "AFOS_OPENROUTER_WEB_SEARCH": "disabled",
  "AFOS_OPENROUTER_ENDPOINT": "streamlake/fp8",
  "AFOS_RESEARCH_PROVIDER_TIMEOUT_SECONDS": "100"
}
```

Non modificare modello deepseek/deepseek-v4-flash (0423), reasoning, fallback,
max output chat 1500 o cap ricerca 4000. Timeout ricerca concordati:
100/chiamata, runner 330, orchestratore 340, tentativo 355, BFF 370, browser 380.
Massimo tre fonti. La nuova configurazione non è stata scritta da questo incarico.
Default senza selettore: vecchio OpenRouter, o OpenAI per le configurazioni OpenAI.
Exa esplicito senza chiave disabilita la ricerca; non ripiega sul server tool.

## A — preflight senza chiamate, poi eventuale isolata

Aprire il worktree:
C:\Users\lammi\Desktop\Projects\YepaResearch\afos-opportunity-research-v0\artifacts\pr74-provider-diagnostics.
Il Python esistente utilizzabile è nel sibling afos-openrouter-provider-v0\.venv.
Eseguire il seguente **preflight** dopo aver configurato Exa; non effettua rete,
grant, avvio servizi o scritture al ledger:

```powershell
$candidateHead = git rev-parse HEAD
& 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\.venv\Scripts\python.exe' scripts/exa_discovery_probe.py `
  --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json' `
  --ledger 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json' `
  --epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0 `
  --expected-head $candidateHead
```

Output: SHA, sola presenza chiave e tre residui. Nessuna stampa della chiave.
Il lock esistente deve essere libero (API smoke ferma). Nessuna inizializzazione
di ledger o database. Confermare separatamente che lo SHA sia il candidato CI.

L'isolata pagata **non è autorizzata ora**. In un incarico successivo servono
CI verde, autorizzazione e grant esplicito di 0 POST OpenRouter/+1 POST Exa/+1
ricerca. grant_services è un'azione operativa separata, mai invocata dal probe
o dall'avvio. Dopo autorizzazione, aggiungere al comando --execute-once e
--output con un percorso nuovo esterno al repository. Il file è un marker
esclusivo e contiene solo audit sanitizzato; non eliminarlo per riprovare.
La fixture usa il profilo sintetico originale con hash e citazioni letterali.
Atteso: 200, SearchHit validi oppure lista vuota esplicita, una prenotazione Exa,
nessun POST OpenRouter e nessuna acquisizione/report. Nessun retry dopo errore.

## B — percorso completo tramite UI

Solo dopo isolata positiva e nuova autorizzazione: grant separato +2 POST
OpenRouter/+1 POST Exa/+1 ricerca. Applicare il candidato verificato allo stack
locale mantenendo DB e ledger. Il launcher supporta:

```text
python scripts/openrouter_local_api.py api --config <file-esterno>
  --ledger <budget.json-esistente> --epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0
  --enable-live
```

Non eseguire ora. Per Exa live il ledger persistente è obbligatorio; il launcher
acquisisce owner.lock per tutta la vita dell'API e non concede budget. Avvio
senza --enable-live rimuove entrambe le chiavi. Un ledger a zero rimane a zero.

Usare un nuovo turno mediante normale invio UI in modalità Cerca bandi, con il
messaggio evaluation/opportunity-research/v0/synthetic-smoke-profile.json;
profilo esplicitamente sintetico, non Yepa. Non riaprire il turno esaurito.
Verificare 2 POST OpenRouter (profilo/confronto), 1 POST Exa, massimo tre fonti,
provenienza e report persistito una sola volta; reload senza altre chiamate.
Nessun risultato Exa può sostituire le fonti realmente lette dal reader.

## Contabilità e limiti

Le due prove insieme richiedono 2 POST OpenRouter +2 POST Exa/2 ricerche.
Search standard nominale USD 0,007 ciascuna fino a dieci risultati; proposta
numResults=3, nessun contenuto/summary richiesto. Verificare credito Exa nel
dashboard prima della futura autorizzazione. costDollars è stima, non addebito
definitivo; audit cost_usd null quando ignoto. Non sommare null come zero.

Il ledger conserva i vecchi grant/reservations, incluso il quarto incremento;
le vecchie prenotazioni non vengono trasformate in attestazioni di esecuzione.
Nuovi eventi registrano servizio e ricerche prenotate; observations collegano
risposta ricevuta, consumo attestato e costo stimato/effettivo disponibile.
Un timeout può avere consumo ignoto: la prenotazione resta spesa localmente.
Nessun reset, rimborso implicito o aumento automatico del budget USD 0,10.
