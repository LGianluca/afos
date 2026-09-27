export type ConversationRead = {
  conversation_id: string; project_id: string; organization_id: string;
  workspace_id: string; created_by_user_id: string; created_at: string;
};
export type MessageRead = {
  message_id: string; conversation_id: string; sequence: number;
  role: "user" | "assistant" | "tool"; content: string;
  created_by_user_id: string | null; created_at: string;
};
export type TurnRead = {
  intent: "conversation" | "opportunity_research"; report_available: boolean;
  turn_id: string; conversation_id: string; input_message_id: string;
  input_sequence: number; status: "PENDING" | "RUNNING" | "SUCCEEDED" | "FAILED";
  created_at: string; updated_at: string; deadline_at: string;
  attempt_count: number; error_code: string | null;
  research_report_turn_id?: string | null;
  research_opportunity_index?: number | null;
};
export type ResearchFocus = {
  research_report_turn_id: string;
  research_opportunity_index: number | null;
};
export type Page<T> = { items: T[]; next_cursor: string | null };
export type TurnList = Page<TurnRead> & {
  generation_available: boolean; research_available: boolean;
  generation_blocked_by_budget?: boolean; research_blocked_by_budget?: boolean;
};

export type ResearchReport = {
  schema_version: "afos.opportunity-research/v0";
  status: "NEEDS_INFORMATION" | "COMPLETED" | "PARTIAL";
  profile: { facts: { field: string; value: string; nature: string; message_id: string; quote: string }[] };
  started_at: string; finished_at: string; missing_information: string[];
  opportunities: { temporal_status: string; questions: string[]; claims: {
    field: string; text: string; nature: string;
    evidence: { source_id: string; anchor: string; quote: string }[];
  }[] }[];
  hits: { url: string; title: string }[];
  sources: { source_id: string; requested_url: string; final_url: string; title: string;
    acquired_at: string; status: string; limitation: string; official_basis: string;
    passages: { anchor: string; text: string }[] }[];
  limitations: string[]; notice: string;
};

