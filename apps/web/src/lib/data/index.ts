import { mockAfosRepository } from "./mockAfosRepository";

export type {
  AfosRepository,
  ShellData,
  WorkspaceContextData,
} from "./afosRepository";

export function getAfosRepository() {
  return mockAfosRepository;
}
