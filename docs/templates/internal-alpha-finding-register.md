# Internal alpha finding register

Copy this template into the evidence package. One row is required for every
finding, including findings closed as not reproducible.

| ID | Area | Severity | Reproducibility | Preconditions | Steps | Expected | Actual | Evidence | Disposition | Owner | Verified |
|---|---|---|---|---|---|---|---|---|---|---|---|
| IA-001 | upload / navigation / evaluation / UX / accessibility / performance / operations | P0/P1/P2/P3 | always / intermittent / once / not reproducible |  | 1. |  |  |  | open / fixed / deferred / rejected |  |  |

## Severity rules

- P0: blocks authorized use, leaks data, or invalidates a governed result.
- P1: materially breaks a core workflow or creates a serious regression.
- P2: workaround exists and no boundary is affected.
- P3: cosmetic or low-impact improvement.

An item marked fixed requires a rerun of the original steps and a linked
verification result. An item marked deferred requires a rationale, owner, and
target release. Do not put credentials, cookies, tokens, signed URLs, or
uncontrolled customer data in evidence.
