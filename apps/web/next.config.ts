import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // The browser only ever talks to this app, so login cookies stay on one site.
  async rewrites() {
    const api = process.env.API_URL ?? "http://127.0.0.1:8000";
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
  compress: false, // gzip would hold back live progress events
  experimental: { proxyTimeout: 180_000 }, // writing a draft can outlast the 30s default
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
};

export default nextConfig;
