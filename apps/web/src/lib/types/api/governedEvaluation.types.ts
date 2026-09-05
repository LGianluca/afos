/** Generated from the PR65A OpenAPI contract snapshot. Do not hand-expand it. */
export type GovernedTypedValue =
  | { type: "string"; value: string }
  | { type: "boolean"; value: boolean }
  | { type: "integer"; value: number }
  | { type: "decimal"; value: string }
  | { type: "date"; value: string };

export type GovernedExpectedValue = GovernedTypedValue | GovernedTypedValue[] | null;
export type GovernedValueType = "string" | "boolean" | "integer" | "decimal" | "date";
export type GovernedFactRole = "APPLICABILITY" | "REQUIREMENT";
export type GovernedEvidenceMode = "REQUIRED" | "OPTIONAL" | "FORBIDDEN";
export type GovernedOperator = "equals" | "not_equals" | "exists" | "in" | "gte" | "lte";
export type GovernedSourceType = "DOCUMENT" | "HUMAN_DECLARATION" | "OFFICIAL_REGISTRY";
export type GovernedExtractionMethod = "HUMAN_DECLARED" | "DOCUMENT_EXTRACTED" | "HUMAN_VERIFIED" | "REGISTRY_IMPORTED";

export interface GovernedEvidenceRequirementRead {
  source_type: GovernedSourceType;
  extraction_method: GovernedExtractionMethod;
}
export interface GovernedFactBindingRead {
  role: GovernedFactRole;
  operator: GovernedOperator;
  expected: GovernedExpectedValue;
  evidence_mode: GovernedEvidenceMode;
  evidence_requirements: GovernedEvidenceRequirementRead[];
}
export interface GovernedFormFieldRead {
  fact_id: string;
  value_type: GovernedValueType;
  bindings: GovernedFactBindingRead[];
}
export interface GovernedEvaluationFormRead {
  measure_id: string;
  measure_version: string;
  rule_pack_id: string;
  rule_pack_version: string;
  fields: GovernedFormFieldRead[];
}
export interface GovernedEvidenceInput { document_id: string; page: number; }
export interface GovernedFactInput { fact_id: string; value: GovernedTypedValue; evidence?: GovernedEvidenceInput; }
export interface GovernedEvaluationRequest { facts: GovernedFactInput[]; }
export interface GovernedEvaluationRead {
  snapshot_id: string;
  snapshot_sha256: string;
  measure_id: string;
  measure_version: string;
  rule_pack_id: string;
  rule_pack_version: string;
  outcome: "ELIGIBLE" | "NOT_ELIGIBLE" | "NOT_DETERMINABLE";
  reason_codes: string[];
  missing_fact_paths: string[];
}
