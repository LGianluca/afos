# ADR-014: Pre-Eligibility Vertical Slice API v0

## Stato

Accepted.

## Contesto

AFOS dispone di contratti deterministici per snapshot, release eseguibile,
valutazione e dossier, ma non di un unico boundary HTTP interrogabile. Il Gate 0
richiede una slice stretta, riproducibile e senza accessi a filesystem, rete,
database, clock, environment o stato globale mutabile.

## Decisione

`POST /v1/pre-eligibility/dossiers` riceve temporaneamente lo snapshot e
l'`ExecutableRulePack` completi in un envelope chiuso e versionato. Un servizio
applicativo pubblico rivalida gli input, esegue una valutazione, passa l'outcome
al dossier builder e renderizza il Markdown. L'outcome è `COMPLETED` con tutti e
tre gli artifact oppure `BLOCKED` senza artifact parziali e con finding statici.

Il dossier builder esegue il replay già imposto dal proprio contratto. Il costo
intenzionale del v0 è quindi di due esecuzioni deterministiche del coordinatore:
una applicativa e una interna al dossier. Non sono aggiunte chiamate dirette al
Rule Engine né valutazioni ulteriori.

Il trust boundary legge `Request` in streaming con un limite di 1 MiB
(`MAX_API_REQUEST_BYTES = 1_048_576`), controlla anche `Content-Length`, decodifica
UTF-8 strict e usa il parser standard con duplicate-key e non-finite-number
rejection. Il valore copre i massimi v0 di 100 regole e 1.000 evidenze, senza
lasciare il body illimitato. Gli errori di trasporto hanno schema e testo statici;
nessun body o dettaglio Pydantic viene esposto o registrato.

La route dichiara esplicitamente request, outcome ed errori in OpenAPI perché il
body non viene affidato al parsing automatico FastAPI. Gli schemi Pydantic della
request e delle dipendenze sono pubblicati in `components/schemas`, con riferimenti
locali risolvibili. Tutte le risposte sono `no-store` e `nosniff`.

Il boundary HTTP rivalida inoltre l'outcome applicativo con controllo del tipo
esatto e round-trip JSON. Eccezioni o artifact estranei producono un errore 500
statico, senza artifact parziali. L'outcome `COMPLETED` rigenera il Markdown dal
dossier e ne richiede l'uguaglianza esatta.

Non viene creato un hash applicativo: evaluation e dossier sono già hash-bound,
mentre il Markdown è rigenerabile deterministicamente dal dossier.

## Conseguenze e limiti

Una richiesta strutturalmente valida restituisce HTTP 200 sia per `COMPLETED`
sia per `BLOCKED`. Il v0 non autentica, non applica tenancy, non persiste e non
risolve una release da registry. L'input completo è un handoff temporaneo: registry
delle release, database, tenancy, autenticazione e UI saranno boundary futuri.
Il dossier resta soggetto a revisione e rilascio umano.
