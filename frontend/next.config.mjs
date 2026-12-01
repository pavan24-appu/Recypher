/** @type {import('next').NextConfig} */
// BACKEND_INTERNAL_URL is server-only (no NEXT_PUBLIC_ prefix) and never reaches the client bundle.
// The browser talks only to this origin; /api/* is proxied so auth cookies stay first-party + SameSite=Strict.
const backend = process.env.BACKEND_INTERNAL_URL ?? "http://localhost:8000";
const tileHost = process.env.NEXT_PUBLIC_TILE_ORIGIN ?? "https://tile.openstreetmap.org";
const isDev = process.env.NODE_ENV !== "production";

const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  `img-src 'self' data: blob: ${tileHost}`,
  `connect-src 'self' ${tileHost}`,
  "worker-src 'self' blob:",
  "font-src 'self' data:",
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

export default {
  reactStrictMode: true,
  poweredByHeader: false,
  productionBrowserSourceMaps: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Content-Security-Policy", value: csp },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(self)" },
      ],
    }];
  },
};
