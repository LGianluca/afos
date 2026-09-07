# OpenRouter: un solo smoke locale Windows/PowerShell

Aggiornamento autorizzato: DeepSeek V4 Flash **0423 a pagamento**, senza cambiare
versione o usare altri modelli. Il primo POST live ha restituito HTTP 429 in 504 ms:
turno fallito e messaggio conservato, nessuna discovery eseguita. Anche il secondo
tentativo manuale ha restituito 429 (500 ms, DeepInfra). Restano 3 POST
e 1 ricerca; non azzerare contatori o marker e non ripetere la preparazione live.
La [diagnosi del tentativo esistente](../agent/openrouter-first-attempt-diagnosis.md)
riporta credito, routing, correzione diagnostica/UI e condizioni per un singolo
retry manuale, che richiede autorizzazione separata. I comandi di avvio iniziale
sotto sono documentazione del setup, non una procedura per ripartire da zero.

## Modello e prezzi verificati

[Catalogo](https://openrouter.ai/api/v1/models) e
[endpoint esatti](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4-flash/endpoints):
`deepseek/deepseek-v4-flash`, canonical slug
`deepseek/deepseek-v4-flash-20260423`, nome DeepSeek V4 Flash 0423.
Non usare -0731, vision, latest o :online.
[Fotografia completa](../../evaluation/openrouter/v0/paid-catalog-observation.json).

Endpoint predefinito `deepinfra/fp8`: USD **0.09/M input**, **0.18/M output**,
cache read 0.018/M (non assunto nella stima). Context 1048576, max completion 65536.
Metadata dichiarano max_tokens, tools, tool_choice required, response_format,
structured_outputs e reasoning. Reasoning non obbligatorio; non è dichiarato
supports_max_tokens separato. AFOS richiede enabled=false ed exclude=true.
Supporto dichiarato nel catalogo, da confermare sul reale endpoint nello smoke.

`AFOS_OPENROUTER_ENDPOINT` seleziona server-side un singolo tag di routing per il
modello pagato, condiviso da chat, ricerca e discovery. Default `deepinfra/fp8`;
valori vuoti, URL o liste sono invalidi e disabilitano la capacità. Il tag deve
essere verificato nel catalogo: la validazione locale controlla solo la sintassi.
Il routing dei modelli gratuiti resta invariato. `provider.only` contiene soltanto
il tag configurato, allow_fallbacks=false, require_parameters=true.

Per lo smoke locale è autorizzata la sola configurazione `streamlake/fp8`.
GET catalogo del 2026-09-07 18:34:31 UTC: HTTP 200, endpoint status 0, nome
`StreamLake | deepseek/deepseek-v4-flash-20260423`, contesto 1024000 e completion
384000; supporta reasoning, max_tokens, tools, response_format e structured_outputs.
Prezzi USD/M: input 0.088606, output 0.177212, cache read 0.0177212.
Sono disponibilità/capacità dichiarate, non una verifica con inferenza.
Nessun cambio di modello, timeout, cap token o fallback. Prima di ogni riavvio
conservare il registro persistente delle prenotazioni: il residuo attuale è
3 POST e 1 ricerca, non il budget iniziale indicato nell'esempio di setup.
Il riavvio deve riusare quel registro con lock esclusivo e fallire se manca;
non eseguire il launcher iniziale per recuperare un turno già esistente.

Modello esplicito configurabile; nessuna sostituzione automatica.
Il guard free precedente resta per i modelli :free; il modello pagato esatto è
autorizzato separatamente nel connettore. I cap tariffari della richiesta pagata
sono USD 1/M input e 1/M output, zero tariffa per richiesta d'inferenza:
sono filtri di routing, NON il prezzo osservato o un limite totale di spesa.
Ricontrollare i metadata prima dell'attivazione se prezzi/disponibilità cambiano.

## Ambiente preparato

Worktree: `C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0`.
Python 3.13 nella .venv; Node **22.23.2** dedicato sotto artifacts/node22.
Il Node globale non è stato cambiato. Dipendenze API/web installate.
PostgreSQL 17 locale, cluster `artifacts/openrouter-smoke/data`, porta **55439**,
utente/database `afos_openrouter_dev`, solo dati sintetici.
Migration `20260907_0011` e bootstrap ordinario eseguiti; nessun registry.
API 127.0.0.1:8000; web 127.0.0.1:3000. Nessuna configurazione VPS.

`scripts/openrouter_local_api.py` riusa le CLI migrate/bootstrap e la factory AFOS.
Per default toglie la chiave e disabilita la ricerca prima di creare l'app.
Inserire la chiave nel file non attiva da solo il provider nel processo già avviato.

```powershell
Set-Location 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0'
& .\scripts\openrouter-local.ps1 -Action Status
Invoke-RestMethod http://127.0.0.1:8000/ready
```

Status mostra soltanto presenza/assenza chiave, porte e marker live. Non esportare
environment, HAR, cookie o log debug HTTP. Log API in artifacts/openrouter-smoke;
le righe openrouter_call contengono solo metadata consentiti.

## Chiave e login, fuori Git

File esatto:
`C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json`.
Directory con ACL limitata all'operatore. Aprirlo e inserire personalmente la chiave
nel valore vuoto di OPENROUTER_API_KEY, lasciando intatti gli altri valori:

```powershell
notepad.exe 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json'
```

Non incollare la chiave in chat. Non serve OPENAI_API_KEY; nessun loader implicito
o chiave nel frontend. Configurazione di riferimento senza segreti:
[openrouter.env.example](../../infra/config/openrouter.env.example).
Il JSON esterno viene letto dal launcher; la factory standard non carica file .env.

Aprire **http://localhost:3000/landing**. Email: **afos-smoke@example.com**.
Password sintetica già generata, nel file esterno protetto:

```powershell
notepad.exe 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\bootstrap-password.txt'
```

Usare Accedi, non registrare un altro account. Login browser ordinario già verificato
in preparazione, senza messaggi/ricerca. L'utenza appartiene al solo tenant sintetico.

## Budget: cosa è applicato e cosa è stimato

- **5 POST AFOS→OpenRouter complessivi**: chat 1, profilo incompleto 1,
  profilo completo/discovery/confronto 3. Budget atomico condiviso dai due client,
  riservato prima dell'HTTP; errori e timeout consumano la prenotazione.
  La sesta richiesta è bloccata prima della rete.
- **1 ricerca Exa**: prenotazione condivisa, max_uses=1, max_tool_calls=1,
  max_results/max_total_results=3, max_characters=1600. Plugin alternativi disabilitati.
- **3 fonti AFOS** al massimo: 5 MB/fonte, 20 pagine PDF, 20000 caratteri di testo
  acquisito complessivi, 8 s/fonte; fino a 12 GET contando i redirect autorizzati.
- Input: massimo **100000 byte UTF-8 del JSON completo** per POST, schema incluso;
  nessun parametro di cap input-token dichiarato dal provider. Il limite byte non
  va presentato come numero esatto di token. Contesto chat massimo 24000 caratteri.
- Output: chat 1500 token; ogni fase ricerca massimo **4000 token**.
  Reasoning disabilitato esplicitamente; niente budget numerico separato non supportato.
- Zero retry automatici AFOS/SDK; un solo POST per invocazione adapter.
  Zero fallback modello o endpoint. Un solo processo API, senza workers/reload.

La discovery ospitata produce una chiamata al modello per lo strumento e un passaggio
per la risposta finale: **5 POST non equivalgono a 5 inferenze upstream**.
La stima considera 6 passaggi modello e fino a 21500 token output complessivi;
l'input reinviato nel loop/tool schema e i risultati di ricerca aggiungono consumo.
I limiti dell'API ospitata non sono una certificazione del conteggio interno effettivo.

[Exa auto](https://openrouter.ai/docs/guides/features/server-tools/web-search):
USD **0.007** per ricerca fino a 10 risultati, anche chiedendone solo 3.
Esempio di stima senza cache: 40000 input aggregati × 0.09/M +
21500 output × 0.18/M + 0.007 = **USD 0.01447**.
Scenario 200000 input aggregati con stesso output = **USD 0.02887**.
Sono scenari espliciti, non token misurati o limiti garantiti; possibile consumo
diverso, costo ignoto su timeout, tariffe/commissioni account e overhead hosted.

Proposta da confermare: **USD 0.10** per il singolo smoke, con una chiave dedicata
limitata nell'account. AFOS applica i conteggi sopra, NON un tetto monetario aggregato.
Il cap tariffario USD 1/M non garantisce il budget USD 0.10.
Controllare limiti/credito account e assenza di preset/plugin/BYOK forzati.
Nessun addebito è autorizzato dal solo salvataggio della chiave.

## Attivazione, solo dopo conferma

Il launcher di preparazione è già avviato. Dopo inserimento della chiave e conferma
esplicita del budget, il comando seguente abilita il solo smoke:

```powershell
Set-Location 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0'
& .\scripts\openrouter-local.ps1 -Action RestartApi -EnableLive
& .\scripts\openrouter-local.ps1 -Action Status
```

Questo riavvia soltanto l'API del worktree, legge la chiave e attiva Exa.
Non invia richieste da solo: l'esecuzione avviene poi dalla UI.
Il marker esclusivo `artifacts/openrouter-smoke/live-started` impedisce di riavviare
un altro processo live azzerando il budget. Non rimuoverlo automaticamente.
Un avvio live fallito richiede ricognizione e nuovo accordo, non retry cieco.

Nella UI, una sola nuova conversazione, tre invii:

1. Attività Conversazione: «Sto provando AFOS con dati sintetici. Quali informazioni
   servono per cercare opportunità? Non inventare dati aziendali o bandi.»
2. Attività Cerca bandi e opportunità: «Cerco bandi per un'azienda sintetica».
   Atteso NEEDS_INFORMATION; fermarsi se il risultato devia dal percorso.
3. «Impresa sintetica manifatturiera, piccola impresa con 12 addetti, sede
   dell'investimento a Torino, Piemonte. Investimento: software gestionale ERP e
   formazione. Preventivo sintetico di 40000 EUR; avvio previsto gennaio 2027.
   Cerca opportunità aperte o aperture ufficialmente annunciate; non certificare
   ammissibilità e distingui fatti, inferenze e informazioni non verificate.»

Verificare fonti, URL finale/data/estratti, corrispondenza letterale citazioni,
stati temporali e limiti. Non confondere snippet provider con documenti letti.
UNKNOWN/PARTIAL/errore restano risultati riconoscibili; non rilanciare per migliorarli.
Ricaricare e riaprire dal progetto: stesso report e nessuna nuova chiamata provider
o fonte. Confrontare conteggio openrouter_call prima/dopo reload; costo assente = ignoto.
Verificare anche consumption account, senza mostrare chiavi. Stop al primo fallimento,
richiesta di altri dati o esaurimento budget. Niente altri invii/retry in questo smoke.

## Arresto e ripresa

```powershell
& .\scripts\openrouter-local.ps1 -Action Stop
```

Arresta solo processi del worktree riconosciuti e il cluster 55439.
Nessuna cancellazione di DB, segreti, branch o worktree.
Per riprendere la preparazione dopo Stop, avviare il cluster esistente e poi Start:

```powershell
$pgData = Join-Path (Get-Location).Path 'artifacts/openrouter-smoke/data'
& 'C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe' -D $pgData -l (Join-Path (Split-Path $pgData) 'postgres.log') -o '-h 127.0.0.1 -p 55439' -w start
& .\scripts\openrouter-local.ps1 -Action Start
```

Non ripetere initdb/bootstrap sul database esistente. Le CLI restano disponibili
tramite .venv/Scripts/python.exe scripts/openrouter_local_api.py migrate|bootstrap
--config seguito dal percorso esterno. Start non attiva il live anche con chiave salvata.
Nessun merge, deploy, intervento VPS o modifica alla PR #70.
