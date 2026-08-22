import { createApiAfosRepository } from "./apiAfosRepository";

export type {
  AfosRepository,
  ShellData,
  WorkspaceContextData,
} from "./afosRepository";
export function getAfosRepository() {
  return createApiAfosRepository();
}
