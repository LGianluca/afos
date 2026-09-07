# Primo tentativo OpenRouter: diagnosi e recupero

Riferimento: PR #74. Evidenze raccolte il 2026-09-07 senza nuove inferenze,
ricerche a pagamento, retry, modifiche al database smoke o riavvii live.

## Tentativo esistente

Conversazione `2f08b627-5647-428f-b7bc-d4d1a2347d8a`, turno
`182b75b3-f072-44da-9ada-0640199f49f5`, tentativo
`de4f79c3-8315-4993-862a-d3d20a0e1d01`, numero 1, intent `conversation`.
Il messaggio user è conservato e non esiste un messaggio assistant.

Il 2026-09-07, Europe/Rome: messaggio creato alle 19:24:39.135970,
tentativo alle 19:24:39.198757, fallimento persistito alle 19:24:39.719742;
deadline 19:25:34.198757. Turno e tentativo sono `FAILED / rate_limited`.
API/BFF: creazione HTTP 201 (BFF 30 ms), generazione HTTP 200 con stato
applicativo FAILED (BFF 550 ms). Un solo POST OpenRouter, HTTP 429 in 504 ms;
durata del tentativo persistito 520 ms. Nessun timeout raggiunto: client HTTP
45 s, orchestratore 45 s, deadline 55 s, BFF 65 s, browser 70 s.

Il percorso si è fermato sullo stato HTTP prima di leggere un output generato.
Request ID, upstream, usage, costo e Retry-After del vecchio errore non furono
acquisiti e non possono essere ricostruiti. Il processo API è rimasto acceso;
il tentativo è concluso, senza connessioni HTTPS provider attive alla diagnosi.

## Controlli OpenRouter in sola lettura

Alle 2026-09-07T17:34:43Z, tre GET senza redirect o retry:

- `/api/v1/key`: HTTP 200, limite chiave USD 2, residuo USD 2, usage totale
  e giornaliero 0, nessun reset, `is_free_tier=false`.
- `/api/v1/credits`: HTTP 200, crediti conto USD 5, usage 0, residuo USD 5.
  Sono valori osservati al controllo, non la prova del costo del vecchio POST.
- `/api/v1/models/deepseek/deepseek-v4-flash/endpoints`: HTTP 200;
  `deepinfra/fp8` elencato con `status=0`, contesto 1048576, massimo output
  65536; supporto dichiarato per reasoning, max_tokens, response_format,
  structured_outputs, tools e tool_choice. Uptime recente non disponibile.
  Prezzi dichiarati USD 0.09/M input e 0.18/M output; nessun prezzo request
  separato presente nel record osservato.

Il routing AFOS richiede quel solo endpoint (`only`), `allow_fallbacks=false`,
`require_parameters=true`, soglie USD 1/M input/output e USD 0/request.
Reasoning disabilitato, 1500 token per chat e massimo 4000 per ricerca.
I metadata non mostrano incompatibilità dei parametri o delle tariffe token.
Il solo catalogo non prova capacità istantanea, accettazione del payload completo,
policy private dell'account o disponibilità del provider al momento del 429.
Non è verificato se il 429 provenisse da OpenRouter o dall'upstream.
Non sono stati cambiati modello, provider, routing o timeout.

Fonti di interpretazione: [limiti OpenRouter](https://openrouter.ai/docs/api_reference/limits),
[routing](https://openrouter.ai/docs/guides/routing/provider-selection),
[errori e Retry-After](https://openrouter.ai/docs/api_reference/errors-and-debugging).

## Correzione e limiti

L'adapter conserva solo una proiezione dell'errore: stato HTTP, codice AFOS,
codici numerici provider/upstream tra 100 e 599, nome upstream (80 caratteri),
request ID (200 caratteri) e Retry-After normalizzato (secondi o data HTTP).
Identificatori con controlli, testo non conforme o credenziali riconoscibili
sono esclusi; nessun messaggio di errore libero, raw upstream, prompt o header
completo viene conservato. Codici testuali sconosciuti sono omessi.
Il corpo opzionale ha limite 16 KiB e 0.5 s; se non leggibile, troppo grande,
compresso o malformato, resta il codice HTTP originario. I limiti temporali
generali non aumentano. L'audit resta privato nel tentativo, anche per errore
incorporato in HTTP 200; nessuna nuova colonna o esposizione pubblica.

La UI distingue generazione attiva e fallita, dichiara il messaggio conservato
e l'assenza di retry automatico. Il pulsante resta disabilitato durante i 30 s
di cooldown locale calcolati da updated_at; allo scadere si abilita soltanto
il retry manuale, senza garantire disponibilità del provider. Il server conserva
il controllo autoritativo. Retry-After resta diagnostica privata: un operatore
deve rispettare anche quell'indicazione quando disponibile.

## Recupero della conversazione

Il processo live resta sulla precedente versione: la correzione è nella PR,
verificata con servizi sintetici separati. Restano 4 POST e 1 ricerca; il marker
`live-started` non è stato rimosso e i contatori in memoria non sono stati azzerati.
Non riavviare tramite un nuovo smoke inizializzato a 5 POST. Per applicare la
correzione allo stack live serve prima una ripresa controllata che preservi
esplicitamente 4 POST/1 ricerca e il database corrente; questa consegna non
effettua tale riavvio né autorizza un nuovo invio.

Un singolo retry manuale richiede autorizzazione esplicita, sessione/tenant
validi, stesso turno FAILED ancora ultimo nella conversazione, cooldown trascorso,
credito disponibile e budget conservato. Usare «Riprova risposta», con nuova
chiave idempotente del tentativo; non reinviare il messaggio user e non creare
un nuovo turno. Dopo un POST resterebbero al massimo 3 POST e 1 ricerca,
anche in caso di altro errore. Fermarsi e verificare il nuovo esito, senza
ulteriore retry o cambio automatico di provider. Attendere da solo non produce
una risposta al tentativo già fallito.
