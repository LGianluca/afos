export interface HealthResponse {
  status: "ok";
  service: "afos-api";
  version: string;
}

export type ApiErrorCode =
  | "INVALID_JSON"
  | "INVALID_REQUEST"
  | "REQUEST_TOO_LARGE"
  | "UNSUPPORTED_MEDIA_TYPE"
  | "SERVICE_UNAVAILABLE"
  | "INTERNAL_ERROR"
  | "AUTHENTICATION_FAILED"
  | "AUTHENTICATION_REQUIRED"
  | "REGISTRATION_CONFLICT"
  | "AUTHENTICATION_UNAVAILABLE"
  | "AUTHENTICATION_INTERNAL_ERROR"
  | "AUTHORIZATION_DENIED"
  | "RESOURCE_NOT_FOUND"
  | "RESOURCE_CONFLICT"
  | "NOT_FOUND";

export interface ApiErrorResponse {
  schema_version:
    | "afos.api-error/v0"
    | "afos.auth-api-error/v1"
    | "afos.tenancy-api-error/v1"
    | "afos.project-api-error/v1"
    | "afos.intake-api-error/v1"
    | "afos.bff-error/v1";
  code: ApiErrorCode;
  message: string;
}
