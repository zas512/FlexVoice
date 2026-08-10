import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Admin UI talks to the FastAPI backend directly via NEXT_PUBLIC_API_URL.
  // Nothing else to configure — no external image hosts, no rewrites needed.
};

export default nextConfig;
