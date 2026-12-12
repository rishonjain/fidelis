// The browser only talks to this server; /api/* is proxied to FastAPI so the session cookie stays same-origin.
// API_URL is read at build time (rewrites are baked into the build).
const API_URL = process.env.API_URL || "http://localhost:8000";

export default {
  poweredByHeader: false,
  // The proxy to FastAPI gives up after 30 s by default; a live 30-case eval on a small host takes longer.
  experimental: { proxyTimeout: 300_000 },
  async rewrites() {
    // static showcase (NEXT_PUBLIC_STATIC=1) has no backend to proxy to
    // ANALYZE_URL: point /api/analyze at a local copy of the Vercel function when testing the static build
    if (process.env.ANALYZE_URL) return [{ source: "/api/analyze", destination: process.env.ANALYZE_URL }];
    return process.env.NEXT_PUBLIC_STATIC === "1" ? [] : [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "same-origin" },
        { key: "X-Frame-Options", value: "SAMEORIGIN" },
      ],
    }];
  },
};
