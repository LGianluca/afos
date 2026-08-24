import "server-only";

export class AfosServerConfigurationError extends Error {
  constructor() {
    super("AFOS API server configuration is unavailable");
    this.name = "AfosServerConfigurationError";
  }
}

/** Returns the only trusted origin used by server-side AFOS HTTP clients. */
export function getAfosApiBaseUrl(): URL {
  const configured = process.env.AFOS_API_BASE_URL?.trim();
  if (!configured) throw new AfosServerConfigurationError();

  try {
    const url = new URL(configured.endsWith("/") ? configured : `${configured}/`);
    if (
      !["http:", "https:"].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    ) {
      throw new AfosServerConfigurationError();
    }
    return url;
  } catch (error) {
    if (error instanceof AfosServerConfigurationError) throw error;
    throw new AfosServerConfigurationError();
  }
}
