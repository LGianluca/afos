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
