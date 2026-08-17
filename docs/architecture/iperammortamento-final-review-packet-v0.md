# Iperammortamento final review packet v0

## Scopo e confine

PR45 prepara il packet immutabile destinato alla futura decisione umana per
`IT.NAT.IPERAMM2026@0.3.0`. Consuma esclusivamente l'intero
`IperammortamentoPublicationReadinessOutcome` PR44 da stdin e non accetta root,
path o envelope PR43.

Il packet non costituisce review automatizzata, attestazione umana, decisione
`APPROVE`/`REJECT`, `ApprovalRecordV1`, pubblicazione, release, registry activation,
runtime activation o dossier. PR46 produrra' separatamente
`AutomatedReviewEvidenceV0`, `HumanApprovalAttestationV0` e, soltanto dopo una
decisione umana esplicita, l'eventuale `ApprovalRecordV1`.

## Contratto PR44-only

Il packet incorpora integralmente PR44 e ne conserva struttura, identita' e
fingerprint. I dati PR42/PR43 non esposti da PR44 non vengono ricostruiti o accettati
come metadata non verificabili. In particolare non transitano direttamente:

- `candidate.created_at` e `candidate.created_by`;
- `test_report.executed_at` e `test_report.executed_by`;
- il catalogo completo delle 18 suite;
- i 128 risultati completi.

Il validator pubblico
`validate_iperammortamento_publication_readiness_outcome` esegue strict round-trip,
verifica scope, stato, policy, evaluation, evidence e digest senza leggere filesystem
o chiamare runner, publication policy o downstream. Il builder PR44 usa lo stesso
helper privato completo dopo la sua unica chiamata alla policy; non esistono token,
trusted mode o rami di skip importabili. PR45 invoca il validator pubblico esattamente
una volta. L'evidence e' confrontata con un oracolo letterale indipendente dall'input:
identita', 17 entry per-rule con versioni, conteggi, stati e reason code, coverage,
status report e aggregati. Un corpus diverso ma coerentemente re-hashato e' quindi
rifiutato. La costruzione deterministica della policy statica attesa serve solo al
confronto strutturale: non e' una chiamata a `evaluate_publication_policy` e non
riesegue la decisione.

PR44 mantiene due fasi distinte. Il gate pre-policy lega candidate, artifact set,
report ed execution vector prima dell'unica valutazione, preservando reason code e
call count zero per input upstream ostili. Dopo la costruzione, il full validator
rivalida autonomamente l'outcome serializzato; il validator pubblico attraversa lo
stesso helper senza rieseguire la policy. Ogni SHA autorevole ha un proprio
`hmac.compare_digest` collegato a un guard reale: non sono usati digest concatenati,
fallback strutturali o confronti compensativi. Il multiset nominale del percorso
builder completo e': candidate 16, artifact set 6, test report 13, execution vector
3, policy 12, evaluation 9 e readiness 2. Le ripetizioni tra le due fasi proteggono
boundary diversi; i test verificano separatamente anche il multiset del validator
pubblico autonomo.

La guard-map PR44 e' chiusa su quattro fasi. `pre_policy_anchor` contiene i due
anchor candidate/report; `pre_policy_golden` i quattro golden candidate, artifact
set, report ed execution vector; `post_policy_binding` i quattro binding individuali
evaluation/evidence; `full_validator` cinque golden/expected e sei binding autonomi.
Ogni sito passa dal minimale `_compare_digest_guarded` con phase e guard letterali,
actual/expected espliciti e un reason code direttamente associato. I confronti
strutturali interni ai modelli generici restano fuori dalla guard-map.

Il saldo R2 non viene attribuito falsamente a una sola fase. Candidate `14 -> 16` e
report `11 -> 13` risultano da tre nuovi guard full-validator meno il confronto
duplicato rimosso da `_policy_evidence_bound`; artifact set `5 -> 6` ed execution
vector `2 -> 3` aggiungono il rispettivo golden full-validator; policy `11 -> 12` e'
il saldo della validazione autonoma; evaluation e readiness restano invariati. I
binding evidence SHA rimossi erano nella vecchia `_policy_evidence_bound`, dopo i
binding individuali gia' presenti in `_validate_policy_outcome`: una divergenza era
quindi gia' bloccata con `PUBLICATION_POLICY_BINDING_MISMATCH` prima del precedente
`POLICY_EVIDENCE_BINDING_MISMATCH`. La nuova posizione full-validator lega evidence
all'outcome e quindi ai golden. La riorganizzazione elimina ridondanza irraggiungibile
senza ridurre la protezione pre-policy o post-policy.

Il multiset del validator pubblico autonomo e': candidate 4, artifact set 1, test
report 4, execution vector 1, policy 4, evaluation 3 e readiness 1. Il Counter resta
un controllo secondario; la prova primaria e' la guard-map test-local che verifica
fase, nome, digest kind, actual, expected, reason code, univocita' e molteplicita'.

## Modello e governance dichiarativa

`IperammortamentoFinalReviewPacketV0` e' strict, frozen ed extra-forbid. Contiene:

- schema `afos.iperammortamento-final-review-packet/v0`;
- contract `afos.iperammortamento-final-review/v0`;
- `packet_id`, `prepared_at`, `prepared_by` espliciti;
- pack e misura governati;
- profilo `SINGLE_ACCOUNTABLE_PUBLISHER` e assurance richiesta `HUMAN_CONFIRMED`;
- accountable publisher umano `YEPA_RESEARCH_GIANLUCA_LAMMINO`;
- reviewer automatizzato designato `YEPA_RESEARCH_LLM_REVIEWER`;
- outcome PR44 completo e sette binding SHA-256;
- `packet_sha256`.

`prepared_by` identifica soltanto chi prepara il packet. Publisher e reviewer sono
attori designati, non prova di review o approvazione. `system_id`, `model_id`,
assessment, decisione e relativi timestamp appartengono a PR46. Il packet non
introduce un proprio status top-level e conserva `READY_FOR_HUMAN_REVIEW` annidato in
PR44. L'outcome PR44 integrale conserva necessariamente anche il proprio stato tecnico
interno `PublicationPolicyOutcomeStatus.COMPLETED`: non e' uno stato del packet ne' una
decisione. Deve valere `evaluated_at <= prepared_at`.

## Anchor e fingerprint

I sette anchor operativi obbligatori sono:

```text
candidate         f7b0cc2b05db6ebff3609e723d2ab0d6ceccdc423db139125c5ea6caf46c3232
artifact-set      1ad5625d3e1a7991ebfa11b14aee6dd2ea00a4718289d1cf9969f26d7d2ff75d
test-report       8948b9021c06da459b7ece3109fc1e361007f39bf5ae6efc7382d77685ceeea7
execution-vector  5f0eb10058335a7d9f515a09fde2c2f62a8175743d0237a45fc41dd7a502e904
policy            cdce8988e76b00b55555fbbe98057db22d5c0e7a68e509d9ff3b50a396ad30df
evaluation        dfc6d9d5f8f697c131782edf341352e9fc7702b93fcdc68b9f6f350370d600e1
readiness         95601bef009d9852c68661985effcde24e3c099c1a7aa2e7fcfb73cbbeee0326
```

Ogni digest viene confrontato separatamente con `hmac.compare_digest` sia contro
l'anchor esplicito sia contro il golden governato. Il packet usa hash contract
`afos.sha256/v0`, artifact type `iperammortamento-final-review-packet`, schema
`afos.iperammortamento-final-review-packet/v0` e la primitive AFOS `domain_sha256`.
La projection include tutti i campi contrattuali salvo `packet_sha256`, compreso
l'outcome PR44 completo.

Nel builder PR45 i sette expected -> golden e i sette outcome -> expected sono
quattordici blocchi espliciti con reason code specifici. Il model validator aggiunge
sette call site packet -> outcome con messaggi statici specifici. Nessun binding
digest usa tuple, `zip`, `any` o loop posizionali; la guard-map PR45 contiene quindi
esattamente ventuno siti nominati e mutation-sensitive.

Packet ID, timestamp, creator, publisher, reviewer e ogni byte semanticamente
rilevante di PR44 partecipano al digest. Gli hash dimostrano integrita' e binding, non
identita' reale, firma elettronica o autorizzazione esterna.

Con i metadata nominali documentati, il packet SHA-256 e':

```text
551cf91c952f33524e80bd7e46e39b17b90c3cab17f236bcd51e991c5134d9b4
```

Il JSON canonico stdout, newline incluso, misura 10.720 byte. Sono golden di test
riproducibili, non evidence o approvazione reale.

## CLI, failure e persistenza

La CLI legge un solo JSON PR44 da stdin, massimo inclusivo 4 MiB. Usa UTF-8 strict,
vieta BOM, duplicate key annidate, float, esponenti, NaN, Infinity, trailing garbage,
primitive top-level ed extra field. Applica inoltre budget iterativi, senza ricorsione,
di profondita' massima 32 e 20.000 nodi JSON. La root ha profondita' 1; ogni
container e ogni valore JSON conta come un nodo, mentre le chiavi degli object non
contano. L'outcome PR44 nominale misura profondita' 8 e 371 nodi. Gli anchor e i metadata sono argomenti
obbligatori e bounded; cwd, environment, clock e random non forniscono default.

L'ordine fail-closed e' contrattuale: forma dei sette fingerprint attesi, strict
round-trip e validazione PR44 completa, binding ai sette golden, metadata packet,
binding governance, costruzione e round-trip del packet. I soli reason code di
costruzione sono raggiungibili; non sono mantenuti codici morti per stati PR44 che il
validator completo non puo' restituire.

Il JSON canonico UTF-8 viene serializzato interamente, limitato separatamente a
16 MiB e scritto con una sola `stdout.buffer.write`. Short-write o exception non
causano retry. Stderr e' statico e non espone payload, path o traceback;
`KeyboardInterrupt` e `SystemExit` propagano.

PR45 non persiste artifact. Le prove runtime osservano il call graph del boundary
dopo gli import e intercettano i primitivi plausibili usati da quel grafo; non
dichiarano copertura universale del filesystem o della rete Python. Gli import eager
storici sono distinti da tali chiamate runtime. La pipeline di acceptance usa byte invariati tra
PR42 -> PR43 -> PR44 -> PR45 e confronta un inventario path+SHA-256 completo prima e
dopo in una copia temporanea. Gli import eager storici del package possono caricare
definizioni di moduli non usati, ma PR45 non introduce side effect di import e non
promette isolamento da tale limite preesistente. I test sostituiscono inoltre a
runtime i simboli realmente risolti per candidate, runner, policy, approval,
filesystem e rete e richiedono zero chiamate dal boundary nominale.
