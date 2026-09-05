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
  turn_id: string; conversation_id: string; input_message_id: string;
  input_sequence: number; status: "PENDING" | "RUNNING" | "SUCCEEDED" | "FAILED";
  created_at: string; updated_at: string; deadline_at: string;
  attempt_count: number; error_code: string | null;
};
export type Page<T> = { items: T[]; next_cursor: string | null };
export type TurnList = Page<TurnRead> & { generation_available: boolean };
