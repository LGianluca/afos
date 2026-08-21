import type {
  LoginRequest,
  LoginResponse,
  PasswordResetConfirmRequest,
  PasswordResetRequest,
  RegistrationRequest,
  UserRead,
} from "@/lib/types/api.types";
import type {
  GovernedPreEligibilityRequest,
  LegacyPreEligibilityOutcome,
  LegacyPreEligibilityRequest,
} from "@/lib/types/preEligibilityApi.types";
import type { GovernedPreEligibilityOutcome } from "@/lib/types/preEligibility.types";
import type {
  ApiErrorResponse,
  HealthResponse,
} from "@/lib/types/system.types";

const API_PREFIX = "/api/afos";

export class AfosHttpError extends Error {
  constructor(
    readonly status: number,
    readonly payload?: ApiErrorResponse,
  ) {
    super(payload?.message ?? `AFOS API request failed (${status})`);
    this.name = "AfosHttpError";
  }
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

export const afosApi = {
  health: () => request<HealthResponse>("/health"),
  auth: {
    register: (payload: RegistrationRequest) =>
      post<UserRead>("/v1/auth/register", payload),
    login: (payload: LoginRequest) =>
      post<LoginResponse>("/v1/auth/login", payload),
    logout: () => post<void>("/v1/auth/logout"),
    me: () => request<UserRead>("/v1/auth/me"),
    requestPasswordReset: (payload: PasswordResetRequest) =>
      post<void>("/v1/auth/password-reset/request", payload),
    confirmPasswordReset: (payload: PasswordResetConfirmRequest) =>
      post<void>("/v1/auth/password-reset/confirm", payload),
  },
  preEligibility: {
    legacy: (payload: LegacyPreEligibilityRequest) =>
      post<LegacyPreEligibilityOutcome>(
        "/v1/pre-eligibility/dossiers",
        payload,
      ),
    governed: (payload: GovernedPreEligibilityRequest) =>
      post<GovernedPreEligibilityOutcome>(
        "/v2/pre-eligibility/dossiers",
        payload,
      ),
  },
};
