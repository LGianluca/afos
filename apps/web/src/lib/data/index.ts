import { createApiAfosRepository } from "./apiAfosRepository";
import { mockAfosRepository } from "./mockAfosRepository";
import { getRepositoryConfig } from "./repositoryConfig";

export type {
  AfosRepository,
  ShellData,
  WorkspaceContextData,
} from "./afosRepository";
export type { AfosDataSource, RepositoryConfig } from "./repositoryConfig";

export function getAfosRepository() {
  if (getRepositoryConfig().dataSource === "api") {
    return createApiAfosRepository(mockAfosRepository);
  }

  return mockAfosRepository;
}
