import type {
  DocumentRead,
  DossierRead,
} from "@/lib/types/api/intake.types";
import type {
  DocumentMetadataView,
  DossierView,
} from "@/lib/types/viewModels.types";

export function toDossierView(value: DossierRead): DossierView {
  return {
    id: value.dossier_id,
    projectId: value.project_id,
    name: value.display_name,
    status: value.status,
    updatedAt: value.updated_at,
  };
}

export function toDocumentMetadataView(value: DocumentRead): DocumentMetadataView {
  return {
    id: value.document_id,
    dossierId: value.dossier_id,
    name: value.display_name,
    mediaType: value.media_type,
    byteSize: value.byte_size,
    status: value.status,
    updatedAt: value.updated_at,
  };
}
