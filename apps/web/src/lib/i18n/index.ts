import { it } from "./locales/it";

export const DEFAULT_LOCALE = "it" as const;
export const copy = it;

export function findOperationalFolder(id: string) {
  return copy.operationalFolders.find((folder) => folder.id === id);
}
