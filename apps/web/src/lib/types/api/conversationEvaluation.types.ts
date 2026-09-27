import type { FactRevision, FactSheet } from "./conversationFacts.types";

export type ConversationPack = {
  measure_id: string; measure_version: string; rule_pack_id: string;
  rule_pack_version: string; selection_sha256: string;
};
export type EvaluationValueType = "string" | "boolean" | "integer" | "decimal" | "date";
export type ConversationEvaluationForm = {
  pack: ConversationPack;
  fields: { fact_id: string; value_type: EvaluationValueType; accepts_declaration: boolean;
    conditions: string[]; evidence_requirements: string[] }[];
  fact_sheet: FactSheet; context_sha256: string;
};
export type ConversationMapping = { fact_id: string; field_key: string; revision_id: string; value: string };
export type EvaluateConversationRequest = {
  idempotency_key: string; pack_sha256: string; context_sha256: string;
  human_confirmed: true; mappings: ConversationMapping[];
};
export type ConversationEvaluationSummary = {
  evaluation_id: string; conversation_id: string; actor_user_id: string;
  actor_display_name: string; created_at: string; pack: ConversationPack; snapshot_sha256: string;
  outcome: "ELIGIBLE" | "NOT_ELIGIBLE" | "NOT_DETERMINABLE";
  reason_codes: string[]; missing_fact_paths: string[];
};
export type ConversationEvaluationRead = ConversationEvaluationSummary & {
  context_sha256: string;
  mappings: { fact_id: string; value_type: EvaluationValueType; value: string; source: FactRevision }[];
  rule_results: { rule_id: string; state: "PASS" | "FAIL" | "UNKNOWN" | "NOT_APPLICABLE" | "CONFLICT";
    reason_code: string; message: string }[];
};
export type ConversationEvaluationHistory = { items: ConversationEvaluationSummary[]; next_cursor: string | null };
