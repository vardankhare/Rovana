import { Location, NormalizedBookingDetail, NormalizedRideRequest } from "@/types";

export type ThemeMode = "light" | "dark";

export const THEME_STORAGE_KEY = "rovana_theme";
export const COOKIE_CONSENT_STORAGE_KEY = "rovana_cookie_consent_v1";
export const UTM_STORAGE_KEY = "rovana_utm_attribution_v1";
export const LAST_UPDATED_CONTENT_DATE = "November 27, 2026";
export const SUPPORT_CONTACT_EMAIL = "support@rovana-mobility.com";

export interface CookiePreferences {
  essential: true;
  preferences: boolean;
  analytics_utm: boolean;
  updated_at: string;
}

export const DEFAULT_COOKIE_PREFERENCES: CookiePreferences = {
  essential: true,
  preferences: true,
  analytics_utm: false,
  updated_at: "",
};

export interface UtmParams {
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_term?: string;
  utm_content?: string;
}

export interface UtmAttributionRecord {
  first_touch: UtmParams & { landed_at: string; path: string };
  last_touch: UtmParams & { captured_at: string; path: string };
}

export interface SiteFaqItem {
  id: number;
  q: string;
  a: string;
  tags: string[];
}

export const SITE_FAQ_ITEMS: SiteFaqItem[] = [
  {
    id: 0,
    q: "How does Rovana pair travellers headed in the same direction?",
    a: "Rovana uses deterministic geometric checks on directional alignment, corridor overlap, departure windows, seat capacity, luggage units, and accessibility preferences.",
    tags: ["matching", "corridor", "direction", "pool", "detour"],
  },
  {
    id: 1,
    q: "How is privacy protected before and during a shared trip?",
    a: "Co-passengers see anonymized participant labels and corridor hubs rather than private emails, phone numbers, or personal addresses. Vehicle plates are also omitted in restricted views.",
    tags: ["privacy", "pii", "plate", "anonymized", "safety"],
  },
  {
    id: 2,
    q: "How are drivers and vehicles verified?",
    a: "Driver onboarding and vehicle registrations remain pending until reviewed and approved by an administrator. Expired driver licenses automatically block trip publishing, matching offers, and trip start.",
    tags: ["driver", "vehicle", "verification", "license", "admin", "approval"],
  },
  {
    id: 3,
    q: "What happens when a participant submits an in-trip safety report?",
    a: "Authenticated trip participants and assigned drivers can log an incident inside the shared trip screen. Reports persist in the database and notify available administrators, without contacting public emergency services automatically.",
    tags: ["safety", "sos", "incident", "emergency", "help", "support"],
  },
];

export type SiteSearchCategory =
  | "Navigation"
  | "Feature & Content"
  | "FAQ"
  | "Corridor Hub"
  | "Your Rides & Bookings";

export interface SiteSearchResult {
  id: string;
  category: SiteSearchCategory;
  title: string;
  subtitle: string;
  href: string;
  keywords?: string;
  requiresAdmin?: boolean;
}

const STATIC_SEARCH_CATALOG: SiteSearchResult[] = [
  {
    id: "nav-home",
    category: "Navigation",
    title: "Overview",
    subtitle: "Public homepage, quick corridor planner, and platform overview",
    href: "/",
    keywords: "home overview start corridor route planner",
  },
  {
    id: "nav-demo",
    category: "Navigation",
    title: "Explore Demo Ride",
    subtitle: "Interactive 9-stage Mumbai Airport shared cab pooling walkthrough (Demo Mode)",
    href: "/demo",
    keywords: "demo presentation airport powai andheri aarav judge walkthrough",
  },
  {
    id: "nav-book",
    category: "Navigation",
    title: "Book a Ride",
    subtitle: "Create a corridor ride request with seats, luggage, and detour bounds",
    href: "/book",
    keywords: "book request pickup dropoff seats luggage accessibility",
  },
  {
    id: "nav-matches",
    category: "Navigation",
    title: "Find Shared Rides",
    subtitle: "Run database matching and inspect or accept pooled ride offers",
    href: "/matches",
    keywords: "matches offers pooled ride compare score savings",
  },
  {
    id: "nav-trips",
    category: "Navigation",
    title: "My Bookings",
    subtitle: "Manage confirmed shared bookings, live GPS tracking, and cancellations",
    href: "/trips",
    keywords: "bookings trips itinerary cancel live gps tracking",
  },
  {
    id: "nav-driver",
    category: "Navigation",
    title: "Driver Hub",
    subtitle: "Driver onboarding, vehicle fleet registration, and shared trip publishing",
    href: "/driver",
    keywords: "driver publish trip fleet vehicle license verification",
  },
  {
    id: "nav-how",
    category: "Navigation",
    title: "How It Works",
    subtitle: "Directional corridor matching, stop precedence, fare split, and FAQs",
    href: "/how-it-works",
    keywords: "how it works faq algorithm fare calculation privacy",
  },
  {
    id: "nav-login",
    category: "Navigation",
    title: "Sign In",
    subtitle: "Passwordless email verification login for passengers, drivers, and admins",
    href: "/login",
    keywords: "login sign in email otp verification code",
  },
  {
    id: "nav-signup",
    category: "Navigation",
    title: "Register",
    subtitle: "Create a new Rovana commuter or driver account",
    href: "/signup",
    keywords: "signup register create account commuter driver",
  },
  {
    id: "nav-admin",
    category: "Navigation",
    title: "Admin & Analytics",
    subtitle: "Live platform analytics, manual fleet verification queue, trip supervision, and tracking health",
    href: "/admin",
    keywords: "admin analytics fleet approval tracking health oversight users",
    requiresAdmin: true,
  },
  {
    id: "content-precedence",
    category: "Feature & Content",
    title: "Precedence-Constrained Stop Sequencing",
    subtitle: "Every passenger pickup strictly precedes their drop-off along the corridor",
    href: "/how-it-works",
    keywords: "stop sequence pickup dropoff ordering algorithm",
  },
  {
    id: "content-fares",
    category: "Feature & Content",
    title: "Reconciled Pooled Fare Allocation",
    subtitle: "Transparent proportional fare shares with detour credits summing to trip total",
    href: "/how-it-works",
    keywords: "fare price savings pooled solo split",
  },
  {
    id: "content-tracking",
    category: "Feature & Content",
    title: "Live Trip GPS & WebSocket Progress",
    subtitle: "Real-time driver GPS telemetry during active rides with automatic purge on completion",
    href: "/trips",
    keywords: "gps live tracking websocket eta deviation route progress",
  },
  {
    id: "content-safety",
    category: "Feature & Content",
    title: "In-Trip Safety Reporting",
    subtitle: "Report urgent issues inside an active shared trip to notify platform administrators",
    href: "/trips",
    keywords: "safety incident sos emergency support report",
  },
];

export function parseStoredTheme(raw: string | null | undefined): ThemeMode {
  return raw === "dark" ? "dark" : "light";
}

export function parseCookieConsent(
  raw: string | null | undefined
): CookiePreferences | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<CookiePreferences>;
    if (typeof parsed !== "object" || parsed === null) return null;
    return {
      essential: true,
      preferences: Boolean(parsed.preferences),
      analytics_utm: Boolean(parsed.analytics_utm),
      updated_at:
        typeof parsed.updated_at === "string" ? parsed.updated_at : "",
    };
  } catch {
    return null;
  }
}

export function extractUtmParamsFromSearch(search: string): UtmParams {
  if (!search) return {};
  const cleaned = search.startsWith("?") ? search.slice(1) : search;
  const params = new URLSearchParams(cleaned);
  const result: UtmParams = {};
  const keys: Array<keyof UtmParams> = [
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
  ];
  for (const key of keys) {
    const val = params.get(key)?.trim();
    if (val) {
      result[key] = val.slice(0, 120);
    }
  }
  return result;
}

export function hasAnyUtmParam(utm: UtmParams): boolean {
  return Boolean(
    utm.utm_source ||
      utm.utm_medium ||
      utm.utm_campaign ||
      utm.utm_term ||
      utm.utm_content
  );
}

export function mergeUtmAttribution(
  existingRaw: string | null | undefined,
  incoming: UtmParams,
  currentPath: string,
  consentAllowed: boolean,
  nowIso: string = new Date().toISOString()
): UtmAttributionRecord | null {
  if (!consentAllowed) return null;
  let existing: UtmAttributionRecord | null = null;
  if (existingRaw) {
    try {
      const parsed = JSON.parse(existingRaw) as UtmAttributionRecord;
      if (parsed && parsed.first_touch && parsed.last_touch) {
        existing = parsed;
      }
    } catch {
      existing = null;
    }
  }
  if (!hasAnyUtmParam(incoming)) {
    return existing;
  }
  const safePath = currentPath.startsWith("/") ? currentPath : "/";
  const firstTouch = existing?.first_touch || {
    ...incoming,
    landed_at: nowIso,
    path: safePath,
  };
  return {
    first_touch: firstTouch,
    last_touch: {
      ...incoming,
      captured_at: nowIso,
      path: safePath,
    },
  };
}

export function computeScrollProgressPct(
  scrollY: number,
  scrollHeight: number,
  clientHeight: number
): number {
  const maxScroll = Math.max(0, scrollHeight - clientHeight);
  if (maxScroll <= 0 || !Number.isFinite(scrollY)) return 0;
  const pct = (Math.max(0, scrollY) / maxScroll) * 100;
  return Math.min(100, Math.max(0, Math.round(pct * 10) / 10));
}

export function shouldShowScrollToTop(scrollY: number): boolean {
  return Number.isFinite(scrollY) && scrollY > 320;
}

export function parseFaqIndexFromSearch(
  search: string,
  maxFaqCount: number = SITE_FAQ_ITEMS.length
): number | null {
  if (!search) return null;
  const cleaned = search.startsWith("?") ? search.slice(1) : search;
  const raw = new URLSearchParams(cleaned).get("faq");
  if (raw === null) return null;
  const idx = Number.parseInt(raw, 10);
  if (!Number.isFinite(idx) || idx < 0 || idx >= maxFaqCount) return null;
  return idx;
}

export function searchSiteCatalog(options: {
  query: string;
  role?: string | null;
  hubs?: Location[];
  bookings?: NormalizedBookingDetail[];
  requests?: NormalizedRideRequest[];
}): SiteSearchResult[] {
  const trimmed = options.query.trim().toLowerCase();
  const isAdmin = options.role === "admin";

  const faqEntries: SiteSearchResult[] = SITE_FAQ_ITEMS.map((faq) => ({
    id: `faq-${faq.id}`,
    category: "FAQ",
    title: faq.q,
    subtitle: faq.a,
    href: `/how-it-works?faq=${faq.id}#faq-item-${faq.id}`,
    keywords: faq.tags.join(" "),
  }));

  const hubEntries: SiteSearchResult[] = (options.hubs || []).map((hub) => ({
    id: `hub-${hub.id}`,
    category: "Corridor Hub",
    title: hub.name,
    subtitle: `${hub.category} · ${hub.address || "Mumbai corridor hub"}`,
    href: `/book?pickup=${encodeURIComponent(hub.id)}`,
    keywords: `${hub.id} ${hub.category} ${hub.address || ""}`,
  }));

  const bookingEntries: SiteSearchResult[] = (options.bookings || []).map((bk) => ({
    id: `booking-${bk.id}`,
    category: "Your Rides & Bookings",
    title: `Booking ${bk.id.slice(0, 12)} (${bk.status})`,
    subtitle: `${bk.trip?.origin_name || "Origin"} -> ${
      bk.trip?.destination_name || "Destination"
    } · ${bk.seats_allocated} seat(s)`,
    href: `/bookings/${encodeURIComponent(bk.id)}`,
    keywords: `${bk.id} ${bk.trip_id} ${bk.status} ${bk.trip?.origin_name || ""} ${bk.trip?.destination_name || ""}`,
  }));

  const requestEntries: SiteSearchResult[] = (options.requests || []).map((req) => ({
    id: `req-${req.id}`,
    category: "Your Rides & Bookings",
    title: `Request: ${req.pickup_location?.name || req.pickup_location_id} -> ${
      req.drop_location?.name || req.drop_location_id
    }`,
    subtitle: `Status: ${req.status} · ${req.seat_count} seat(s)`,
    href: `/matches?request_id=${encodeURIComponent(req.id)}`,
    keywords: `${req.id} ${req.status} ${req.pickup_location?.name || ""} ${req.drop_location?.name || ""}`,
  }));

  const combined = [
    ...STATIC_SEARCH_CATALOG.filter((item) => !item.requiresAdmin || isAdmin),
    ...faqEntries,
    ...hubEntries,
    ...bookingEntries,
    ...requestEntries,
  ];

  if (!trimmed) {
    return combined.slice(0, 12);
  }

  const tokens = trimmed.split(/\s+/).filter(Boolean);
  const scored: Array<{ item: SiteSearchResult; score: number }> = [];

  for (const item of combined) {
    const titleLower = item.title.toLowerCase();
    const subLower = item.subtitle.toLowerCase();
    const kwLower = (item.keywords || "").toLowerCase();
    const haystack = `${titleLower} ${subLower} ${kwLower} ${item.category.toLowerCase()}`;
    if (!tokens.every((t) => haystack.includes(t))) continue;

    let score = 1;
    if (titleLower.startsWith(trimmed)) score += 6;
    else if (titleLower.includes(trimmed)) score += 4;
    if (subLower.includes(trimmed)) score += 2;
    if (item.category === "Your Rides & Bookings") score += 2;
    scored.push({ item, score });
  }

  scored.sort((a, b) => b.score - a.score);
  return scored.slice(0, 16).map((s) => s.item);
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  try {
    if (
      typeof navigator !== "undefined" &&
      navigator.clipboard &&
      typeof navigator.clipboard.writeText === "function"
    ) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall through to execCommand fallback
  }

  if (typeof document === "undefined") return false;
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    textarea.style.pointerEvents = "none";
    document.body.appendChild(textarea);
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}
