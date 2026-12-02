export interface SecurityHeaderEntry {
  key: string;
  value: string;
}

export interface BuildCspOptions {
  isDev: boolean;
  apiUrl?: string;
}

export interface BuildSecurityHeadersOptions {
  isDev: boolean;
  enableHsts?: boolean;
  enableHttps?: boolean;
  apiUrl?: string;
}

function deriveHttpAndWsOrigins(rawUrl: string | undefined): string[] {
  if (!rawUrl || !rawUrl.trim()) return [];
  try {
    const parsed = new URL(rawUrl.trim());
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return [];
    }
    const wsProto = parsed.protocol === "https:" ? "wss:" : "ws:";
    return [parsed.origin, `${wsProto}//${parsed.host}`];
  } catch {
    return [];
  }
}

/**
 * Build a balanced Content-Security-Policy compatible with Next.js 16 App Router,
 * Leaflet + Esri/OSM map tiles, keyless OSRM routing, Unsplash imagery,
 * same-origin PWA service worker (/sw.js), and trip-scoped WebSockets.
 *
 * Note: 'unsafe-inline' is intentionally permitted for script-src/style-src so
 * Next.js static prerendering and Leaflet inline transforms function without
 * dynamic nonce middleware; 'unsafe-eval' is strictly excluded in production.
 */
export function buildCspDirective(options: BuildCspOptions): string {
  const apiUrl =
    options.apiUrl ??
    process.env.NEXT_PUBLIC_API_URL ??
    "http://127.0.0.1:8000/api/v1";

  const connectOrigins = new Set<string>([
    "'self'",
    "blob:",
    "https://router.project-osrm.org",
    ...deriveHttpAndWsOrigins(apiUrl),
  ]);

  if (options.isDev) {
    for (const devOrigin of [
      "http://127.0.0.1:8000",
      "ws://127.0.0.1:8000",
      "http://localhost:8000",
      "ws://localhost:8000",
    ]) {
      connectOrigins.add(devOrigin);
    }
  }

  const scriptSrc = options.isDev
    ? "'self' 'unsafe-inline' 'unsafe-eval'"
    : "'self' 'unsafe-inline'";

  const directives = [
    "default-src 'self'",
    `script-src ${scriptSrc}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://server.arcgisonline.com https://*.tile.openstreetmap.fr https://images.unsplash.com",
    "font-src 'self' data:",
    `connect-src ${Array.from(connectOrigins).join(" ")}`,
    "frame-src 'self' https://sketchfab.com",
    "worker-src 'self'",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ];

  return directives.join("; ");
}

export function buildNextSecurityHeaders(
  options: BuildSecurityHeadersOptions
): SecurityHeaderEntry[] {
  const headers: SecurityHeaderEntry[] = [
    {
      key: "Content-Security-Policy",
      value: buildCspDirective({ isDev: options.isDev, apiUrl: options.apiUrl }),
    },
    {
      key: "X-Content-Type-Options",
      value: "nosniff",
    },
    {
      key: "X-Frame-Options",
      value: "DENY",
    },
    {
      key: "Referrer-Policy",
      value: "strict-origin-when-cross-origin",
    },
    {
      // Preserve same-origin geolocation so DriverLiveTrackingPanel browser GPS continues working.
      key: "Permissions-Policy",
      value: "camera=(), microphone=(), geolocation=(self)",
    },
    {
      key: "Cross-Origin-Opener-Policy",
      value: "same-origin",
    },
  ];

  const apiLower = (options.apiUrl ?? "").trim().toLowerCase();
  const httpsActive = options.enableHttps ?? !apiLower.startsWith("http://");
  if (options.enableHsts === true && !options.isDev && httpsActive) {
    headers.push({
      key: "Strict-Transport-Security",
      value: "max-age=31536000; includeSubDomains",
    });
  }

  return headers;
}
