import type { NextConfig } from "next";

const hosted = process.env.VERCEL === "1";
function configuredOrigin(key: "BIZMIND_API_ORIGIN" | "NEXT_PUBLIC_API_URL") {
  const value = process.env[key];
  if (!value) return undefined;
  const url = new URL(value);
  const protocols = hosted ? ["https:"] : ["https:", "http:"];
  if (!protocols.includes(url.protocol) || url.username || url.password ||
      url.pathname !== "/" || url.search || url.hash) {
    throw new Error(`${key} must be a single ${hosted ? "HTTPS" : "HTTP or HTTPS"} origin.`);
  }
  return url.origin;
}
const proxyOrigin = configuredOrigin("BIZMIND_API_ORIGIN");
const directOrigin = configuredOrigin("NEXT_PUBLIC_API_URL");

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  env: {
    NEXT_PUBLIC_BIZMIND_HOSTED: hosted ? "1" : "0",
    NEXT_PUBLIC_BIZMIND_API_PROXY: proxyOrigin ? "1" : "0",
    NEXT_PUBLIC_API_URL: directOrigin || "",
  },
  async rewrites() {
    if (!proxyOrigin) return [];
    return [
      { source: "/api/health", destination: `${proxyOrigin}/health` },
      { source: "/api/:path*", destination: `${proxyOrigin}/api/:path*` },
    ];
  },
  async headers() {
    const securityHeaders = {
      source: "/:path*",
      headers: [
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Content-Security-Policy", value: "base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    };
    if (!proxyOrigin) return [securityHeaders];
    return [securityHeaders, {
      source: "/api/:path*",
      headers: [
        { key: "Cache-Control", value: "private, no-store" },
        { key: "x-vercel-enable-rewrite-caching", value: "0" },
      ],
    }];
  },
};
export default config;
