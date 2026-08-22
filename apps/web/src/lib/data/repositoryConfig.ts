export type AfosDataSource = "mock" | "api";

export type RepositoryConfig =
  | { dataSource: "mock" }
  | { dataSource: "api" };

export function getRepositoryConfig(): RepositoryConfig {
  const configuredSource = process.env.AFOS_DATA_SOURCE?.trim() || "mock";
  if (configuredSource !== "mock" && configuredSource !== "api") {
    throw new Error(`Unsupported AFOS_DATA_SOURCE: ${configuredSource}`);
  }

  if (configuredSource === "api") {
    return { dataSource: "api" };
  }

  return { dataSource: "mock" };
}
