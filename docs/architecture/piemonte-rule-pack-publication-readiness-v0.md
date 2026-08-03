# Piemonte Rule Pack Publication Readiness v0

> Nota governed: i riferimenti successivi a due attestatori descrivono il
> boundary legacy v0. I nuovi artifact seguono ADR-022 e non richiedono un
> secondo umano nel profilo `SINGLE_ACCOUNTABLE_PUBLISHER`.

## Scopo

Il boundary `build_piemonte_publication_readiness` rappresenta lo stato verificabile
del Rule Pack `IT.PIE.VDPMI2026` `0.2.1` prima delle attestazioni umane. Rivalida il
draft e le suite editoriali, costruisce la policy Piemonte, tenta la preparazione del
candidate e raggiunge runner e policy evaluator soltanto quando il candidate pubblico è
realmente `READY_FOR_TEST`.

Il boundary non approva interpretazioni o Rule Pack, non costruisce release o pack
eseguibili e non accede a approval, runtime o registry.

Il perimetro normativo soggettivo deriva principalmente dall'Art. 4. L'Art. 5 integra
soltanto il contesto delle localizzazioni multiple; per `SUBJ-008`, gli Art. 8 e 11
completano rispettivamente il percorso documentale dell'Allegato G e la verifica degli
adempimenti previdenziali e assistenziali. La qualificazione documentale produce i fatti
a monte e resta esterna al Rule Engine.

## Input espliciti

La funzione riceve `DraftRulePackValidation`, i documenti dichiarati caricati dal loader
pubblico e una tuple esatta di `EditorialRuleTestSuiteV0`. Candidate, run e policy
evaluation richiedono ID, actor e timestamp UTC espliciti. Non esistono clock, UUID,
random o default temporali.

Il preflight richiede il tipo esatto del draft e tuple built-in esatte di 25 documenti e
12 suite. Le cardinalità vengono controllate prima di iterazione o serializzazione. Ogni
errore strutturale diventa un `PublicationReadinessInputError` con codice e messaggio
statici, senza concatenare cause upstream.

La CLI è disponibile come:

```text
python -m afos_api.rule_packs.piemonte_publication_readiness_cli
```

Richiede `--pack-root` e tutti i metadata dei tre boundary. Carica esclusivamente tramite
`validate_draft_rule_pack`, `load_declared_candidate_documents` e
`parse_editorial_yaml`. Emette JSON deterministico su stdout e non scrive file.

Exit code:

- `0`: `READY_FOR_HUMAN_REVIEW`;
- `2`: bundle valido `BLOCKED`;
- `1`: errore strutturale o CLI, con messaggio statico su stderr.

## Cataloghi editoriali

Il workflow Piemonte richiede esattamente 12 regole, 12 rule suite e 49 casi. Le suite
fornite sono rivalidate con round-trip Pydantic, confrontate con tutti e soli i documenti
test dichiarati e legate alle 12 identità di regola. Suite aggregate, duplicate,
mancanti, aggiunte o con target estraneo sono rifiutate come input incoerente.

Il catalogo documentale è cross-bound con manifest, validation report e compiled rules.
Ogni source file e source hash deve coincidere con dichiarazione e artifact digest; il
manifest viene riparsato e deve coincidere con quello rivalidato; ogni regola viene
riparsata, convertita e confrontata con il compiled catalog. Manifest semantic hash,
rule semantic hash e pack semantic hash vengono ricalcolati. Ricalcolare il source hash
di un documento modificato non consente quindi di superare il preflight.

Il bundle contiene soltanto:

- conteggi dichiarati;
- warning draft chiusi e ordinati;
- riferimenti minimi a fonte, versione, content hash e locator;
- stato review delle interpretazioni, senza title o rationale;
- checklist umana statica;
- digest e metriche ufficiali disponibili.

Non contiene path, URI, contenuto documentale, dati cliente, attestazioni, firme,
approval, release o executable pack.

## Stato corrente

Il draft reale è strutturalmente valido e le 12 interpretazioni sono `APPROVED` con
reviewer e decision record autorizzati. Il percorso reale raggiunge candidate, runner e
policy evaluator: 49 casi risultano completati e passati, con coverage diretta ed
execution al 100%. Lo stato corrente è `READY_FOR_HUMAN_REVIEW`, senza finding residue.
Questo stato non costituisce approval o release.

## Policy Piemonte

La policy `IT.PIE.VDPMI2026.PUBLICATION.READINESS` `0.1.0` richiede report passato,
coverage diretta ed execution pari a 10.000 basis point, almeno quattro casi diretti per
regola e presenza per ogni regola di `CONFLICT`, `FAIL`, `PASS`, `UNKNOWN` e dei relativi
reason code. Non richiede casi aggregate ed è scoped esattamente a pack e misura.

Il digest golden è:

```text
f63147e23df41367e18068d7ef5a948521b0be2f82e849ce510f404300680602
```

Il valore coincide con il builder canonico Piemonte, con il vincolo del modello
`PublicationReadinessBundleV0` e con il golden test sul Rule Pack `0.2.1`.

## Stati e metriche ufficiali

`READY_FOR_HUMAN_REVIEW` richiede candidate pronto, report `COMPLETED/PASSED`, policy
evaluation `COMPLETED/SATISFIED`, 49 casi completati e superati, zero failed/blocked,
coverage 100% e tutti i digest downstream. Non costituisce approval.

Gli outcome di candidate, runner e policy evaluator sono sempre non fidati: prima di
leggere status o artifact devono avere tipo esatto e superare un round-trip JSON nel
modello pubblico corrispondente. Subclass, oggetti costruiti senza validazione, property
ostili ed eccezioni diventano esclusivamente finding statiche fail-closed.

La state machine del bundle lega presenza degli artifact, metriche, il booleano nullable
`test_report_passed`, `publication_policy_satisfied` e le finding di ogni
transizione. Le equivalenze vengono
validate anche quando il bundle presenta un hash coerentemente ricalcolato.

`BLOCKED` richiede finding e conserva soltanto gli artifact prodotti dai boundary già
raggiunti. Senza report, tutti i conteggi e coverage ufficiali sono null. La compatibilità
editoriale dei vettori non viene presentata come esecuzione ufficiale.

## Hash

Il catalogo source del draft ordina tutti gli artifact dichiarati per safe relative path
e lega path e source SHA-256 in un envelope:

```text
hash_contract: afos.sha256/v0
artifact_type: draft-artifact-source-catalog
schema_version: afos.draft-artifact-source-catalog/v0
```

Il bundle usa `artifact_type: publication-readiness-bundle` e schema
`afos.publication-readiness-bundle/v0`. La proiezione include ogni campo del bundle ed
esclude soltanto `readiness_bundle_sha256`. Entrambi gli hash riusano il canonical JSON
AFOS; il modello rivalida il digest con `hmac.compare_digest`.

## Confine umano

La checklist distingue la revisione editoriale delle interpretazioni dalle future
attestazioni `MEASURE_OWNER` e `INDEPENDENT_REVIEWER`. Richiede actor distinti, decision
record reali e conferma dei digest di candidate, report, policy ed evaluation. La
checklist non registra decisioni e non sostituisce le attestazioni del boundary umano.
