# ADR-009 — Executable Rule Pack Runtime Evaluation v0

> ADR-022 introduce il runtime governed v1; questo contratto resta legacy v0.

- Stato: Accepted
- Data: 2026-08-01

## Contesto

La publication release produce un `ExecutableRulePack` integro e tecnicamente
eseguibile, ma non valuta dati aziendali. Il Rule Engine valuta singole regole e
aggrega risultati, ma non definisce il trust boundary di un intero artifact rilasciato.
Serve quindi un boundary separato che colleghi pack, fatti, contesto, risultati e
report senza attribuire al pack uno stato di attivazione che non possiede.

Gli hash della release dimostrano integrità deterministica: una modifica del payload
invalida il digest. Non sono una firma, non provano autenticità, provenienza da un
registro attendibile, autorizzazione o attivazione. La selezione della release attiva
rimane responsabilità di un futuro registry autorizzato.

## Decisione

Introduciamo la funzione pura `evaluate_executable_rule_pack`. Il boundary rivalida
separatamente, mediante round-trip JSON, `ExecutableRulePack`, `FactSet` ed
`EvaluationContext`; verifica l'unicità globale degli evidence ID; esegue ogni entry
canonica una sola volta tramite `evaluate_rule`; rivalida e lega ogni `RuleResult`;
quindi chiama `aggregate_results`, ne verifica il replay deterministico e costruisce
un `RuntimeEvaluationReport` immutabile e hash-bound.

Gli unici stati sono `COMPLETED` e `BLOCKED`. Una valutazione è completata soltanto se
tutte le regole e l'aggregazione sono complete e il report è validabile. Qualunque
errore di una singola regola blocca l'intera operazione: un report parziale potrebbe
essere scambiato per una valutazione completa e quindi non viene mai esposto.

Il runtime non riesegue candidate tests, publication policy o human approval. Questi
passaggi attestano la catena editoriale al momento della release; rieseguirli sui dati
runtime confonderebbe pubblicazione ed evaluation e introdurrebbe input estranei al
contratto pubblico.

Il report non incorpora il `FactSet`, observation complete, documenti o payload
upstream. Conserva lo snapshot ordinato degli evidence ID usabili e lega il contenuto
semantico dei fatti tramite `fact_set_sha256`. I `RuleResult` rimangono il contratto
decisionale già definito dal Rule Engine.

Il binding delle evidenze richiede uguaglianza esatta con gli evidence set completi
dei fact path coinvolti, non la sola appartenenza allo snapshot globale. In questo
modo un risultato non può omettere evidenze del requisito dopo un'applicabilità
positiva, né aggiungere evidenze non usate nello stage dichiarato.

La proiezione hash rappresenta gli istanti `observed_at` in UTC con una forma unica e
i `DecimalValue` per valore numerico, senza esponenti, zero negativo o zeri decimali
finali. Gli zeri finali non rappresentano precisione o scala contabile nel contratto
Rule Engine v0. Se tale informazione diventasse decisionale, dovrà essere introdotta
come campo esplicito e versionato, non inferita dalla rappresentazione di `Decimal`.

## Conseguenze

Il boundary è deterministico, senza clock, filesystem, rete, database, environment o
stato globale. Gli hash usano JSON canonico UTF-8, SHA-256 domain-separated e
`hmac.compare_digest`. Il pack resta soltanto un artifact di integrità: non è
automaticamente autorizzato, registrato o attivo.

L'aggregazione ha una sola invocazione di orchestrazione. Il boundary e i validator
del report eseguono replay puri aggiuntivi per verificare autonomamente la coerenza
dell'`AggregateResult`; questi replay non sono nuove invocazioni di orchestrazione.

Persistenza, API HTTP, tenant, autenticazione, autorizzazione, registry, selezione
della release attiva, firme, revoca, retirement e rollback sono rinviati. Anche la
selezione temporale automatica delle observation è intenzionalmente esclusa:
`Observation.effective_date` resta tracciata, mentre il chiamante prepara il `FactSet`
coerentemente con il Rule Engine v0.
