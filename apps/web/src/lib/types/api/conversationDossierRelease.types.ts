export type ReleaseConversationDossierRequest = {
  idempotency_key: string; review_id: string; content_sha256: string; notes: string; human_confirmed: true;
};
export type ConversationDossierRelease = {
  release_id: string; evaluation_id: string; review_id: string; review_revision: number;
  content_sha256: string; export_sha256: string; filename: string; notes: string; human_confirmed: true;
  actor_user_id: string; actor_display_name: string; created_at: string;
};
export type ConversationDossierReleases = {
  items: (ConversationDossierRelease & { download_available: boolean })[];
  next_cursor: string | null; review_id: string | null; content_sha256: string; can_release: boolean;
};
export type ConversationDossierFile = {
  filename: string; media_type: "text/html;charset=utf-8"; content: string; export_sha256: string;
};
