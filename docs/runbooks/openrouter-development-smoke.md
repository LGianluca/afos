# OpenRouter v0 — unico runbook Windows/PowerShell

Stato: preparazione e verifica offline. **Nessuna chiamata live eseguita o autorizzata
da questa consegna.** Prima configureremo insieme ambiente e budget della discovery.
Worktree: `C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0`.
Il worktree opportunity e il suo checkpoint post-merge restano conservati.

## 1. Prerequisito bloccante: disponibilità del modello esatto

Solo `deepseek/deepseek-v4-flash:free`. La
[fotografia del catalogo](../../evaluation/openrouter/v0/catalog-observation.json)
registra zero offerte nel catalogo e zero endpoint per questa variante.
Generazione, tools, JSON, context e output limit live non sono confermati.
Non sostituire con un'altra versione o con la variante a pagamento.

Prima dello smoke, verificare nuovamente solo metadata pubblici (nessuna chiave/inferenza):

```powershell
$modelId = 'deepseek/deepseek-v4-flash:free'
$catalog = Invoke-RestMethod 'https://openrouter.ai/api/v1/models'
$entry = @($catalog.data | Where-Object { $_.id -eq $modelId })
$endpoint = Invoke-RestMethod "https://openrouter.ai/api/v1/models/$modelId/endpoints"
[pscustomobject]@{ Model=$modelId; CatalogMatches=$entry.Count; Endpoints=@($endpoint.data.endpoints).Count }
```

Se non esistono endpoint, fermare la prova live; la preparazione locale può proseguire.
Se tornano disponibili, controllare i supported_parameters degli endpoint gratuiti:
generazione, response_format e, per la discovery, tools/tool_choice.
JSON object è distinto da JSON Schema vincolante: default `json_object` con verifica
AFOS; `json_schema` solo dopo conferma esplicita della capacità. Nessun fallback.
[Contratti e limiti](../architecture/adr-openrouter-provider-v0.md).

## 2. Preparazione locale, senza chiamate LLM

Prerequisiti: Git, Python 3.13, Node 22/npm, PostgreSQL 17 locale (CI usa 16.14).
Non serve Docker, un registry, storage o un Rule Pack. Non usare database cliente.
I comandi seguenti creano uno stack nativo su loopback, senza servizi Windows/VPS.

```powershell
Set-Location 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0'
$repo = (Get-Location).Path
py -3.13 --version
node --version
# Fermarsi se Node non è 22. Non cambiare il Node degli altri progetti.
if (-not (Test-Path '.venv/Scripts/python.exe')) { py -3.13 -m venv .venv }
$python = Join-Path $repo '.venv/Scripts/python.exe'
& $python -m pip install -e 'apps/api[dev]'
Push-Location apps/web
npm.cmd ci --include=dev
Pop-Location
```

Non è necessaria Activate.ps1. I comandi usano il Python esplicito di questo worktree.
L'esempio `infra/config/openrouter.env.example` elenca le variabili, non viene caricato
automaticamente da PowerShell o dalla factory. Non copiarvi credenziali reali.

Database sintetico dello smoke su porta 55439, distinto dal DB test 55438:

```powershell
$pgBin = 'C:\Program Files\PostgreSQL\17\bin'
$pgData = Join-Path $repo 'artifacts/openrouter-smoke/data'
$pgLog = Join-Path $repo 'artifacts/openrouter-smoke/postgres.log'
# Prima esecuzione: directory e porta devono essere libere.
if (Test-Path $pgData) { throw 'Cluster già presente: verificarlo prima di riutilizzarlo.' }
if (Get-NetTCPConnection -LocalPort 55439 -ErrorAction SilentlyContinue) { throw 'Porta occupata.' }
New-Item -ItemType Directory -Path (Split-Path $pgData) -Force | Out-Null
& "$pgBin/initdb.exe" -D $pgData -U afos_openrouter_dev -A trust --encoding=UTF8 --locale=C
if ($LASTEXITCODE -ne 0) { throw 'initdb fallito' }
& "$pgBin/pg_ctl.exe" -D $pgData -l $pgLog -o '-h 127.0.0.1 -p 55439' -w start
if ($LASTEXITCODE -ne 0) { throw 'Avvio PostgreSQL fallito' }
& "$pgBin/createdb.exe" -h 127.0.0.1 -p 55439 -U afos_openrouter_dev afos_openrouter_dev
if ($LASTEXITCODE -ne 0) { throw 'Creazione DB fallita' }
```

Trust è limitato a questo cluster locale con dati sintetici. Per una ripresa non
rieseguire initdb/createdb: verificare `pg_ctl -D $pgData status`, percorso, porta e
database; avviare solo il cluster già riconosciuto. Non cancellare o spostare dati.

## 3. Configurazione esterna, migration e bootstrap

Nel terminale API configurare solo i valori non segreti qui sotto.
La chiave OpenRouter è dedicata; `OPENAI_API_KEY` non viene usata come fallback.
I percorsi registry devono essere assenti, non stringhe vuote.

```powershell
$env:AFOS_ENV = 'local'
$env:AFOS_RUNTIME_PROFILE = 'research'
$env:AFOS_SESSION_COOKIE_SECURE = 'false'
$env:AFOS_DATABASE_URL = 'postgresql+psycopg://afos_openrouter_dev@127.0.0.1:55439/afos_openrouter_dev'
$env:AFOS_EXPECTED_ALEMBIC_REVISION = '20260907_0011'
$env:AFOS_LLM_PROVIDER = 'openrouter'
$env:AFOS_LLM_MODEL = 'deepseek/deepseek-v4-flash:free'
$env:AFOS_RESEARCH_PROVIDER = 'openrouter'
$env:AFOS_RESEARCH_MODEL = 'deepseek/deepseek-v4-flash:free'
$env:AFOS_OPENROUTER_STRUCTURED_OUTPUT = 'json_object'
$env:AFOS_OPENROUTER_WEB_SEARCH = 'disabled'
$env:AFOS_RESEARCH_TOOL_CALLS = '1'
$env:AFOS_RESEARCH_RESULTS = '3'
$env:AFOS_RESEARCH_SOURCES = '3'
$env:AFOS_RESEARCH_TIMEOUT_SECONDS = '45'
$env:AFOS_RESEARCH_SOURCE_SECONDS = '8'
$env:AFOS_LLM_MAX_OUTPUT_TOKENS = '1500'
Remove-Item Env:\AFOS_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
Remove-Item Env:\AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH -ErrorAction SilentlyContinue
```

Gli altri limiti di ricerca restano quelli della #73: 5 MB/fonte, 20 pagine PDF,
60000 caratteri complessivi. Origini/host locali 8000/3000 sono già consentiti.
In alternativa al database URL diretto, usare `AFOS_DATABASE_URL_FILE` verso un file
esterno protetto, lasciando assente AFOS_DATABASE_URL; non impostare entrambi.

Creare tramite gestore di segreti un file password fuori Git, leggibile solo
dall'operatore, ad esempio `%LOCALAPPDATA%\AFOS\openrouter-dev\bootstrap-password.txt`.
Non stamparlo, non inserirlo in comandi/chat o screenshot. Bootstrap solo sul DB nuovo:

```powershell
$env:AFOS_BOOTSTRAP_ADMIN_EMAIL = 'afos-smoke@example.com'
$env:AFOS_BOOTSTRAP_ADMIN_DISPLAY_NAME = 'Operatore sintetico'
$env:AFOS_BOOTSTRAP_ORGANIZATION_NAME = 'Impresa sintetica OpenRouter'
$env:AFOS_BOOTSTRAP_WORKSPACE_NAME = 'Ricerca sintetica'
$env:AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE = Join-Path $env:LOCALAPPDATA 'AFOS/openrouter-dev/bootstrap-password.txt'
Set-Location (Join-Path $repo 'apps/api')
& $python -m app.cli.migrate
if ($LASTEXITCODE -ne 0) { throw 'Migrazione fallita' }
& $python -m app.cli.bootstrap_tenant
if ($LASTEXITCODE -ne 0) { throw 'Bootstrap fallito' }
```

Il bootstrap restituisce solo ID/stato; non inserisce sessioni manuali. Email .test
è rifiutata: usare l'esempio example.com. Password digitata poi solo nel login UI.

## 4. Chiave e discovery: soltanto dopo accordo, non eseguire ora

Verificare disponibilità del modello, permessi chiave, limiti account e assenza di
plugin/preset account forzati che introducano costi, routing o modelli aggiuntivi.
Usare configurazione dedicata senza BYOK o plugin predefiniti imposti.
AFOS disabilita web/healing/file-parser nelle richieste, ma non può annullare una
policy amministrativa non sovrascrivibile. Non attivare strumenti a pagamento per
il solo fatto che l'inferenza usa :free.

Iniettare `OPENROUTER_API_KEY` nel solo processo API dal gestore di segreti.
Non esiste un loader `OPENROUTER_API_KEY_FILE`. Se si usa input interattivo dopo accordo:

```powershell
$keyInput = Read-Host 'Chiave OpenRouter dedicata (input nascosto)' -AsSecureString
try { $env:OPENROUTER_API_KEY = [System.Net.NetworkCredential]::new('', $keyInput).Password }
finally { $keyInput.Dispose() }
# SOLO dopo approvazione separata del budget discovery:
# $env:AFOS_OPENROUTER_WEB_SEARCH = 'exa'
```

Con web disabled la chat può funzionare, ma la ricerca esterna è indisponibile e
i report salvati sono consultabili. Una prova su fonti fisse sarebbe solo analisi,
non una discovery live verificata; questa consegna non introduce tale scorciatoia.

Budget proposto per il percorso completo: **5 POST Chat Completions, fino a 1 ricerca
Exa, 3 fonti AFOS, zero retry**. I POST sono chat (1), chiarimento profilo (1),
profilo/discovery/confronto della ricerca (3); il loop hosted è distinto dai POST.
Ogni chiamata chat richiede max_tokens=1500, ogni fase ricerca 6000. Il limite
monetario complessivo va concordato e applicato anche alla chiave/account.

La [tariffa Exa auto documentata](https://openrouter.ai/docs/guides/features/server-tools/web-search)
è USD 0.007 per ricerca fino a 10 risultati: stima dello smoke discovery USD 0.007,
non un costo misurato o una promessa di gratuità totale. Le fonti AFOS possono
comportare fino a 12 GET HTTPS con redirect e 15 MB; non è scraping di motori.
Se un turno fallisce o richiede altri dati, fermarsi: altri invii/retry necessitano
nuovo budget. Nessun retry automatico applicativo/SDK e nessun fallback a pagamento.

## 5. Avvio e percorso nella UI

L'avvio locale non genera da solo chiamate provider. Da apps/api, ambiente configurato:

```powershell
& $python -m uvicorn app.main:create_configured_app --factory --host 127.0.0.1 --port 8000 --log-config ../../infra/config/openrouter-logging.json
```

In un terminale web separato (Node 22), senza chiave o credenziali API:

```powershell
Set-Location 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\apps\web'
$env:AFOS_API_BASE_URL = 'http://127.0.0.1:8000'
npm.cmd start
```

Aprire http://localhost:3000/landing e usare il normale login con l'utenza sintetica.
Non estrarre cookie/token, attivare HAR o copiare credenziali. Dopo accordo live:

1. Nuova conversazione, attività Conversazione: «Sto provando AFOS con dati sintetici.
   Quali informazioni devo raccogliere per una ricerca? Non inventare dati o bandi.»
2. Passare a Cerca bandi e opportunità e inviare «Cerco bandi per un'azienda sintetica».
   Atteso NEEDS_INFORMATION persistito senza discovery.
3. Inviare il profilo completo:
   «Impresa sintetica manifatturiera, piccola impresa con 12 addetti, sede
   dell'investimento a Torino, Piemonte. Investimento: software gestionale ERP e
   formazione. Preventivo sintetico di 40000 EUR; avvio previsto gennaio 2027.
   Cerca opportunità aperte o aperture ufficialmente annunciate; non certificare
   ammissibilità e distingui dati mancanti e inferenze.»
4. Verificare stato, report, fonti e limiti. Le piste provider non sono documenti letti:
   controllare URL finale, data, estratto/pagina e corrispondenza letterale delle citazioni.
   HTML/PDF solo se presenti nei tre risultati: annotare formati non coperti senza
   rilanci. UNKNOWN/PARTIAL e fallimenti devono restare riconoscibili.
5. Ricaricare, tornare al progetto e riaprire: stessi turni/report, nessun nuovo POST
   provider o recupero fonti. Login/letture HTTP locali non sono rigenerazione.
6. Logout. Nessun esito deterministico deve essere inventato senza Rule Pack.

## 6. Misure senza segreti

La configurazione log mostra righe `openrouter_call` con JSON di soli metadata:
requested_model/model, upstream_provider, request_id, durata, token e cost_usd.
Non attivare debug HTTP/SDK, SQL echo o dump environment. Salvare eventualmente solo
queste righe in artifacts (ignorato da Git), senza screenshot di credenziali.

Il tentativo conserva provider_audit privato e il request ID; per la ricerca
provider_audit.calls contiene le fasi. Confrontare il numero di richieste prima/dopo
reload: deve restare invariato. Una risposta senza usage/costo registra null:
riportare «sconosciuto», non zero. Sommare cost_usd solo per chiamate con costo
conosciuto, senza convertire in float; se una manca, il totale effettivo è incompleto.
Confrontare poi con il consumo account OpenRouter, senza esportare chiavi.
transport_status nel log misura protocollo e contenuto HTTP, non la validazione del report;
 stato finale del turno/report prova persistenza.
Un timeout può non restituire costo finale anche se il provider ha lavorato.

Registrare SHA, data UTC, ID sintetici e stati, conteggi prima/dopo, durata e limiti
di copertura. Le evidenze offline non certificano qualità semantica o latenza live.

## 7. Arresto

Ctrl+C nei terminali web e API. Nel terminale API, poi:

```powershell
Remove-Item Env:\OPENROUTER_API_KEY -ErrorAction SilentlyContinue
Set-Location $repo
& "$pgBin/pg_ctl.exe" -D $pgData -m fast -w stop
```

Verificare il percorso $pgData dello smoke prima dello stop; non arrestare servizi
PostgreSQL generici o cluster degli altri worktree. Non eliminare database, file,
branch o segreti automaticamente. Nessun deploy o intervento VPS.
