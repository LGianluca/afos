# Smoke Conversation LLM in sviluppo isolato

Stato: **implementazione e test offline completati; smoke live pendente**.
Nessuna validazione alpha LLM sul VPS. Questa procedura non autorizza deploy.

1. Usare un database PostgreSQL e un ambiente API/web di sviluppo dedicati,
   senza dati cliente, separati da produzione. Applicare Alembic fino a
   `20260907_0010` (include la slice ricerca). Seguire il setup locale del README e di `infra/.env.example`:
   i file di segreti devono stare fuori Git. Creare l'utente sintetico e il suo
   tenant con il bootstrap amministrativo esistente; non inserire sessioni nel DB.
2. Iniettare solo nel processo API `AFOS_LLM_PROVIDER=openai`, `AFOS_LLM_MODEL`
   e `OPENAI_API_KEY` tramite configurazione esterna sicura. La scelta del modello
   resta rimandata: deve essere compatibile con il contratto Responses usato.
   Senza configurazione fermare solo l'esecuzione live, non il lavoro successivo.
   Mantenere i limiti di default e predisporre un budget API minimo controllato.
3. Avviare API con `python -m uvicorn app.main:create_configured_app --factory`
   da `apps/api`; avviare il web di sviluppo con `npm start` da `apps/web`, configurando
   il BFF verso l'API locale come nel setup esistente. Per HTTP esclusivamente
   locale impostare `AFOS_SESSION_COOKIE_SECURE=false`; usare origini coerenti.
4. Aprire l'interfaccia in un profilo browser dedicato ed effettuare il normale
   login con l'account sintetico. La UI/BFF usa `/v1/auth/login` e riceve il cookie
   HttpOnly `afos_session`. Digitare le credenziali solo nel modulo di login:
   non copiarle in chat, shell, screenshot o log; non estrarre il cookie.
5. Da Nuova conversazione inviare: «Impresa sintetica piemontese: sto valutando
   un investimento digitale. Quali informazioni devo raccogliere? Non valutare
   l'ammissibilità e non inventare opportunità o fonti aggiornate.» Attendere la
   risposta. Verificare un solo messaggio user e uno assistant, turno riuscito,
   nessuna dichiarazione di verifica deterministica. Annotare solo ID e stato.
6. Ricaricare, tornare al progetto, riaprire la conversazione e controllare che
   entrambi i messaggi restino presenti e non parta una nuova generazione.
   In caso di errore conservare il codice statico e provare un solo retry esplicito
   sullo stesso turno, senza reinviare il messaggio. Un errore non vale come smoke
   riuscito; riportare l'esito effettivo, non la sola raggiungibilità del provider.
7. Registrare SHA, data UTC, ambiente locale, modello configurato (senza chiave),
   ID conversazione/turno e risultato di invio/riapertura. Logout al termine.
   Conservare i record sintetici secondo la policy dell'ambiente di prova.

Non attivare SDK debug, SQL echo, HAR, registrazioni di rete o dump dell'ambiente.
Il percorso browser copre autenticazione, BFF e persistenza senza gestione manuale
di token. Lo script `apps/api/scripts/conversation_llm_smoke.py` rimane un helper
API separato per harness che dispongano già di una sessione ottenuta dal normale
login e custodita in memoria/ambiente: non è necessario per questa procedura.
I mock SDK/HTTP, PostgreSQL e Playwright sintetico non sono integrazione provider live.


## Comandi di preparazione e prerequisiti effettivi

Installare le dipendenze come nella guida harness (Python 3.13, Node 22).
Nel terminale API, configurato con variabili esterne, da `apps/api`:

```powershell
python -m app.cli.migrate
python -m app.cli.bootstrap_tenant
python -m uvicorn app.main:create_configured_app --factory
```

La migrazione richiede `AFOS_DATABASE_URL_FILE` (o URL iniettato dal gestore sicuro)
e `AFOS_EXPECTED_ALEMBIC_REVISION=20260907_0010`.
Il bootstrap richiede `AFOS_BOOTSTRAP_ADMIN_EMAIL`, `AFOS_BOOTSTRAP_ADMIN_DISPLAY_NAME`,
`AFOS_BOOTSTRAP_ADMIN_PASSWORD_FILE`, `AFOS_BOOTSTRAP_ORGANIZATION_NAME`,
`AFOS_BOOTSTRAP_WORKSPACE_NAME`. Usare un file password esterno protetto e un account
sintetico; il bootstrap stampa solo ID/stato e non crea una sessione di login.

Nel profilo predefinito governed la factory richiede un registry locale valido tramite
`AFOS_RULE_PACK_RELEASE_REGISTRY_PATH` oppure
`AFOS_GOVERNED_RULE_PACK_RELEASE_REGISTRY_PATH`, come nel README.
Usare gli artifact di sviluppo della baseline in sola lettura, senza dati cliente;
non fabbricare un registry per aggirare il controllo. Questo è un prerequisito
dell'avvio attuale, non una valutazione normativa dello smoke chat. La rimozione
della dipendenza per la ricerca senza Rule Pack è implementata con
`AFOS_RUNTIME_PROFILE=research`: vedere il [runbook ricerca](opportunity-research-development-smoke.md).

In un terminale separato da `apps/web`:

```powershell
$env:AFOS_API_BASE_URL = "http://127.0.0.1:8000"
npm start
```

`npm start` esegue Next in sviluppo. Per la variante con build di produzione
locale usare `npm run build` e `npm run start:prod`.
Aprire `http://localhost:3000/landing` e usare il normale modulo di login.
Non eseguire comandi che stampino il contenuto dei file di segreti o l'ambiente.
