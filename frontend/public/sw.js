/**
 * Rovana Mobility — Minimal Security-Conscious Service Worker (Phase 6B)
 *
 * Security & Cache Policy:
 * - Precache ONLY the dedicated /~offline fallback shell and public brand icons.
 * - Strictly NETWORK-ONLY (never cached) for all /api/*, /auth/*, OTP, bookings,
 *   matches, tracking/GPS, WebSockets, admin endpoints, mutations, or requests
 *   carrying Authorization credentials.
 * - Never caches arbitrary dynamic HTML routes or authenticated pages in Cache Storage.
 * - Cache-First ONLY for immutable hashed Next assets (/_next/static/) and explicit
 *   public brand icons/images with a strict FIFO cap of 60 entries.
 * - Navigation requests use Network-Only with safe fallback to /~offline when offline.
 */

const CACHE_PREFIX = "rovana-static-";
const CACHE_NAME = "rovana-static-v1";
const OFFLINE_URL = "/~offline";
const MAX_STATIC_CACHE_ENTRIES = 60;

const PRECACHE_URLS = [
  OFFLINE_URL,
  "/icons/brand-mark.png",
  "/icons/icon-192x192.png",
  "/icons/icon-512x512.png",
  "/icons/apple-touch-icon.png",
  "/favicon.ico",
];

const SENSITIVE_PATH_PREFIXES = [
  "/api/",
  "/auth",
  "/login",
  "/signup",
  "/book",
  "/matches",
  "/trips",
  "/bookings",
  "/shared-trips",
  "/driver",
  "/admin",
  "/notifications",
  "/tracking",
];

const CACHEABLE_STATIC_PREFIXES = [
  "/_next/static/",
  "/icons/",
  "/cars/",
];

function isExplicitlyCacheableStaticPath(pathname) {
  if (pathname === OFFLINE_URL || pathname === "/favicon.ico") {
    return true;
  }
  return CACHEABLE_STATIC_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

function isSensitiveOrApiRequest(request, url) {
  if (!request || !url) return true;
  if (request.method !== "GET") return true;
  if (url.protocol === "ws:" || url.protocol === "wss:") return true;
  if (
    request.headers &&
    typeof request.headers.get === "function" &&
    (request.headers.get("authorization") ||
      request.headers.get("upgrade") === "websocket")
  ) {
    return true;
  }
  const pathname = url.pathname || "/";
  if (
    pathname.startsWith("/api/") ||
    pathname.includes("/tracking") ||
    pathname.includes("/ws") ||
    pathname.includes("/otp") ||
    pathname.includes("/auth") ||
    pathname.includes("/payment")
  ) {
    return true;
  }
  if (
    request.mode !== "navigate" &&
    SENSITIVE_PATH_PREFIXES.some((prefix) => pathname.startsWith(prefix))
  ) {
    return true;
  }
  return false;
}

async function trimCacheIfNeeded(cache) {
  const keys = await cache.keys();
  if (keys.length <= MAX_STATIC_CACHE_ENTRIES) return;
  let remaining = keys.length;
  for (let i = 0; i < keys.length && remaining > MAX_STATIC_CACHE_ENTRIES; i += 1) {
    const pathname = new URL(keys[i].url).pathname;
    if (!PRECACHE_URLS.includes(pathname)) {
      await cache.delete(keys[i]);
      remaining -= 1;
    }
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(async (cache) => {
      // Ensure offline page is cached; non-critical icons fail gracefully if missing
      const offlineReq = new Request(
        new URL(OFFLINE_URL, self.location.origin).href,
        { cache: "reload" }
      );
      await cache.add(offlineReq);
      await Promise.allSettled(
        PRECACHE_URLS.filter((u) => u !== OFFLINE_URL).map((u) =>
          cache.add(
            new Request(new URL(u, self.location.origin).href, {
              cache: "reload",
            })
          )
        )
      );
    })
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((cacheNames) =>
        Promise.all(
          cacheNames
            .filter(
              (name) => name.startsWith(CACHE_PREFIX) && name !== CACHE_NAME
            )
            .map((staleName) => caches.delete(staleName))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  let url;
  try {
    url = new URL(request.url);
  } catch {
    return;
  }

  // Only handle same-origin HTTP(S) GET requests; leave external tiles/OSRM/APIs untouched
  if (url.origin !== self.location.origin) {
    return;
  }

  // Strictly Network-Only for all API, auth, tracking, WebSocket, and non-GET requests
  if (isSensitiveOrApiRequest(request, url)) {
    return;
  }

  // Never intercept or cache manifest dynamically so updates stay immediate,
  // unless offline fails silently. Navigation uses Network-Only + offline fallback.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const cache = await caches.open(CACHE_NAME);
        const fallback = await cache.match(OFFLINE_URL);
        if (fallback) return fallback;
        return new Response(
          "Rovana is offline. Please reconnect and reload.",
          {
            status: 503,
            headers: { "Content-Type": "text/plain; charset=utf-8" },
          }
        );
      })
    );
    return;
  }

  // Cache-First ONLY for explicitly approved immutable static/brand assets
  if (isExplicitlyCacheableStaticPath(url.pathname)) {
    event.respondWith(
      caches.open(CACHE_NAME).then(async (cache) => {
        const cached = await cache.match(request);
        if (cached) return cached;
        const response = await fetch(request);
        if (response && response.ok && response.type === "basic") {
          await cache.put(request, response.clone());
          await trimCacheIfNeeded(cache);
        }
        return response;
      })
    );
  }
});
