import type { ISODateTime, UUID } from "./auth.types";
import type { CursorPage } from "./tenancy.types";

export type DossierStatus = "ACTIVE" | "ARCHIVED";
export type DocumentStatus = "UPLOADING" | "AVAILABLE" | "QUARANTINED" | "FAILED" | "ARCHIVED";

export interface CreateDossierRequest {
  display_name: string;
}

export interface UpdateDossierRequest {
  display_name: string;
}

/** Upload metadata used to request a server-owned upload instruction. */
export interface InitializeDocumentUploadRequest {
  display_name: string;
  media_type: string;
  byte_size: number;
  sha256_digest: string;
}

export interface DocumentUploadRead {
  document: DocumentRead;
  upload_url: string;
  upload_method: "PUT";
  upload_headers: Record<string, string>;
  upload_expires_at: ISODateTime;
}

export interface DocumentDownloadRead {
  document: DocumentRead;
  download_url: string;
  download_expires_at: ISODateTime;
}

export interface DossierRead {
  dossier_id: UUID;
  organization_id: UUID;
  workspace_id: UUID;
  project_id: UUID;
  display_name: string;
  status: DossierStatus;
  created_by_user_id: UUID;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface DocumentRead {
  document_id: UUID;
  organization_id: UUID;
  workspace_id: UUID;
  project_id: UUID;
  dossier_id: UUID;
  display_name: string;
  media_type: string;
  byte_size: number;
  sha256_digest: string;
  status: DocumentStatus;
  revision: number;
  created_by_user_id: UUID;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export type DossierList = CursorPage<DossierRead>;
export type DocumentList = CursorPage<DocumentRead>;
