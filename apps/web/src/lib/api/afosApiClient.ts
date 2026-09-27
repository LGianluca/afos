import type { ConversationRead, MessageRead, TurnRead, TurnList, Page, ResearchReport, ResearchFocus } from "@/lib/types/api/conversations.types";
import type { FactChange, FactHistory, FactRevision, FactSheet } from "@/lib/types/api/conversationFacts.types";
import type { ConversationEvaluationForm, ConversationEvaluationHistory, ConversationEvaluationRead, EvaluateConversationRequest } from "@/lib/types/api/conversationEvaluation.types";
import type { ConversationDossierRead, ConversationDossierReview, ConversationDossierReviewHistory, ReviewConversationDossierRequest } from "@/lib/types/api/conversationDossier.types";
import type { ConversationDossierFile, ConversationDossierRelease, ConversationDossierReleases, ReleaseConversationDossierRequest } from "@/lib/types/api/conversationDossierRelease.types";
import { browserAttemptTimeoutMs, GENERATION_INTENT_HEADER } from "./attemptTimeout.ts";
import type {
  LoginRequest,
  LoginResponse,
  RegistrationRequest,
  UserRead,
} from "@/lib/types/api/auth.types";
import type {
  ApiErrorResponse,
  HealthResponse,
} from "@/lib/types/api/system.types";
import type {
  OrganizationList,
  WorkspaceList,
} from "@/lib/types/api/tenancy.types";
import type {
  CreateProjectRequest,
  ProjectList,
  ProjectRead,
  UpdateProjectRequest,
} from "@/lib/types/api/projects.types";
import type {
  CreateDossierRequest, DossierList, DossierRead, DocumentList, DocumentRead,
  DocumentDownloadRead, DocumentUploadRead, InitializeDocumentUploadRequest,
  UpdateDossierRequest,
} from "@/lib/types/api/intake.types";
import type {
  GovernedEvaluationFormRead,
  GovernedEvaluationRead,
  GovernedEvaluationRequest,
} from "@/lib/types/api/governedEvaluation.types";

const API_PREFIX = "/api/afos";

export class AfosHttpError extends Error {
  readonly status: number;
  readonly payload?: ApiErrorResponse;

  constructor(
    status: number,
    payload?: ApiErrorResponse,
  ) {
    super(payload?.message ?? `AFOS API request failed (${status})`);
    this.name = "AfosHttpError";
    this.status = status;
    this.payload = payload;
  }
}

export type MutationErrorState = {
  kind: "VALIDATION" | "UNAUTHORIZED" | "FORBIDDEN" | "NOT_FOUND" | "CONFLICT" | "TOO_LARGE" | "UNSUPPORTED_MEDIA" | "INTERNAL" | "UNAVAILABLE" | "UNEXPECTED";
  message: string;
  retryable: boolean;
};

const MUTATION_ERRORS: Record<number, MutationErrorState> = {
  400: { kind: "VALIDATION", message: "I dati inseriti non sono validi.", retryable: false },
  401: { kind: "UNAUTHORIZED", message: "La sessione è scaduta. Accedi di nuovo.", retryable: false },
  403: { kind: "FORBIDDEN", message: "Non hai i permessi per completare questa operazione.", retryable: false },
  404: { kind: "NOT_FOUND", message: "La risorsa richiesta non è stata trovata.", retryable: false },
  409: { kind: "CONFLICT", message: "La risorsa è stata modificata. Aggiorna la pagina e riprova.", retryable: false },
  413: { kind: "TOO_LARGE", message: "La richiesta supera il limite consentito.", retryable: false },
  415: { kind: "UNSUPPORTED_MEDIA", message: "Il formato della richiesta non è supportato.", retryable: false },
  500: { kind: "INTERNAL", message: "Si è verificato un errore interno.", retryable: false },
  503: { kind: "UNAVAILABLE", message: "Il servizio è temporaneamente non disponibile.", retryable: true },
};

/** Maps transport failures to static, browser-safe mutation feedback. */
export function toMutationErrorState(error: unknown): MutationErrorState {
  if (error instanceof AfosHttpError && MUTATION_ERRORS[error.status]) {
    return MUTATION_ERRORS[error.status];
  }
  return {
    kind: "UNEXPECTED",
    message: "Non è stato possibile completare l’operazione.",
    retryable: false,
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_PREFIX}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => undefined);
    throw new AfosHttpError(
      response.status,
      payload as ApiErrorResponse | undefined,
    );
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function post<T>(path: string, payload?: object) {
  return request<T>(path, {
    method: "POST",
    body: payload ? JSON.stringify(payload) : undefined,
  });
}

function patch<T>(path: string, payload: object) {
  return request<T>(path, { method: "PATCH", body: JSON.stringify(payload) });
}

function remove(path: string) {
  return request<void>(path, { method: "DELETE" });
}

function uploadSigned(url: string, method: "PUT", headers: Record<string, string>, file: Blob, signal?: AbortSignal, onProgress?: (value: number) => void) {
  return new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open(method, url);
    Object.entries(headers).forEach(([name, value]) => request.setRequestHeader(name, value));
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100));
    };
    request.onload = () => request.status >= 200 && request.status < 300 ? resolve() : reject(new AfosHttpError(request.status));
    request.onerror = () => reject(new AfosHttpError(503));
    request.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    signal?.addEventListener("abort", () => request.abort(), { once: true });
    request.send(file);
  });
}

function listPath(path: string, cursor?: string) {
  if (!cursor) return path;
  return `${path}?${new URLSearchParams({ cursor })}`;
}

export const afosApi = {
  conversations: {
    releaseDossier: (o: string, w: string, c: string, e: string, payload: ReleaseConversationDossierRequest) => post<ConversationDossierRelease>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${e}/dossier/releases`, payload),
    dossierReleases: (o: string, w: string, c: string, e: string, cursor?: string) => request<ConversationDossierReleases>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${e}/dossier/releases?limit=10${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    dossierFile: (o: string, w: string, c: string, e: string, r: string) => request<ConversationDossierFile>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${e}/dossier/releases/${r}/file`),
    dossier: (o: string, w: string, c: string, e: string) => request<ConversationDossierRead>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${e}/dossier`),
    reviewDossier: (o: string, w: string, c: string, e: string, payload: ReviewConversationDossierRequest) => post<ConversationDossierReview>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${e}/dossier/reviews`, payload),
    dossierReviews: (o: string, w: string, c: string, e: string, cursor?: string) => request<ConversationDossierReviewHistory>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${e}/dossier/reviews?limit=10${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    evaluationForm: (o: string, w: string, c: string, dossier?: string) => request<ConversationEvaluationForm>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluation/form${dossier ? `?dossier_id=${encodeURIComponent(dossier)}` : ""}`),
    evaluate: (o: string, w: string, c: string, payload: EvaluateConversationRequest) => post<ConversationEvaluationRead>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations`, payload),
    evaluations: (o: string, w: string, c: string, cursor?: string) => request<ConversationEvaluationHistory>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations?limit=10${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`),
    evaluation: (o: string, w: string, c: string, id: string) => request<ConversationEvaluationRead>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/evaluations/${id}`),
    facts: (o: string, w: string, c: string) => request<FactSheet>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/facts`),
    changeFact: (o: string, w: string, c: string, field: string, payload: FactChange) => post<FactRevision>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/facts/${encodeURIComponent(field)}/revisions`, payload),
    factHistory: (o: string, w: string, c: string, field: string, cursor?: string) => request<FactHistory>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/facts/${encodeURIComponent(field)}/history${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`),
    create: (o: string, w: string, key: string, projectId?: string) => post<ConversationRead>(`/v1/organizations/${o}/workspaces/${w}/conversations`, { idempotency_key: key, ...(projectId ? { project_id: projectId } : {}) }),
    list: (o: string, w: string, p: string, cursor?: string) => request<Page<ConversationRead>>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/conversations${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`),
    messages: (o: string, w: string, c: string, cursor?: string) => request<Page<MessageRead>>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/messages${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`),
    turns: (o: string, w: string, c: string, cursor?: string) => request<TurnList>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/turns${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`),
    send: (o: string, w: string, c: string, key: string, content: string, intent: "conversation" | "opportunity_research" = "conversation", focus: ResearchFocus | null = null) => post<TurnRead>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/turns`, { idempotency_key: key, content, intent, ...focus }),
    report: (o: string, w: string, c: string, t: string) => request<ResearchReport>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/turns/${t}/report`),
    generate: (o: string, w: string, c: string, t: string, key: string, intent = "conversation") => request<TurnRead>(`/v1/organizations/${o}/workspaces/${w}/conversations/${c}/turns/${t}/attempts`, { method: "POST", headers: { [GENERATION_INTENT_HEADER]: intent }, body: JSON.stringify({ idempotency_key: key }), signal: AbortSignal.timeout(browserAttemptTimeoutMs(intent)) }),
  },
  health: () => request<HealthResponse>("/health"),
  auth: {
    register: (payload: RegistrationRequest) =>
      post<UserRead>("/v1/auth/register", payload),
    login: (payload: LoginRequest) =>
      post<LoginResponse>("/v1/auth/login", payload),
    logout: () => post<void>("/v1/auth/logout"),
    me: () => request<UserRead>("/v1/auth/me"),
  },
  tenancy: {
    listOrganizations: (cursor?: string) =>
      request<OrganizationList>(listPath("/v1/organizations", cursor)),
    listWorkspaces: (organizationId: string, cursor?: string) =>
      request<WorkspaceList>(
        listPath(`/v1/organizations/${organizationId}/workspaces`, cursor),
      ),
  },
  projects: {
    list: (organizationId: string, workspaceId: string, cursor?: string) =>
      request<ProjectList>(
        listPath(
          `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects`,
          cursor,
        ),
      ),
    create: (organizationId: string, workspaceId: string, payload: CreateProjectRequest) =>
      post<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects`,
        payload,
      ),
    read: (organizationId: string, workspaceId: string, projectId: string) =>
      request<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
      ),
    update: (
      organizationId: string,
      workspaceId: string,
      projectId: string,
      payload: UpdateProjectRequest,
    ) =>
      patch<ProjectRead>(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
        payload,
      ),
    archive: (organizationId: string, workspaceId: string, projectId: string) =>
      remove(
        `/v1/organizations/${organizationId}/workspaces/${workspaceId}/projects/${projectId}`,
      ),
  },
  intake: {
    listDossiers: (o: string, w: string, p: string, cursor?: string) => request<DossierList>(listPath(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers`, cursor)),
    createDossier: (o: string, w: string, p: string, payload: CreateDossierRequest) => post<DossierRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers`, payload),
    readDossier: (o: string, w: string, p: string, d: string) => request<DossierRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}`),
    updateDossier: (o: string, w: string, p: string, d: string, payload: UpdateDossierRequest) => patch<DossierRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}`, payload),
    archiveDossier: (o: string, w: string, p: string, d: string) => remove(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}`),
    listDocuments: (o: string, w: string, p: string, d: string, cursor?: string) => request<DocumentList>(listPath(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/documents`, cursor)),
    initializeDocumentUpload: (o: string, w: string, p: string, d: string, payload: InitializeDocumentUploadRequest) => post<DocumentUploadRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/documents/uploads`, payload),
    completeDocumentUpload: (o: string, w: string, p: string, d: string, documentId: string) => post<DocumentRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/documents/uploads/${documentId}/complete`),
    uploadSigned,
    downloadDocument: (o: string, w: string, p: string, d: string, documentId: string) => request<DocumentDownloadRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/documents/${documentId}/download`),
    archiveDocument: (o: string, w: string, p: string, d: string, documentId: string) => remove(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/documents/${documentId}`),
  },
  governedEvaluation: {
    readForm: (o: string, w: string, p: string, d: string) => request<GovernedEvaluationFormRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/governed-evaluation/form`),
    create: (o: string, w: string, p: string, d: string, payload: GovernedEvaluationRequest) => post<GovernedEvaluationRead>(`/v1/organizations/${o}/workspaces/${w}/projects/${p}/dossiers/${d}/governed-evaluations`, payload),
  },
};
