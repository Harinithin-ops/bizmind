import type { NextConfig } from "next";

const hosted = process.env.VERCEL === "1";
if (hosted && process.env.NEXT_PUBLIC_API_URL) {
  const apiUrl = new URL(process.env.NEXT_PUBLIC_API_URL);
  if (apiUrl.protocol !== "https:" || apiUrl.username || apiUrl.password ||
      apiUrl.pathname !== "/" || apiUrl.search || apiUrl.hash) {
    throw new Error("NEXT_PUBLIC_API_URL must be an HTTPS origin for a hosted deployment.");
  }
}

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  env: { NEXT_PUBLIC_BIZMIND_HOSTED: hosted ? "1" : "0" },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Content-Security-Policy", value: "base-uri 'self'; object-src 'none'; frame-ancestors 'none'; form-action 'self'" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    }];
  },
};
export default config;
