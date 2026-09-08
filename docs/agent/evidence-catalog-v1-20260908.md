# Evidence catalog v1: implementation and isolated comparison procedure

PR #74; based on handoff `6419a2f` and captured-rejection regressions `2b65e505`.
Development branch: `feat/pr74-evidence-catalog`. Runtime/worktrees preserved.

## Contract

Public/persisted `afos.opportunity-research/v0` is unchanged. No migration, UI,
DB, source reader, discovery, eligibility engine or runtime configuration change.
Both OpenRouter and OpenAI use shared `ResearchDrafting.compare`:

1. Build `afos.evidence-catalog/v1` from the retained Source/Passage snapshots.
2. Send source metadata, bounded catalog, profile and as_of. Prompt is
   `opportunity-comparison-v0.3`; internal `afos.opportunity-comparison/v1`
   requires `schema_version` and claims containing `evidence_ids`, without
   independent quote/source/anchor fields. Extra fields are rejected.
3. Resolve IDs only against this invocation's catalog and reconstruct the
   existing Comparison/Evidence objects before ResearchReport validation.

Each invocation creates a UUID namespace. Within that namespace generation is
fully deterministic: ID hashes catalog version, run ID, source ID, snapshot
SHA256, passage anchor and Python character offsets `[start,end)`. Snapshot
SHA256 covers the complete Source, including acquired_at, original byte hash,
extractor, retained text, status and provenance. IDs change between executions
or content/provenance versions. Catalog and UUID are captured for exact replay.

Resolution rebuilds the catalog from the same snapshots and rejects unknown or
foreign IDs, duplicate selections, ambiguous sources/anchors, altered mappings,
positions, versions or unavailable sources. No fuzzy matching, cross-source
quote search, legacy drafting fallback or silent attribution repair exists in
production. A rejected comparison may yield the existing source-only PARTIAL;
none of its claims are promoted to the report.

## Context, limits and semantic boundary

Max 1600 original characters per excerpt, 64 entries and 32000 total excerpt
characters including overlap. Pack contiguous units ending at `.`, `!` or `?`
and whitespace/end; preserve all characters, newlines and offsets. Newlines
alone and semicolons do not split a unit. Adjacent windows overlap one whole
unit where it fits. An oversized unit is omitted whole; no character slicing
is used to manufacture a shortened citation. No redundant final tail window.

This is a deterministic punctuation heuristic, not a linguistic parser. A legal
condition can span more than one sentence/window; abbreviations can look like
boundaries. The model must inspect context, conditions and exceptions and use
multiple excerpts or UNVERIFIED/questions when adequate evidence is unavailable.
Exact ID resolution cannot establish semantic entailment, current applicability,
measure identity, completeness or a real contradiction. These checks remain
with model drafting and human review. The prompt states this explicitly.

Per-passage coverage exposes retained/omitted characters. Only READ/PARTIAL
sources provide entries; exhausted/unavailable sources remain visible as source
metadata. Any catalog omission marks the report PARTIAL with a limitation.
Original acquisition limitations remain. Payload overflow is rejected without
truncation or inference: OpenRouter retains its full serialized-byte check
before reservation; OpenAI now checks the full SDK JSON body encoding before
constructing its client, with wire-byte regression coverage. Both caps are
100000 bytes; catalog character limits are not a substitute for these checks.

The existing SOURCE_FACT/INFERENCE evidence requirement, UNVERIFIED option,
official temporal evidence and distinct-triple CONFLICT validator are unchanged.
Two IDs resolving to the same triple still cannot satisfy CONFLICT. Two distinct
triples are necessary, never proof of semantic contradiction. Deadlines,
cancellation and late-result rejection are unchanged.

## Offline evidence and verification

Original capture and original replay remain untouched outside Git. The
historical response is never rewritten or adapted to the new schema.
`scripts/legacy_comparison_v02.py` freezes only the old comparison method for
explicit offline historical replay. Production has no legacy response fallback.
New captures identify schema/prompt/catalog; replay rejects unknown contracts.

`scripts/evidence_catalog_offline.py --capture <original-capture> --output <new-dir>`
uses MockTransport only, no credentials/ledger/profile/discovery/reader network.
It checks the historical serialized request byte-for-byte and feeds the original
response through the old contract: still rejected as `evidence_not_literal`.
It then builds a **synthetic, non-model-produced** v1 output selecting entries
from s1 and s2, resolves and validates the report, rejects foreign-execution IDs,
and replays the new serialized request exactly. This does not prove improved
live model behavior or semantic support.

Final audit: local ignored `artifacts/evidence-catalog-offline-03/summary.json`:

- Both original regression spans are covered in the correct source entries.
- 18 entries; s1 retains 10962 characters, 1939 omitted from catalog;
  s2 retains 9038, zero omitted; s3 has zero retained passages.
- New complete OpenRouter request: 38842 bytes, below 100000.
- Source artifact SHA256:
  `ed0e314f5d5487a3e158df6f690d2a4bb501533731bf1fbeec7d84805de5069b`.
- Original response SHA256:
  `cfc41cdc322a2c69f7a7837a5926fedf76aece7044e6afee2d0df90c3cd4edfa`.
- Ledger SHA256 unchanged:
  `93d1d8ad025c0638bae44ad438567196b5b10b7d1657681b64115c130d767633`.
- 160 targeted API tests: research, both adapters and evidence catalog.
- 181 boundary tests; 10 probe, 4 synthetic capture and 5 harness tests.
- Ruff API/scripts and diff checks. No duplicated local full suite.

Full API/PostgreSQL and web CI remain the publication gate on the delivered
HEAD; local targeted results do not certify those gates. No live inference,
Exa, grants, runtime changes, merge or deploy performed. Remaining budget is 0.

## Prepared isolated live procedure (NOT executed)

Only after distinct explicit authorization for **one** OpenRouter POST and its
existing ledger allocation; this change does not grant/reset budget. Use the
published candidate HEAD with green CI, a clean development checkout and its
Python environment. Do not apply/restart the runtime, send a conversation turn,
repeat profile/discovery or read external source URLs.

PowerShell, from the candidate checkout (replace SHA with the exact delivered
commit). The following is **preflight only**, without `--execute-once`:

```powershell
python scripts/comparison_report_probe.py `
  --expected-head CANDIDATE_SHA `
  --captured-inputs 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\full-research-capture-01' `
  --config 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\config.json' `
  --ledger 'C:\Users\lammi\Desktop\Projects\YepaResearch\afos-openrouter-provider-v0\artifacts\openrouter-smoke\resume-8e2a970\budget.json' `
  --epoch 8e2a970ade3ed052fe09caa4090b564715cd46f0 `
  --output 'C:\Users\lammi\AppData\Local\AFOS\openrouter-dev\evidence-catalog-comparison-01'
```

A future authorized execution adds `--execute-once` once. The target directory
must be new, external to Git; never remove it to retry. The probe loads the
captured validated profile/hits/retained sources, checks fixture/source equality,
uses a new as_of and catalog namespace, then performs only comparison,
resolution, report construction and final validators. Preceding runner phases
are fixed local stubs. No Exa/reader client is invoked. Existing configuration
is read, not changed. DeepSeek V4 Flash 0423, StreamLake only, 4000 comparison
tokens, no tools/web search/fallback/retry. OnePost plus CaptureTransport enforce
one comparison POST; the existing persistent ledger is mandatory. At zero
budget execution stops without sending or creating a capture directory.

Review manifest/fixture/catalog/schema, exact request, raw response/model-output,
outcome/report diagnostics, HTTP and stream integrity. Invalid IDs must produce
rejection/source-only PARTIAL; a valid report still needs semantic review. New
capture replay uses `comparison_report_probe.py --expected-head CANDIDATE_SHA
--replay <new-capture> --output <another-new-external-dir>` at that same HEAD.
Do not retry any failure. This is not an end-to-end acquisition/persistence smoke.
