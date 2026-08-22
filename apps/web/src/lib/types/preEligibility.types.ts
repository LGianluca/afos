/**
 * Consumer projection of the governed v2 response returned by
 * POST /v2/pre-eligibility/dossiers.
 *
 * Field names and enum values intentionally match the Python wire contract.
 * The backend may return additional provenance fields that this UI does not
 * consume yet.
 */
export type GovernedOutcomeStatus = "COMPLETED" | "NOT_FOUND" | "BLOCKED";
export type AssuranceLevel = "PROVISIONAL" | "HUMAN_CONFIRMED" | "DUAL_REVIEWED";
export type ApprovalStatus = "APPROVED" | "PROVISIONAL" | "NOT_APPROVED";
export type AggregateState = "ELIGIBLE" | "NOT_ELIGIBLE" | "NOT_DETERMINABLE";
export type RuleState = "PASS" | "FAIL" | "UNKNOWN" | "NOT_APPLICABLE" | "CONFLICT";
export type RequirementClassification =
  | "SATISFIED"
  | "NOT_SATISFIED"
  | "INFORMATION_REQUIRED"
  | "CONFLICT_REQUIRES_REVIEW"
  | "NOT_APPLICABLE";
export type DossierActionType =
  | "ACQUIRE_MISSING_INFORMATION"
  | "RESOLVE_CONFLICTING_EVIDENCE"
  | "VERIFY_UNSATISFIED_REQUIREMENT";

export interface RuleStateCounts {
  passed: number;
  failed: number;
  unknown: number;
  not_applicable: number;
  conflict: number;
}

export interface GovernedEvaluationProjection {
  schema_version: "afos.pre-eligibility-evaluation/v1";
  case_id: string;
  applicant_id: string;
  project_id: string;
  measure_id: string;
  measure_version: string;
  as_of: string;
  aggregate_state: AggregateState;
  total_rules: number;
  evaluated_rule_ids: string[];
  missing_fact_paths: string[];
  assurance_level: AssuranceLevel;
  approval_status: ApprovalStatus;
}

export interface RequirementFindingProjection {
  rule_id: string;
  title: string;
  fact_path: string;
  state: RuleState;
  message: string;
  operational_classification: RequirementClassification;
}

export interface DossierActionProjection {
  action_type: DossierActionType;
  rule_id: string;
  fact_path: string;
}

export interface GovernedDossierProjection {
  schema_version: "afos.pre-eligibility-dossier/v1";
  dossier_id: string;
  case_id: string;
  applicant_id: string;
  project_id: string;
  evaluation_id: string;
  measure_id: string;
  measure_version: string;
  as_of: string;
  eligibility_state: AggregateState;
  total_rules: number;
  counts: RuleStateCounts;
  blocking_rule_ids: string[];
  requirements: RequirementFindingProjection[];
  available_evidence_ids: string[];
  actions: DossierActionProjection[];
  assurance_level: AssuranceLevel;
  approval_status: ApprovalStatus;
}

export interface ResolutionRecordProjection {
  schema_version: "afos.rule-pack-release-resolution-record/v1";
  measure_id: string;
  measure_version: string;
  evaluation_id: string;
  as_of: string;
  minimum_assurance_level: AssuranceLevel;
  release_id: string;
  pack_id: string;
  pack_version: string;
  assurance_level: AssuranceLevel;
  approval_status: ApprovalStatus;
}

export interface NotFoundRecordProjection {
  schema_version: "afos.rule-pack-release-not-found-record/v1";
  measure_id: string;
  measure_version: string;
  evaluation_id: string;
  as_of: string;
  minimum_assurance_level: AssuranceLevel;
  reason_code: string;
}

export type GovernedPreEligibilityOutcome =
  | {
      schema_version: "afos.registry-backed-pre-eligibility-outcome/v1";
      status: "COMPLETED";
      minimum_assurance_level: "HUMAN_CONFIRMED";
      resolution_record: ResolutionRecordProjection;
      not_found_record: null;
      evaluation: GovernedEvaluationProjection;
      dossier: GovernedDossierProjection;
      markdown: string;
      blocking_reason: null;
    }
  | {
      schema_version: "afos.registry-backed-pre-eligibility-outcome/v1";
      status: "NOT_FOUND";
      minimum_assurance_level: "HUMAN_CONFIRMED";
      resolution_record: null;
      not_found_record: NotFoundRecordProjection;
      evaluation: null;
      dossier: null;
      markdown: null;
      blocking_reason: null;
    }
  | {
      schema_version: "afos.registry-backed-pre-eligibility-outcome/v1";
      status: "BLOCKED";
      minimum_assurance_level: "HUMAN_CONFIRMED";
      resolution_record: null;
      not_found_record: null;
      evaluation: null;
      dossier: null;
      markdown: null;
      blocking_reason: "GOVERNED_WORKFLOW_BLOCKED";
    };
