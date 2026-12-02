import type { NextConfig } from "next";
import { buildNextSecurityHeaders } from "./src/utils/securityHeaders";

const nextConfig: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  ...(process.env.NEXT_OUTPUT_STANDALONE === "true"
    ? { output: "standalone" as const }
    : {}),
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "images.unsplash.com",
      },
    ],
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    const isDev = process.env.NODE_ENV !== "production";
    const enableHttps = process.env.ENABLE_HTTPS === "true";
    const enableHsts = !isDev && enableHttps && process.env.ENABLE_HSTS === "true";
    return [
      {
        source: "/(.*)",
        headers: buildNextSecurityHeaders({
          isDev,
          enableHsts,
          enableHttps,
          apiUrl: process.env.NEXT_PUBLIC_API_URL,
        }),
      },
    ];
  },
  async rewrites() {
    const internalApiOrigin = (
      process.env.INTERNAL_API_ORIGIN || "http://127.0.0.1:8000"
    )
      .trim()
      .replace(/\/+$/, "");
    return [
      {
        source: "/api/v1/:path*",
        destination: `${internalApiOrigin}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
