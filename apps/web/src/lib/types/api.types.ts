/** Wire-level contracts mirrored from apps/api/app/schemas/auth.py. */
export type UUID = string;
export type ISODateTime = string;

export type UserStatus = "ACTIVE" | "DISABLED";

export interface RegistrationRequest {
  email: string;
  display_name: string;
  password: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface UserRead {
  user_id: UUID;
  email: string;
  display_name: string;
  status: UserStatus;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface LoginResponse {
  user: UserRead;
}

