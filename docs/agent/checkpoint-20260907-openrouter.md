# Checkpoint OpenRouter provider v0 — 2026-09-07

## Worktree e base

Worktree `C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0`,
branch `feat/openrouter-provider-v0`, da origin/main aggiornato:
`e3c626051c85250d1c1ad2d16a9c87b0510c6664`, merge #73.
Il worktree opportunity resta conservato sul commit documentale post-merge
`585e8866a548cf040d648bee2133ab43b20664a3`. PR #70 indipendente.

## Consegna

Adapter OpenRouter Chat Completions con chiave dedicata, modello iniziale esclusivo
`deepseek/deepseek-v4-flash:free`, nessun fallback o retry implicito.
Istruzioni di profilo/confronto condivise con OpenAI, strumenti web separati e
disabilitati per default. Discovery Exa server tool solo con opt-in esplicito e
budget finito; annotazioni trasformate in piste, fonti acquisite dal reader AFOS.
Validazione locale JSON/report obbligatoria, controlli deterministici invariati.

Migration `20260907_0011` aggiunge audit privato e limitato al tentativo:
modello richiesto/effettivo, upstream, durata, usage e costo sconosciuto quando assente.
Compatibilità dati legacy e downgrade senza perdita verificati.
Nessuna modifica a contratti pubblici o UI.

- [ADR e fonti ufficiali](../architecture/adr-openrouter-provider-v0.md)
- [Runbook unico Windows/PowerShell](../runbooks/openrouter-development-smoke.md)
- [Configurazione senza segreti](../../infra/config/openrouter.env.example)
- [Fotografia catalogo pubblico](../../evaluation/openrouter/v0/catalog-observation.json)

## Verifica e gate

HTTP simulato e PostgreSQL dedicato verificano chat, chiarimenti, ricerca senza
registry, fonti, report e reload senza nuove richieste; isolamento, revoca/scadenza,
retry, nessuna transazione durante HTTP e audit non esposto nelle API.
I test OpenAI e i controlli esistenti sono conservati.

Domini harness conversations/runtime/boundaries: **601 passati, 7 skip Windows
previsti**. Identity/projects: **440 passati**. Verifica finale HTTP OpenRouter: **37 passati**.
Nove blocchi PowerShell verificati sintatticamente senza eseguirli.
Lint/harness e gate remoti sono registrati nella PR. Nessuna full suite locale duplicata.
La CI completa API/PostgreSQL e web resta obbligatoria sull'esatto HEAD della PR:
SHA candidato, run e risultato finale sono nella descrizione PR e nella consegna,
senza creare un nuovo commit soltanto per annotare la CI del commit precedente.
Questo file, prima della pubblicazione, non certifica un gate remoto non concluso.

## Impedimento live e prossimo passo

Alla rilevazione 2026-09-07T15:32:17.8990436Z il catalogo non elenca il modello
richiesto e la risorsa endpoint esatta restituisce `endpoints: []`.
L'identificativo è riconosciuto nei metadata, ma endpoint gratuiti e capacità
generazione/tools/JSON/limiti effettivi non sono confermati. Nessuna sostituzione.

Primo passo: ricontrollare i soli metadata pubblici e, se il modello è disponibile,
configurare insieme chiave dedicata, ambiente locale e budget discovery.
Proposta smoke con soli dati sintetici: 5 POST provider, fino a 1 ricerca Exa e
3 fonti, zero retry; stima discovery USD 0.007 alla tariffa documentata, non costo
effettivo né limite monetario totale. Il limite totale va concordato prima del live.

Nessuna inferenza, ricerca esterna live o chiamata a pagamento eseguita.
Nessun merge, deploy o intervento VPS autorizzato da questo incarico.
Branch/worktree da conservare dopo la PR.


## Ripresa paid e preparazione locale

Autorizzato dallo stesso utente il passaggio alla variante pagata dello stesso
DeepSeek V4 Flash; nessun merge. Base della ripresa PR #74:
e13d8084b3bc6518b02fb52db3accd6d8f155cfd, CI 34140033434 verde
(3696 passati, 2 skip previsti, web verde), nessuna review remota presente.

Modello verificato deepseek/deepseek-v4-flash, canonical 20260423, endpoint
deepinfra/fp8; prezzi 0.09/0.18 USD/M input/output. Il limite free storico sopra
non blocca più questa variante autorizzata. Compatibilità live ancora da provare.
Codice corretto per accettare il paid id, endpoint fisso, reasoning disabilitato,
output limitato e guard atomico del singolo smoke. OpenAI preservato.

Verifica nuova: conversations/runtime/boundaries 606 passati e 7 skip Windows
previsti, 41 test HTTP inclusi; Ruff e 7 test harness/launcher verdi.
Nessuna full suite locale duplicata. Nuovo HEAD e CI completa finale registrati
nella PR #74 e nella consegna, senza commit ulteriori per rincorrere il run.

Stack locale pronto: PostgreSQL 17 su 55439, migration 0011, utenza sintetica,
API 8000 ready e web 3000. Login ordinario browser verificato senza invii o ricerca.
Config esterno C:/Users/lammi/AppData/Local/AFOS/openrouter-dev/config.json;
chiave assente alla preparazione, password sintetica presente nel file protetto.
Node 22.23.2 locale al worktree. Nessuna configurazione o database VPS.

Il launcher Start esclude la chiave; RestartApi -EnableLive va eseguito SOLO
dopo inserimento personale della chiave e conferma separata del budget.
Proposta 5 POST/1 Exa/3 fonti/zero retry, USD 0.10 come budget da concordare,
stima esemplificativa USD 0.01447; nessun tetto monetario aggregato garantito da AFOS.
Tutti i comandi, login e richiesta sintetica nel runbook unico aggiornato.
Nessuna inferenza, discovery, merge, deploy o azione sulla PR #70 eseguita.

Arresto/ripartenza reali dello stack preparatorio verificati: corretto il confronto
fra separatori Windows nel controllo di ownership del processo web. Il run sul
candidato intermedio 41e9809 è stato annullato perché superato da questa correzione;
la CI finale deve verificare il nuovo HEAD riportato nella PR.
