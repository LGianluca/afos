# Full smoke: captured comparison rejection, 8 September 2026

Runtime: `209961e757a60c27fe8187b6c02abeac4c432a32` (unchanged by diagnosis).
Conversation: `3468fa9d-9e77-4d02-92a2-3a8bb87e1940`.
Turn: `33896189-7958-4847-9ccb-74a49e678dc0`, attempt 1,
`a42e5616-885c-4110-9352-7183394d9f95`.
The sidebar project is a different entity:
`6596f6c5-2619-44ff-a1a2-47992c34b3fa`.

Started 15:56:41.369217, failed 15:57:21.615244 Europe/Rome;
duration 40246 ms, deadline 16:02:36.369217. No timeout or active turn
remained. API/BFF HTTP 200 delivered the failed application outcome.

| Phase | Duration ms | Result |
| --- | ---: | --- |
| Profile | 10616 | HTTP 200, stop/native stop, provenance passed, v0.2 |
| Exa | 1230 | HTTP 200, one remote search attested, three hits |
| Reader s1 | 530 | HTTP 200, READ, 10962 read/retained characters |
| Reader s2 | 395 | HTTP 200, READ then PARTIAL at aggregate cap, 9499 read/9038 retained |
| Reader s3 | 1471 | HTTP 200, PARTIAL, 12000 read/0 retained |
| Comparison | 25919 | HTTP 200, stop/native stop, Comparison schema accepted |
| Transformation/report validation | 1 | ResearchReport construction rejected: evidence_not_literal |
| Persistence | not separately measured | FAILED and attempt audit saved; invalid report not persisted |

Public reader URLs, in source order:

- https://www.finpiemonte.it/agevolazioni/linea-a-adozione-tecnologie-digitali-cybersecurity
- https://bandi.regione.piemonte.it/contributi-finanziamenti/digitalizzazione-efficientamento-produttivo-imprese-2026
- https://www.osl.it/bandi-digitalizzazione-impresa/voucher-digitalizzazione-pmi-piemonte-2026/

Comparison input was 31275 serialized bytes, below 100000; retained source
text was 20000 characters. Both model calls used DeepSeek V4 Flash through
StreamLake. Profile usage: 939 input / 562 output, USD 0.000182794178.
Comparison usage: 8461 input / 1556 output, USD 0.001025437238; reasoning 0
on both. Stop reasons do not support a truncation diagnosis. Exa actual cost
was unavailable; USD 0.007 is an estimate, not zero or an attested charge.

## Capture and unchanged replay

Capture outside Git:
`C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-capture-01`.
All required intermediates exist: validated-profile, exa-results, reader-0/1/2,
comparison-sources, fixture, schemas, manifest, request-body, response-body.bin,
model-output, http, stream, report-input, report-validation, runner-outcome.
`report.json` and `final-validation.json` correctly do not exist: construction
of the report failed before final validation/persistence. No capture error found.

Original replay through `comparison_report_probe.py --replay` wrote
`C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-replay-01`.
It verified the exact serialized request and reproduced `evidence_not_literal`
without changing the captured response. Pydantic reports root `value_error`,
`invented evidence`; the bounded audit carries the specific diagnostic code.

First rejected reference: `opportunities[0].claims[0].evidence[0]`, field
`beneficiaries`, `s1/text:1`. The model removed literal line breaks, e.g.
`le\nPMI\ne le` became `le PMI e le`. This is an exact citation violation,
not proof that the underlying statement was invented. Independent offline
inspection identified eight nonliteral references: claims 0, 1, 2, 3, 4
(both references), 7 and 8. Claims 4 reference 0 and 8 reference 0 contain
quotes literally present in s2 but incorrectly reference s1. The validator
stops at the first error; the other seven were found by separate inspection.

The prompt already explicitly requires exact passage substrings and matching
source/anchor identifiers. No contradiction or transformation/validator defect
is demonstrated. No prompt or application code change is justified by this
case; no evidence checks were relaxed.

## Offline regression and preservation

`evaluation/opportunity-research/v0/captured-comparison-rejection.json` is a
minimized fixture with unchanged source excerpts and actual model references,
plus original response/source hashes. It contains no credentials, conversation
IDs or full response. Four runner tests cover the two actual rejection patterns
and two explicitly constructed positive controls. These controls are not a
successful replay of the live output or evidence of improved model behavior.
Together with six directly related diagnostic tests: **10 passed**; Ruff passed.
The initial new fixture setup missed required `questions`; corrected before
the passing run. No full suite, provider call or runtime change was performed.

Consumed: 2 OpenRouter POST, 1 Exa POST and 1 search. Residual: **0 / 0 / 0**.
Ledger SHA256 unchanged before/after diagnosis:
`93d1d8ad025c0638bae44ad438567196b5b10b7d1657681b64115c130d767633`.
Messages, turn, database audit and capture were preserved; no grant/reset.

The demonstrated live failure is a model citation-contract violation, not a
resolved application bug. Any future experiment should isolate comparison,
transformation and report validation using these captured sources/profile
(at most one model POST, zero Exa/reader calls), after choosing a concrete
intervention to citation generation. Another identical full smoke is not
justified. No such live experiment or budget extension is authorized here.
