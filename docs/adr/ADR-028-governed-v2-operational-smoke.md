# ADR-028: Governed v2 Operational Smoke

## Stato

Accepted.

## Contesto

Il bootstrap governed v2-only introdotto da ADR-027 è stato collaudato manualmente,
ma manca un controllo operativo ufficiale, ripetibile e fail-closed. Il controllo
deve attraversare i boundary produttivi del Rule Pack, della preparazione caso e
dell'API senza avviare il server, leggere il registry o generare artifact.

## Decisione

La CLI `app.governed_v2_operational_smoke_cli` riceve nove parametri obbligatori e
senza default: pack root assoluto, base URL, tre identità del caso, data `as-of`,
timestamp e identità di preparazione, timeout. Valida prima tutti gli argomenti e
solo dopo attraversa filesystem e HTTP boundary.

La CLI è generica: identità e versione di misura e pack derivano dal risultato di
`validate_draft_rule_pack()`. Il caso è preparato da
`prepare_pre_eligibility_case()` con facts e documenti vuoti. La preparazione deve
essere `READY`; il numero effettivo dei fact path mancanti è riportato nell'esito e
non è vincolato a uno specifico Rule Pack.

Il server è avviato e arrestato dall'operatore. La CLI non usa subprocess, registry,
environment, clock, random, database o servizi remoti. Esegue, senza retry, quattro
richieste nell'ordine seguente:

1. `GET /health`;
2. `POST /v1/pre-eligibility/dossiers` con payload minimo controllato;
3. `POST /v2/pre-eligibility/dossiers` con snapshot intenzionalmente incompleto;
4. `POST /v2/pre-eligibility/dossiers` con request governed valida.

Il successo richiede health 200, v1 non configurata con 503
`SERVICE_UNAVAILABLE`, validazione v2 con 400 `INVALID_REQUEST`, quindi outcome v2
200 `COMPLETED` con assurance minima e dossier `HUMAN_CONFIRMED`. Resolution,
evaluation, dossier, Markdown, binding e hash sono rivalidati tramite modelli,
validator, renderer e funzioni produttive. Il campo hash dossier resta
`pre_eligibility_dossier_sha256`.

## Policy URL e trasporto

La prima versione accetta soltanto origin canoniche `http://127.0.0.1:PORT` e
`http://[::1]:PORT`, con porta esplicita. Rifiuta hostname, DNS, host remoti, HTTPS,
credenziali, path, query, fragment, percent encoding, whitespace e sintassi
ambigue. Non segue redirect.

Il trasporto usa `http.client`, timeout esplicito da 1 a 30 secondi e limiti di 1
MiB per request e response. Content type e content length sono verificati; la
lettura resta bounded anche senza content length. Il JSON è UTF-8 strict, senza
BOM, duplicate key, costanti non finite, trailing content o root non-object, con
limiti espliciti di profondità e node count. La connessione viene sempre chiusa.

## Output ed exit code

Il successo produce una sola riga testuale deterministica, costruita integralmente
prima di un'unica scrittura su stdout e limitata a 512 byte. Non è un artifact
governance e non possiede un hash contract. Una failure lascia stdout vuoto e
produce una sola reason label statica e sanitizzata su stderr.

Gli exit code sono:

- `0`: smoke completato;
- `1`: failure locale, di input, trasporto, timeout, parsing, sicurezza, output o
  interna;
- `2`: server raggiunto ma comportamento AFOS non conforme allo smoke contract.

La CLI non scrive file e non produce artifact parziali.

## Limiti di fiducia

Lo smoke dimostra la coerenza operativa di un processo locale già configurato e
del Rule Pack fornito. Non dimostra sicurezza di rete, disponibilità remota,
correttezza del deployment, autenticazione, proprietà del registry o adeguatezza
del dossier per rilascio esterno. La revisione umana resta obbligatoria.

## Alternative scartate

- Avvio autonomo di Uvicorn: confonde lifecycle del server e responsabilità della
  verifica, richiedendo subprocess e cleanup implicito.
- Lettura diretta del registry: duplica il bootstrap server-controlled e amplia il
  perimetro di fiducia della CLI.
- Report JSON persistibile: rischia di essere interpretato come nuovo artifact
  governance senza necessità.
- Client HTTP aggiuntivo: introdurrebbe dependency drift evitabile.
- HTTPS remoto nella prima versione: richiede un contratto separato per CA, hostname,
  autenticazione, destinazioni consentite e trattamento dei dati.

## Compatibilità futura

Uno smoke HTTPS remoto potrà essere aggiunto soltanto con un nuovo contratto
esplicito. Non sarà ottenuto allargando silenziosamente la policy loopback di questa
CLI.
