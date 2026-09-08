# Comparison v2: typed facts and conservative temporal classification

PR #74; base `68788d316c9d6c3422d6239d69dd971c9a1014b3`.
Evidence: external `evidence-catalog-comparison-01`, 8 September 2026.
That v1/v0.3 call resolved all 9 references correctly but returned OPEN without
an official temporal_status claim, before the documented Linea A opening.
Its report rejection remains `unverified_temporal_status`; no output repair.

## Scope and contract

Internal schema becomes `afos.opportunity-comparison/v2`, prompt
`opportunity-comparison-v0.4`. Catalog v1 and evidence_ids stay unchanged.
Public/persisted `afos.opportunity-research/v0`, source acquisition, identity,
DB, UI and report validators are unchanged. No new dependencies or runtime edits.

The model extracts facts, not temporal status. Each opportunity contains:

- Atomic claims for measure, authority, territory, investment, support, amounts,
  relevance and conditions. One proposition per claim is an explicit drafting
  and review requirement, not a general deterministic language check.
- Required beneficiaries object: categories, requirements, limitations and
  coverage (`INCOMPLETE` or model-assessed `EXTRACTED`). Lists can be empty;
  emptiness does not assert that requirements do not exist. Missing object keys
  fail the schema; omitted natural-language requirements need semantic review.
- Required temporal object: separate nullable opening/closing dates, each with
  local_date and its own evidence_ids; separate suspensions, early_closures,
  conditions and conflicts, plus unresolved. No model temporal_status field.
- Questions for missing/unverified information. SOURCE_FACT/INFERENCE still
  require evidence. Unknown dates use null; unverifiable prose uses UNVERIFIED
  or is omitted. The aggregate maximum remains 14 public facts per opportunity.

Dates have day precision in Europe/Rome. Supported source tokens are ISO
YYYY-MM-DD, numeric day/month/year or day + Italian month name + year. A date
must occur in every excerpt selected for that date; otherwise AFOS rejects it
as `date_not_in_selected_evidence`. No quote copying, fuzzy normalization,
cross-source search or fallback to another claim's evidence. Unsupported formats
remain unknown rather than guessed. Hours are not classified by this minimal
contract; same-day operation is never inferred.

This token check does NOT prove that a date is the opening rather than closing,
belongs to the correct measure/line, is current, or relates to a specific clause.
Those extraction judgments remain with the model and human review. No general
NLI/semantic validator is claimed.

## Server decision and public mapping

The decision is reproducible from the extracted typed facts and server as_of,
subject to the stated semantic extraction limits:

| Extracted situation | Server result |
| --- | --- |
| Explicit unresolved contradictions | CONFLICT; existing report validator still requires two distinct valid temporal evidence triples; contradiction itself requires review |
| Unresolved context, suspensions, early closures or temporal conditions | UNKNOWN |
| Opening later than closing | UNKNOWN |
| Official opening strictly after the Rome reference day, without the above ambiguity | OFFICIALLY_ANNOUNCED |
| Compatible current window, same-day opening, elapsed closing, absent/unofficial date | UNKNOWN |

This narrow implementation never derives OPEN or CLOSED from dates. A future
opening therefore cannot become OPEN, and a compatible window cannot attest
operation. Lists empty/unresolved=false are model extraction assessments, not
proof that the source contains no other conditions.

Opening and closing become separate source facts with their exact resolved
Evidence. For OFFICIALLY_ANNOUNCED the grounded opening-date fact itself is
mapped to the existing public temporal_status evidence role. It is not a new
invented claim asserting OPEN or a duplicated claim inserted to bypass validation.
Its text states the documented date and day precision; state comes from the
server decision. Conflicts similarly map actual extracted contradictory facts,
without manufacturing a contradiction from two arbitrary IDs.

Beneficiary requirements and restrictions become separately labelled public
beneficiaries claims. Temporal qualifications each become separate conditions
claims. This preserves public compatibility without losing the structured roles
in the report's text. Coverage INCOMPLETE makes the report PARTIAL;
EXTRACTED is not a semantic certification. Existing catalog omissions also do so.

## Reference time and persistence

The v1 capture already sent explicit as_of, but successful comparison metadata
had not retained that value for the ordinary research audit. v2 freezes one
aware datetime before comparison and uses it in both request and derivation.
It saves the same ISO value as research_as_of in comparison audit, including
provider/schema/resolution failures. Existing orchestrator/repository persistence
stores that research/provider audit unchanged; no DB migration is needed.
Successful comparison also adds that timestamp to the persisted public report
limitations so the reference time remains visible when the report is exported.
Legacy reports remain readable without a newly required property; their
started_at is not silently presented as a captured comparison as_of.

Temporal decision status/reason and model-assessed beneficiary coverage are
recorded in the bounded audit. They attest the deterministic rule applied, not
semantic correctness or actual sportello operation.

## Regression evidence and limitations

`captured-semantic-rejection.json` is minimized from the real v1 response and
selected excerpts, with original hashes. The draft and excerpt text are not
changed. `synthetic-semantic-comparison.json` and constructed v2 test outputs are
explicitly synthetic; they do not demonstrate model improvement.

| Captured problem | Automated check | Semantic review still required |
| --- | --- | --- |
| OPEN before future opening | v2 rejects model-supplied temporal_status; future official date derives announcement or UNKNOWN, never OPEN; Rome midnight boundary tested | Date's role, line identity, official-source relevance and omitted qualifications |
| Closing unsupported by selected excerpt | Actual selected excerpt lacks the closing date token and is rejected; explicit adequate selection is a separate synthetic control | Same token elsewhere in a valid excerpt can refer to another fact; suspension exceptions must still be retained |
| Beneficiary conditions omitted | Required schema groups and separate mapping tested; INCOMPLETE is partial | Active production and mid-cap-only-green omissions are marked in the captured example; empty lists/EXTRACTED cannot prove completeness |
| Correct but irrelevant IDs | Exact resolution retained, fields restricted and prompt requires field-specific support | Header reference does not establish administrative role or beneficiary territory; deterministic acceptance is explicitly tested as NOT semantic certification |

Tests also preserve SOURCE_FACT/UNVERIFIED, official provenance, distinct
CONFLICT evidence, public limits, payload limits on both adapters, and audit
serialization of as_of on success/failure. No weakening of report validation.

Historical v1/v0.3 method is frozen in `scripts/legacy_comparison_v1.py` for
explicit offline replay only, beside v0.2. Production has no legacy fallback.
`semantic_comparison_offline.py --capture <v1-capture> --output <new-dir>` checks
exact historical request bytes and unchanged response through that frozen
contract, reproducing the original report rejection. It then constructs an
explicitly synthetic v2 example from the same catalog, separately extracts
opening/closing, beneficiary requirements/green restriction and suspension
conditions, and checks report plus exact request/response replay.

Offline result in ignored `artifacts/semantic-comparison-offline-01/summary.json`:
original response SHA256
`4e7d095230d816a96582eccee83d949b6bee3cc0afea41be697e36a7b5fb3b44`;
historical `unverified_temporal_status` preserved. Synthetic v2 is PARTIAL /
UNKNOWN, with as_of retained in report and audit; request 44470 bytes. Catalog
still has 18 entries and 1939 omitted s1 characters. The available closing and
suspension evidence is explicitly selected in this synthetic example. No live
inference, discovery, source acquisition or grant was performed.

Verification: 176 targeted API cases (research, semantic/evidence contract, both
adapters), 181 boundaries, 11 probe + 4 capture + 5 harness. Ruff API/scripts and
pr-ready api/harness/docs. Full API/PostgreSQL and web CI remain the gate on the
published HEAD; no duplicated local full suite or continuous CI polling.

## Future isolated comparison (prepared, NOT executed)

Budget remains zero. A new live experiment requires separate authorization and
one explicit OpenRouter grant; do not reuse/reset the consumed v1 grant or its
capture directory. No runtime application update, profile/discovery/source
acquisition, conversation turn or second inference is part of this procedure.

After candidate CI is green and a new experiment is separately authorized,
preflight from the clean candidate checkout with its Python environment:

```powershell
python scripts/comparison_report_probe.py `
  --expected-head CANDIDATE_SHA `
  --captured-inputs 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\evidence-catalog-comparison-01' `
  --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json' `
  --ledger 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json' `
  --epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0 `
  --output 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\semantic-comparison-v2-01'
```

No --execute-once means no request. Loading this isolated v1 capture checks its
fixture sources against the catalog actually sent (hashes/positions/UUID), not
against an invented replacement. Execution, only when separately authorized,
adds --execute-once once and uses a new as_of/catalog namespace. OnePost,
exclusive owner lock, durable external output directory, existing persistent
ledger and zero-retry transport cap the run to one OpenRouter POST. DeepSeek
via StreamLake only, 4000 output tokens, zero Exa/search/source network calls.
At zero budget execution refuses before creating the capture or sending.

Preserve schema/catalog/input/output/audit. Replay at the same captured candidate
with --replay <new-capture> --output <new-replay-dir>. Review every typed date's
role and every claim against its selected excerpts, especially requirements,
exceptions, line identity and authority. Do not retry a failed call; analyze the
received output offline. No merge or deploy authorization is implied.
