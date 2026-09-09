# Discovery: compatibilità verificata l'8 settembre 2026

Base 9f90c6e08f013beb2b9462d0ac465aeccb7331b2, worktree
`artifacts/pr74-provider-diagnostics`, branch `docs/pr74-close-20260907`.
Fetch eseguito senza merge: HEAD e origin/feat/openrouter-provider-v0 identici
all'ingresso, working tree pulito. Il branch locale non ha upstream configurato;
il riferimento remoto della PR #74 è feat/openrouter-provider-v0.

## Evidenze e limite storico

Il secondo tentativo ricerca 1d5c7172-7e26-4958-bde0-b3898cb7a765 aveva superato
profilo v0.2 e provenienza. Discovery HTTP 404 in 83 ms, fonti/report non raggiunti.
[Audit e limiti della diagnosi precedente](openrouter-second-research-failure.md)
restano validi. Non è disponibile il corpo storico, né il request ID discovery.
Il profilo live non fu conservato: non ricostruita come identica la richiesta
integrale da 1509 byte. I campi di protocollo sono verificati nel costruttore
OpenRouterClient.complete e nel wire offline, con input sintetici.

## Confronto con fonti ufficiali correnti

| Elemento | Codice prima della correzione | Riscontro |
| --- | --- | --- |
| HTTP | POST https://openrouter.ai/api/v1/chat/completions, stream=false | Endpoint documentato per server tools; HTTPX stream legge il corpo, non abilita SSE |
| Tool | tools[].type=openrouter:web_search | Identificativo documentato |
| Exa | engine=exa, mode=auto, max_uses=1, max_results=max_total_results=3, max_characters=1600 | Parametri documentati; non richiedono una chiave Exa client |
| Budget tool | max_tool_calls=1 | Limite complessivo del loop, separato dal singolo POST |
| Routing | only=[streamlake/fp8], allow_fallbacks=false, require_parameters=true | Conservato; i parametri non supportati possono escludere endpoint |
| Tool choice | required | **Incompatibile col catalogo StreamLake: required=false, auto=true** |
| Modello | deepseek/deepseek-v4-flash | Catalogo: DeepSeek V4 Flash 0423, endpoint deepseek-v4-flash-20260423 |
| Altri limiti | reasoning disabilitato, 4000 token effettivi discovery, timeout 100 s | Invariati; catalogo elenca reasoning, tools, tool_choice e max_tokens |

Fonti lette senza inviare inferenze:
[web search](https://openrouter.ai/docs/guides/features/server-tools/web-search),
[server tools](https://openrouter.ai/docs/guides/features/server-tools),
[routing](https://openrouter.ai/docs/guides/routing/provider-selection),
[catalogo endpoint](https://openrouter.ai/api/v1/models/deepseek/deepseek-v4-flash/endpoints).

Proiezione del catalogo pubblico osservata: supports_tool_choice
{none:false, auto:true, required:false, function:false}; contesto 1024000,
max_completion_tokens 384000. Prezzi USD/token prompt 0.000000088606,
completion 0.000000177212, sotto i limiti configurati USD 1/M token.
Il campo numerico status=-2 non viene interpretato come disponibilità garantita:
la presenza nel catalogo e le capacità dichiarate non certificano una nuova call.

GET autenticati /api/v1/key e /api/v1/models/user: chiave valida, non free-tier,
limite USD 2, limit_remaining USD 1.999433987; modello presente nel catalogo account.
Nessuna chiave o identificativo account salvato. Questi GET non certificano tutte
le policy account/server-tool o l'eleggibilità effettiva al momento del 404.
Non confondere limite chiave, budget operativo USD 0,10 e ledger locale.

Il conflitto required/auto è dimostrato **oggi**. È coerente con un rifiuto di
routing ma non prova che fosse il motivo unico o il messaggio del 404 storico.
Per l'attribuzione storica serve il dettaglio OpenRouter del 7 settembre
19:55:32.538733 UTC, modello/endpoint e account della prova: motivazione ed
eventuale request ID da Activity o supporto, senza nuovo POST. Nessun contatto
esterno inviato automaticamente. Non introdotti fallback o migrazioni a plugin.

## Correzione e regressioni

Discovery usa tool_choice=auto. Il prompt richiede già ricerca web; l'esito viene
accettato solo con usage che dimostra 1..limite ricerche e annotazioni HTTPS.
Zero ricerche, usage mancante o conteggio eccessivo falliscono senza retry.
Gli hit restano piste non probatorie: reader e guard sulle citazioni restano
obbligatori. Auto non garantisce che il modello cerchi: l'applicazione resta
fail-closed se non lo fa. Nessun cambio a chat, provider, modello o timeout.

11 test wire selezionati passati: capacità auto/required simulate con una
proiezione minima del catalogo (non output live), usage 1/0/assente/2, annotazioni,
discovery disabilitata, rifiuto di citazioni inventate dopo lettura delle fonti.
Contatori fake consumati una sola volta, nessun fallback/retry. Ruff verde.

## CI e stato locale

Unico controllo PR/CI sulla base: PR #74 OPEN; run
[34158257445](https://github.com/LGianluca/afos/actions/runs/34158257445)
concluso FAILURE, job API e web falliti. Log dei job conclusi letti senza polling.
Cause concrete: catalogo harness non includeva test_openrouter_smoke_ledger.py e
test_smoke_profile_contract.py; import Node senza estensione per attemptTimeout.
Corretti catalogo ed estensione .ts (già ammessa da tsconfig). Verifica harness
dedicata 1 test, test-mutation-errors, test-attempt-timeout e typecheck passati.
Nessuna full suite o build duplicata. La nuova CI non è certificata verde;
nessun polling dopo pubblicazione.

API/web e oggi anche PostgreSQL sono spenti (nessun listener 3000/8000/55439).
Directory dati PostgreSQL, PG_VERSION e base presenti; nessun riavvio o modifica.
Non ripetuta la verifica SQL degli audit a DB spento: vale l'evidenza di chiusura,
non una nuova certificazione di integrità logica. Ledger, config e marker hanno
gli stessi hash del checkpoint di chiusura. Residuo **1 POST / 0 ricerche**;
nessun consumo/grant/reset oggi. Prenotazione Exa storica non prova addebito.
Chat riuscita/persistita/reload rimane acquisita, non ripetuta.

## Prossimo passo concreto

Recuperare il dettaglio storico e verificare eventuali policy server-tool account
non esposte dai GET. La correzione elimina il conflitto noto; non garantisce il
superamento di altri filtri o la disponibilità futura di StreamLake.
Prima di un futuro invio autorizzato: CI verde, applicazione locale controllata
della correzione, verifica DB/audit e ledger, disponibilità endpoint aggiornata.
Il retry supportato riparte dal profilo: servono 3 POST / 1 ricerca per il percorso
completo; rispetto al residuo servirebbero **+2 POST / +1 ricerca**, da autorizzare
separatamente e rivalutare entro il budget operativo USD 0,10. Nessun incremento
applicato. Stesso turno fallito con due tentativi, nessun reset. Nessuna inferenza,
ricerca a pagamento, riattivazione live, merge, deploy o intervento VPS.
