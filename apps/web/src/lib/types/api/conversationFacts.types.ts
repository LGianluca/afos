export type FactProposal = {
  report_turn_id: string; profile_fact_index: number; report_finished_at: string;
  value: string; nature: "USER_DECLARED" | "INFERRED";
  message_id: string; message_sequence: number; quote: string;
  declared_by_user_id: string; declared_by_name: string; declared_at: string;
};
export type FactRevision = {
  revision_id: string; conversation_id: string; field_key: string; revision: number;
  action: "CONFIRM" | "REVOKE"; value: string | null;
  actor_user_id: string; actor_display_name: string; created_at: string;
  reviewed_message_sequence: number; source_report_turn_id: string | null;
  source_message_id: string | null; source_profile_index: number | null;
  provenance: {
    kind: "MANUAL" | "PROFILE" | "CORRECTED_PROFILE" | "REVOKED";
    proposal_value: string | null; proposal_nature: "USER_DECLARED" | "INFERRED" | null;
    quote: string | null; report_sha256: string | null; message_sha256: string | null;
    declared_by_user_id: string | null; declared_by_name: string | null; declared_at: string | null;
  };
};
export type FactField = {
  field_key: string; label: string; value_type: "text" | "decimal";
  state: "MISSING" | "PROPOSED" | "DIFFERING_PROPOSALS" | "CONFIRMED" | "REVIEW";
  current: FactRevision | null; proposals: FactProposal[]; omitted_proposals: number;
};
export type FactSheet = {
  conversation_id: string; message_sequence: number; can_edit: boolean; fields: FactField[];
  reports_truncated: boolean; excluded_proposals: number;
};
export type FactChange = {
  idempotency_key: string; expected_revision: number; expected_message_sequence: number;
  action: "CONFIRM" | "REVOKE"; value: string | null;
  proposal_report_turn_id: string | null; proposal_fact_index: number | null;
};
export type FactHistory = { items: FactRevision[]; next_cursor: string | null };
