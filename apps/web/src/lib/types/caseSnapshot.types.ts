export type ISODate = string;
export type SHA256 = string;

export type FactValue =
  | { type: "string"; value: string }
  | { type: "boolean"; value: boolean }
  | { type: "integer"; value: number }
  | { type: "decimal"; value: string }
  | { type: "date"; value: ISODate };

export type EvidenceSourceType =
  | "DOCUMENT"
  | "HUMAN_DECLARATION"
  | "OFFICIAL_REGISTRY";
export type ExtractionMethod =
  | "HUMAN_DECLARED"
  | "DOCUMENT_EXTRACTED"
  | "HUMAN_VERIFIED"
  | "REGISTRY_IMPORTED";

export interface EvidenceRef {
  evidence_id: string;
  source_id: string;
  source_type: EvidenceSourceType;
  document_id: string | null;
  document_version: string | null;
  page: number | null;
  locator: string | null;
  extraction_method: ExtractionMethod;
}

export interface Observation {
  value: FactValue | null;
  evidence: EvidenceRef;
  observed_at: string;
  effective_date: ISODate | null;
  observation_version: string;
}

export interface Fact {
  path: string;
  observations: Observation[];
}

export interface CaseDocument {
  document_id: string;
  document_version: string;
  document_type: string;
  media_type: string;
  content_sha256: SHA256;
  received_at: string;
  source_label: string;
}

export interface ExpectedCaseFact {
  rule_id: string;
  rule_version: string;
  fact_path: string;
  value_type: "string" | "boolean" | "integer" | "decimal" | "date";
  fact_roles: ("APPLICABILITY" | "REQUIREMENT")[];
}

/** Exact wire shape of apps/api PreEligibilityCaseSnapshot. */
export interface PreEligibilityCaseSnapshot {
  schema_version: "afos.pre-eligibility-case-snapshot/v0";
  contract_version: "afos.pre-eligibility-case-intake/v0";
  case_id: string;
  applicant_id: string;
  project_id: string;
  measure_id: string;
  measure_version: string;
  pack_id: string;
  pack_version: string;
  pack_semantic_sha256: SHA256;
  pack_effective_from: ISODate;
  pack_effective_to: ISODate | null;
  as_of: ISODate;
  prepared_at: string;
  prepared_by: string;
  document_catalog: CaseDocument[];
  facts: { facts: Fact[] };
  evaluation_context: { as_of: ISODate; evaluation_id: string };
  expected_fact_catalog: ExpectedCaseFact[];
  present_fact_paths: string[];
  missing_fact_paths: string[];
  document_catalog_sha256: SHA256;
  fact_set_sha256: SHA256;
  case_snapshot_sha256: SHA256;
}
