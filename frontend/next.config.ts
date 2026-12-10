import type { NextConfig } from "next";

// Where the Next.js server forwards /api/* (never exposed to the browser).
// next.config is serialized at BUILD time in standalone output, so in Docker this comes from the
// API_INTERNAL_URL build argument (http://api:8080 in docker-compose.yml).
const apiInternalUrl = (process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8080").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
  // No remote images or optimisation service.
  images: { unoptimized: true },
  // Tailwind CSS v4, compiled at build time (no runtime CSS-in-JS).
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"] },
    },
  },
  experimental: {
    // Because this app has a proxy.ts, Next buffers request bodies and silently truncates them
    // at 10 MB by default, even on /api routes the proxy does not match. A truncated upload makes
    // the API wait for bytes that never come. Keep this well above the API's MAX_CONTENT_LENGTH
    // (10 MB) so oversized uploads reach the API whole and get its clear 413 error.
    proxyClientMaxBodySize: "80mb",
    // The forwarder gives up after 30 s by default; anonymizing a very large script takes longer.
    proxyTimeout: 300_000,
  },
  async rewrites() {
    // Same origin for the browser: no CORS, and the API's HttpOnly session cookie just works.
    return [{ source: "/api/:path*", destination: `${apiInternalUrl}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/_next/static/:path*",
        headers: [{ key: "X-Content-Type-Options", value: "nosniff" }],
      },
    ];
  },
};

export default nextConfig;
