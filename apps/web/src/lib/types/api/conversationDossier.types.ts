import type { ConversationEvaluationRead } from "./conversationEvaluation.types";
import type { DossierActionProjection, RequirementFindingProjection } from "../preEligibility.types";

export type DossierReviewDecision = "REVIEWED" | "CHANGES_REQUESTED";
export type ConversationDossierContent = {
  schema_version: "afos.conversation-dossier/v1";
  dossier_id: string; project_id: string; dossier_sha256: string; as_of: string;
  evaluation: ConversationEvaluationRead;
  requirements: (RequirementFindingProjection & {
    rule_version: string; reason_code: string;
    normative_references: { source_id: string; source_version: string; locator: string }[];
    used_evidence_ids: string[]; applicability_evidence_ids: string[]; conflicting_evidence_ids: string[];
  })[];
  evidence_inventory: { evidence_id: string; fact_path: string; source_type: string;
    document_id: string | null; document_version: string | null; extraction_method: string }[];
  actions: DossierActionProjection[];
  limitations: string[];
};
export type ConversationDossierReview = {
  review_id: string; evaluation_id: string; revision: number; content_sha256: string;
  decision: DossierReviewDecision; notes: string; human_confirmed: true;
  actor_user_id: string; actor_display_name: string; created_at: string;
};
export type ConversationDossierRead = {
  content: ConversationDossierContent; content_sha256: string; revision: number;
  review_state: "UNREVIEWED" | DossierReviewDecision;
  latest_review: ConversationDossierReview | null; can_review: boolean;
};
export type ReviewConversationDossierRequest = {
  idempotency_key: string; expected_revision: number; content_sha256: string;
  decision: DossierReviewDecision; notes: string; human_confirmed: true;
};
export type ConversationDossierReviewHistory = { items: ConversationDossierReview[]; next_cursor: string | null };
