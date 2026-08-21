import type { PreEligibilityCaseSnapshot } from "./caseSnapshot.types";

export interface LegacyPreEligibilityRequest {
  schema_version: "afos.pre-eligibility-api-request/v0";
  snapshot: PreEligibilityCaseSnapshot;
}

export interface GovernedPreEligibilityRequest {
  schema_version: "afos.pre-eligibility-api-request/v1";
  snapshot: PreEligibilityCaseSnapshot;
}

/** Legacy endpoint is retained for transport compatibility only. */
export interface LegacyPreEligibilityOutcome {
  schema_version: "afos.registry-backed-pre-eligibility-outcome/v0";
  status: "COMPLETED" | "NOT_FOUND" | "BLOCKED";
  resolution_record: unknown | null;
  not_found_record: unknown | null;
  evaluation: unknown | null;
  dossier: unknown | null;
  markdown: string | null;
  blocking_findings: { reason_code: string; message: string }[];
}
