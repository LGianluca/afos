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
  | "INTERNAL_ERROR";

export interface ApiErrorResponse {
  schema_version: "afos.api-error/v0";
  code: ApiErrorCode;
  message: string;
}
