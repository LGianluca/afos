import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Integration tests start Next dev repeatedly; keep them read-only for the worktree.
  agentRules: false,
  output: "standalone",
};

export default nextConfig;
