# Development harness v0

Entrypoint dalla root, Windows/PowerShell e Linux: `python scripts/dev.py`.
Usa il Python attivo (3.13), percorsi relativi alla posizione dello script e
subprocess senza shell. Nessuna nuova dipendenza. Installare le dev dependency
con `python -m pip install -e "apps/api[dev]"`; per il web, Node 22 e
`npm ci --include=dev` da `apps/web`.

```text
python scripts/dev.py status
python scripts/dev.py test-domain identity projects boundaries --dry-run
python scripts/dev.py test-domain rules piemonte
python scripts/dev.py test-full
python scripts/dev.py pr-ready --scope harness docs
python scripts/dev.py pr-ready --scope api web --dry-run
python -m unittest discover -s scripts -p "test_*.py"
```

`status` mostra branch, HEAD, nomi/stato dei file modificati e riferimenti locali
(inclusi remote-tracking refs e tag, che possono essere obsoleti). Nessun fetch.
Non legge environment file, stampa URL remoti o valori dell'ambiente.

`test-domain` stampa tutti i file selezionati e lancia pytest dalla directory API
con `-p no:cacheprovider`. Accetta più domini, ordina e deduplica i file. Domini
sconosciuti, argomenti mancanti e pattern senza file sono errori (exit 2).
`test-full` seleziona l'intera directory API `tests`, senza esclusioni aggiuntive.
`--dry-run` stampa il piano senza avviare subprocess, nemmeno la collection pytest.
I codici di fallimento vengono propagati e fermano i comandi successivi; eseguibile
mancante: 127, errore di avvio: 126, interruzione: 130 (segnali POSIX: 128 + segnale).
L'output dei comandi figli resta visibile: non aggiungere log contenenti segreti.

`pr-ready` richiede uno o più scope: sempre `git diff --check` per working tree e
index; `harness` aggiunge Ruff su `scripts` con la configurazione API; `api` Ruff
sull'API; `web` il typecheck esistente; `docs` solo controllo diff. Non determina
automaticamente lo scope e non esegue build, suite API o test web. Il riepilogo
ricorda i gate CI, senza dichiararli superati. Non esiste un lint web obbligatorio
nella CI di base: questo harness non ne aggiunge uno implicitamente.

## Domini e boundary

La mappa autoritativa è `DOMAINS` in `scripts/dev.py`: pattern espliciti sui file
realmente presenti, non un'analisi completa delle dipendenze. I prefissi sotto
sono relativi a `apps/api/tests/test_`; consultare il dry-run per i file esatti.
Il test del harness controlla che l'unione copra tutti i file API attuali, senza
importarli. Quando si aggiungono test, aggiornare la mappa se necessario.

| Dominio | Famiglie selezionate |
| --- | --- |
| rules | `rule_*` (engine, aggregazione, pack, candidate, runner) |
| editorial | `editorial_*` |
| publication | `approval*`, `publication*`, `release*` (inclusi registry) |
| evaluation | `runtime_evaluation*`, `governed_evaluation*`, `pre_eligibility*`, `case_intake*`, `registry_backed_pre_eligibility` |
| piemonte | `piemonte*` |
| iperammortamento | `iperammortamento*` |
| identity | `authentication*`, `user_authentication*`, `tenancy*` |
| projects | `project*` |
| conversations | `conversation*` (HTTP, persistenza PostgreSQL, concorrenza) |
| intake | `intake*` |
| runtime | factory, database, deployment, container, health/readiness, bootstrap registry, PR67, operational smoke |
| boundaries | API contracts/errors/isolation, versioned API, persistence boundary, golden hashes, warning preflight |

Aggiungere esplicitamente `boundaries` quando cambiano contratti HTTP, errori,
autorizzazione, persistenza, serializzazione/hash o modelli condivisi. Inoltre:

- Auth/tenancy: `identity` più i domini consumer modificati (`projects`, `intake`,
  `evaluation`), per verificare l'isolamento lungo i flussi.
- Schema DB, migrazioni o composition root: `runtime` più i domini di persistenza
  interessati; PostgreSQL necessario per il relativo gate.
- Engine/modelli/hash/registry: `rules publication evaluation` e i pack coinvolti
  (`piemonte`, `iperammortamento`); editorial quando cambiano interpretazioni.
- BFF/contratti browser: domini API coinvolti e i comandi web typecheck, build,
  test:bff e test:mutations da `apps/web`.

Queste indicazioni sono un minimo da adattare al diff; nessun dominio certifica
da solo la correttezza di un boundary trasversale.

## Policy di verifica e audit iniziale

Test mirati a fine blocco; ripetere solo in presenza di cambiamenti, fallimenti o
incertezze nuove. Al gate PR, CI completa una volta sull'HEAD finale; evitare di
duplicarla localmente. Nessun merge/deploy/VPS implicito. Done richiede diff
revisionato, documentazione, test pertinenti e CI verde; esplicitare gate e skip.

Audit della base `eae49c97e9d2a2cf4a5d3bc0e6a45319be313750` (PR #68):
pytest usa `apps/api/pyproject.toml`, `testpaths = ["tests"]`, `pythonpath = ["."]`;
conftest filtra warning Starlette specifici. Esiste già uno script API per gli
snapshot OpenAPI, mentre non esisteva un entrypoint di sviluppo comune.

Non risultano provider/chiamate LLM o credenziali LLM necessarie alla suite
ordinaria. Test HTTP API con TestClient, smoke con `_request`/HTTPConnection
sostituiti, storage con fake/iniezione e fonti normative da fixture locali.
I test web mutations sostituiscono fetch; BFF avvia Next dev e server HTTP su
loopback con porte effimere. Richiede Node 22, dipendenze dev installate e porte
loopback disponibili; non richiede API reale, build preventiva o credenziali.
In CI i test BFF vengono dopo build per non concorrere sulla directory `.next`.

I test PostgreSQL usano `AFOS_TEST_DATABASE_URL` e vengono saltati se assente:
un risultato locale con skip non prova il gate database. Esiste anche un test
opzionale con `AFOS_TEST_AUTHORITATIVE_REGISTRY_ROOT`, non configurato dalla CI.
La rete **non è bloccata globalmente**: alcuni test patchano socket, ma non c'è
un blocco egress di suite. Download dipendenze sono separati dall'esecuzione test.
Nuovi test ordinari devono usare fake/fixture per servizi esterni. Eventuali test
provider live richiederanno selezione esplicita fuori da `apps/api/tests` e dalla
CI ordinaria; questa PR non introduce provider né test live fittizi.

## Misure CI

La precedente durata dello step pytest era 26m37s, senza durate individuali:
non consente diagnosi sulle cause. La stessa invocazione CI conserva PostgreSQL,
`testpaths` e `-p no:cacheprovider`, aggiungendo `--durations=30` e JUnit.
L'artifact `api-pytest-junit` contiene `pytest.xml` anche se pytest fallisce;
se pytest non parte o non produce il file, upload segnala l'assenza.

Usare i log per le fasi call/setup/teardown e il JUnit per tempi per testcase
(normalmente inclusivi delle tre fasi). Calcolare il peso di ciascun testcase
sulla somma dei tempi testcase; distinguerlo dal tempo della suite JUnit e dal
tempo dello step, che includono overhead differenti. Confrontare esiti e skip.
Solo dopo queste misure proporre ottimizzazioni in una PR successiva, senza
parallelizzazione, cache fixture o riduzioni di copertura preventive.

## Conversation LLM Slice v0

Il dominio `conversations` include provider offline, HTTP turni e accettazione
PostgreSQL della generazione (`test_conversation*`); la mappa non richiede nuovi
pattern. Aggiungere `identity projects runtime boundaries` per le modifiche di
questa slice. Nessun test ordinario invoca OpenAI. Lo smoke live esplicito ? in
`apps/api/scripts/conversation_llm_smoke.py`, fuori da pytest e dalla CI.

Nuovo controllo browser: da `apps/web`, dopo build e installazione Chromium per
Playwright, `npm run test:conversations`. Usa backend sintetico e salva schermate
in `artifacts/conversation-ui`. Eseguirlo dopo BFF/build, senza concorrere su `.next`.
Le dipendenze browser sono solo dev; il gate web CI conserva anche queste schermate.

## Opportunity Research v0

Gli stessi domini coprono ricerca, fonti e persistenza: `conversations identity projects
runtime boundaries`. Le nuove fixture sintetiche versionate sono in
`evaluation/opportunity-research/v0`. I test SDK usano HTTP simulato; nessuna chiamata
LLM/discovery/fonte esterna nella suite. Il processo PDF viene verificato anche con
limiti reali di memoria. PostgreSQL verifica ricerca senza registry, report atomico,
accessi, revoca/scadenza, riapertura e retry. Playwright include profilo incompleto,
report parziale, citazioni e riapertura senza generazione.

Per Windows, se il Python sandbox e quello autorizzato usano utenti diversi,
assegnare a PYTEST_ADDOPTS una `--basetemp` dedicata sotto artifacts del worktree;
non riutilizzare directory temporanee di proprietà di un altro utente.
Il [runbook ricerca](../runbooks/opportunity-research-development-smoke.md) è il gate
live separato. Nessuna full suite locale duplicata; CI completa sull'HEAD candidato.
