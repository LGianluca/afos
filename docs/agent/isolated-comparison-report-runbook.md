# Verifica isolata sintetica confronto/report

Branch feat/pr74-isolated-comparison-probe, discendente diretto da 0ad180c.
La diagnostica è integrata senza modificare runtime, turno o ledger. Non è
una soluzione dimostrata del rifiuto live B: draft e Source storici sono persi.

## Revisione del contratto

| Vincolo finale | Rappresentabilità e istruzioni |
|---|---|
| Claim SOURCE_FACT/INFERENCE con evidenza | evidence è nello schema; prompt ora esplicita che UNVERIFIED può avere lista vuota |
| source_id e anchor esistenti; quote letterale nello stesso Passage | Tutti rappresentabili; prompt specifica copia degli ID e sottotesto contiguo senza normalizzazioni |
| Source READ/PARTIAL | Proprietà dell'input AFOS, non creata dal modello; prompt esclude altre Source |
| OPEN/OFFICIALLY_ANNOUNCED/CLOSED | Claim temporal_status, nature SOURCE_FACT, official_basis non vuoto: tutti rappresentabili, ora espliciti nel prompt |
| CONFLICT | Almeno due triple distinte nelle claim temporal_status, non necessariamente due documenti; schema permette quattro evidence/claim. Distinzione strutturale non prova contraddizione semantica |
| Limiti array/testo Comparison | maxItems/maxLength esposti nello schema inviato al modello |
| Unicità Source, profile_hash, tempi, limiti testo/report, JSONB compatibile | Controlli dell'assemblaggio AFOS; non campi da far inventare al modello. Report continua a validare riferimenti, NUL e limite 131072 byte |
| Contenuto assistant e audit finale | Verificati con i medesimi validatori conversation; nessuna scrittura DB nel probe |

Nessuna contraddizione strutturale dimostrata; chiarite istruzioni prima
implicite, versione comparison opportunity-comparison-v0.2. Prompt estrazione
v0.2 e schema Comparison invariati. Nessun validatore indebolito, nessun
aumento token/timeout. Non attribuire questi chiarimenti alla causa storica.

## Fixture e percorso

evaluation/opportunity-research/v0/isolated-comparison.json contiene messaggio,
sei fatti con citazioni letterali, una Source con ID fixture-s1 e Passage
fixture:p1, testo corto e confronto atteso OPEN. È una misura inventata e
dichiarata sintetica, con dominio riservato authority.example; non una fonte
recuperata, non una proposta reale, non gli URL della prova A. Data di confronto
fissa 2026-09-08: indispensabile per ripetibilità. Il modello non deve produrre
esattamente lo stesso testo della fixture; la valutazione semantica è umana.

Il probe usa OpenRouterClient.complete e OpenRouterResearchProvider.compare
reali, senza modificare il trasporto normale del prodotto. Solo nel processo
probe un wrapper del trasporto cattura body, mai header. ResearchRunner usa
profilo/discovery/reader sintetici; procede poi con la trasformazione normale
e ResearchReport, validazione contenuto assistant, audit e risultato ricerca.
Nessuna transazione DB né simulazione di persistenza riuscita.

Una sola POST OpenRouter /chat/completions: DeepSeek V4 Flash 0423,
streamlake/fp8 esclusivo, no fallback, reasoning disabilitato, max_tokens 4000,
100 s connettore, 330 s runner, 340 s orchestrazione. Nessuna Exa o GET fonti,
nessun tool, nessun retry. Non attraversa UI/BFF/deadline DB perché non crea
turni. La cap OnePost delega il ledger esistente senza grant/refund; il
trasporto rifiuta una seconda richiesta. I vincoli del runtime restano invariati.

Un confronto incompleto può generare il normale report PARTIAL senza
opportunità: il probe lo distingue con status comparison_failed. Non viene
presentato come confronto riuscito. Un rifiuto evidenze produce failed.

## Conservazione opt-in fuori Git

Cartella proposta:
C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\comparison-report-isolated-01

Deve essere nuova ed esterna a qualsiasi worktree. La creazione esclusiva è
il marker di esecuzione: non eliminarlo per riprovare. Contiene:

- manifest.json: SHA, versione prompt/schema, riferimento e hash fixture, cap;
- fixture.json e schemas.json: input sintetici e schemi esatti;
- request-body.json: esatti byte serializzati della richiesta, senza header;
- http.json, stream.json, response-body.bin: stato HTTP, completamento stream,
  risposta limitata al cap del connettore, anche se JSON invalido/interrotto;
- model-output.json quando estraibile, errori completi Comparison/ResearchReport
  quando applicabili, outcome.json e report.json solo se validato.

La chiave viene rimossa se compare nella risposta o nelle diagnostiche.
Nessun logging generalizzato dei contenuti; cattura limitata al processo
sintetico esplicitamente invocato. Una risposta mai ricevuta non può essere
ricostruita. Il replay conserva il rifiuto di stream incompleti; non ricrea
latenza né causa di trasporto originale.

## Comandi preparati, NON eseguiti

Dal worktree artifacts/report-validation-diagnostics, usare il Python venv
del sibling runtime. Sostituire HEAD_CONSEGNATO con lo SHA della consegna.
Preflight e live richiedono il lock ledger libero: il servizio API attualmente
proprietario andrà arrestato solo in un incarico autorizzato, senza reset.
Budget attuale 0/0/0: nessuna esecuzione pagata possibile o autorizzata oggi.

```powershell
$probePython = 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\.venv\Scripts\python.exe'
$probeArgs = @(
  'scripts/comparison_report_probe.py',
  '--config', 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json',
  '--ledger', 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json',
  '--epoch', '8e2a970ade3ed052fe09caa4090b564715cd46f0',
  '--expected-head', 'HEAD_CONSEGNATO',
  '--output', 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\comparison-report-isolated-01'
)
& $probePython @probeArgs  # Solo preflight, nessuna cattura/richiesta/grant.
# Solo dopo autorizzazione futura e 1 POST OpenRouter disponibile:
& $probePython @probeArgs --execute-once
```

Replay senza config, chiavi, ledger o rete, con lo stesso HEAD del capture:

```powershell
& $probePython scripts/comparison_report_probe.py `
  --expected-head HEAD_CONSEGNATO `
  --replay 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\comparison-report-isolated-01' `
  --output 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\comparison-report-replay-01'
```

Replay confronta byte per byte la richiesta ricostruita con quella catturata.
Nessun profilo/discovery estratti nuovamente. Un capture senza risposta può
solo documentare il fallimento precedente alla ricezione, non validare un
output inesistente. Il riuso con codice diverso richiede una nuova procedura
offline esplicita; questo replay rifiuta SHA diversi.

## Verifiche offline

Nove test script mirati, inclusi sottocasi su riferimenti, official_basis,
CONFLICT duplicato/valido, output length, schema invalido, replay CLI senza
trasporto live e budget zero. Ruff sui file modificati e diff --check.
Fixture HTTP sintetiche, non ricostruzioni di B. I test di rifiuto verificano
diagnostica e mancata accettazione; quelli validi mostrano rappresentabilità
del contratto. Le asserzioni sul prompt verificano esplicitazione, non qualità
semantica dell'LLM. Nessuna prova live e nessuna full suite/CI duplicata.
