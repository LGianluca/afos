import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Integration tests start Next dev repeatedly; keep them read-only for the worktree.
  agentRules: false,
  output: "standalone",
  async headers() {
    return [{
      // BFF responses define their own deliberately minimal browser contract;
      // do not re-add page security headers to proxied API responses.
      source: "/((?!api/afos(?:/|$)).*)",
      headers: [
        { key: "Content-Security-Policy", value: "default-src 'self'; frame-ancestors 'none'; object-src 'none'" },
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        { key: "X-Content-Type-Options", value: "nosniff" },
      ],
    }];
  },
};

export default nextConfig;
