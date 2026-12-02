"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArrowUp,
  ChevronRight,
  Compass,
  Cookie,
  ExternalLink,
  HelpCircle,
  LifeBuoy,
  Mail,
  Moon,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  Sun,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/services/api";
import { Location, NormalizedBookingDetail, NormalizedRideRequest } from "@/types";
import { CopyButton } from "@/components/CopyButton";
import {
  COOKIE_CONSENT_STORAGE_KEY,
  CookiePreferences,
  DEFAULT_COOKIE_PREFERENCES,
  SUPPORT_CONTACT_EMAIL,
  THEME_STORAGE_KEY,
  ThemeMode,
  UTM_STORAGE_KEY,
  computeScrollProgressPct,
  extractUtmParamsFromSearch,
  mergeUtmAttribution,
  parseCookieConsent,
  parseStoredTheme,
  searchSiteCatalog,
  shouldShowScrollToTop,
} from "@/utils/siteEnhancements";

interface SiteExperienceChromeProps {
  children: React.ReactNode;
  /** Preview hooks used by isolated SSR regression tests */
  previewCookieBanner?: boolean;
  previewSearchOpen?: boolean;
}

function applyThemeToDocument(theme: ThemeMode): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.dataset.theme = theme;
  if (theme === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
  root.style.colorScheme = theme;
}

export const SiteExperienceChrome: React.FC<SiteExperienceChromeProps> = ({
  children,
  previewCookieBanner = false,
  previewSearchOpen = false,
}) => {
  const pathname = usePathname();
  const router = useRouter();
  const { user, isAuthenticated } = useAuth();

  // Theme state
  const [theme, setTheme] = useState<ThemeMode>("light");
  const themeRef = useRef<ThemeMode>("light");
  const [cookieConsent, setCookieConsent] = useState<CookiePreferences | null>(
    null
  );
  const [cookieBannerOpen, setCookieBannerOpen] = useState<boolean>(
    previewCookieBanner
  );
  const [cookiePrefsExpanded, setCookiePrefsExpanded] =
    useState<boolean>(false);
  const [draftPrefToggle, setDraftPrefToggle] = useState<boolean>(true);
  const [draftUtmToggle, setDraftUtmToggle] = useState<boolean>(false);

  // Scroll progress & scroll-to-top state
  const [scrollPct, setScrollPct] = useState<number>(0);
  const [showScrollTop, setShowScrollTop] = useState<boolean>(false);

  // Full-site search modal state
  const [searchOpen, setSearchOpen] = useState<boolean>(previewSearchOpen);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedIndex, setSelectedIndex] = useState<number>(0);
  const [searchHubs, setSearchHubs] = useState<Location[]>([]);
  const [searchBookings, setSearchBookings] = useState<NormalizedBookingDetail[]>(
    []
  );
  const [searchRequests, setSearchRequests] = useState<NormalizedRideRequest[]>(
    []
  );
  const [searchLoadingData, setSearchLoadingData] = useState<boolean>(false);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const fetchedSearchContextRef = useRef<boolean>(false);

  // Floating contact / support modal state
  const [helpOpen, setHelpOpen] = useState<boolean>(false);

  // Initialize theme + cookie preferences from localStorage safely
  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      try {
        const storedConsent = parseCookieConsent(
          localStorage.getItem(COOKIE_CONSENT_STORAGE_KEY)
        );
        if (storedConsent) {
          setCookieConsent(storedConsent);
          setCookieBannerOpen(false);
          setDraftPrefToggle(storedConsent.preferences);
          setDraftUtmToggle(storedConsent.analytics_utm);
          if (storedConsent.preferences) {
            const initialTheme = parseStoredTheme(
              localStorage.getItem(THEME_STORAGE_KEY)
            );
            setTheme(initialTheme);
            applyThemeToDocument(initialTheme);
          } else {
            applyThemeToDocument("light");
          }
        } else {
          setCookieBannerOpen(true);
          const initialTheme = parseStoredTheme(
            localStorage.getItem(THEME_STORAGE_KEY)
          );
          setTheme(initialTheme);
          applyThemeToDocument(initialTheme);
        }
      } catch {
        applyThemeToDocument("light");
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  // Capture & persist UTM attribution cleanly without altering navigation
  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const storedConsent = parseCookieConsent(
        localStorage.getItem(COOKIE_CONSENT_STORAGE_KEY)
      );
      const utmAllowed = Boolean(storedConsent?.analytics_utm);
      if (!utmAllowed) return;
      const incoming = extractUtmParamsFromSearch(window.location.search);
      const merged = mergeUtmAttribution(
        sessionStorage.getItem(UTM_STORAGE_KEY),
        incoming,
        pathname || window.location.pathname || "/",
        true
      );
      if (merged) {
        sessionStorage.setItem(UTM_STORAGE_KEY, JSON.stringify(merged));
      }
    } catch {
      // Ignore storage access restrictions gracefully
    }
  }, [pathname, cookieConsent?.analytics_utm]);

  // Sync theme state to <html> attributes and notify sibling nav controls
  useEffect(() => {
    themeRef.current = theme;
    applyThemeToDocument(theme);
    if (typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("rovana:theme-changed", { detail: theme })
      );
    }
  }, [theme]);

  const handleToggleTheme = useCallback(() => {
    const next: ThemeMode = themeRef.current === "dark" ? "light" : "dark";
    themeRef.current = next;
    applyThemeToDocument(next);
    setTheme(next);
    try {
      const storedConsent = parseCookieConsent(
        localStorage.getItem(COOKIE_CONSENT_STORAGE_KEY)
      );
      if (!storedConsent || storedConsent.preferences) {
        localStorage.setItem(THEME_STORAGE_KEY, next);
      }
    } catch {
      // Ignore storage errors
    }
  }, []);

  const persistCookieDecision = useCallback(
    (preferences: boolean, analyticsUtm: boolean) => {
      const next: CookiePreferences = {
        essential: true,
        preferences,
        analytics_utm: analyticsUtm,
        updated_at: new Date().toISOString(),
      };
      setCookieConsent(next);
      setCookieBannerOpen(false);
      setCookiePrefsExpanded(false);
      setDraftPrefToggle(preferences);
      setDraftUtmToggle(analyticsUtm);
      try {
        localStorage.setItem(COOKIE_CONSENT_STORAGE_KEY, JSON.stringify(next));
        if (!preferences) {
          localStorage.removeItem(THEME_STORAGE_KEY);
        } else {
          localStorage.setItem(THEME_STORAGE_KEY, theme);
        }
        if (!analyticsUtm) {
          sessionStorage.removeItem(UTM_STORAGE_KEY);
        } else {
          const incoming = extractUtmParamsFromSearch(window.location.search);
          const merged = mergeUtmAttribution(
            sessionStorage.getItem(UTM_STORAGE_KEY),
            incoming,
            pathname || "/",
            true
          );
          if (merged) {
            sessionStorage.setItem(UTM_STORAGE_KEY, JSON.stringify(merged));
          }
        }
      } catch {
        // Ignore storage errors
      }
    },
    [pathname, theme]
  );

  // Track vertical scroll progress & scroll-to-top visibility
  useEffect(() => {
    const updateScroll = () => {
      const scrollY = window.scrollY || window.pageYOffset || 0;
      const scrollHeight = document.documentElement.scrollHeight || 0;
      const clientHeight =
        window.innerHeight || document.documentElement.clientHeight || 0;
      setScrollPct(computeScrollProgressPct(scrollY, scrollHeight, clientHeight));
      setShowScrollTop(shouldShowScrollToTop(scrollY));
    };

    updateScroll();
    window.addEventListener("scroll", updateScroll, { passive: true });
    window.addEventListener("resize", updateScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", updateScroll);
      window.removeEventListener("resize", updateScroll);
    };
  }, [pathname]);

  // Keyboard shortcut (Ctrl+K / Cmd+K) and cross-component custom events
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        if (searchOpen) setSearchOpen(false);
        if (helpOpen) setHelpOpen(false);
      }
    };
    const onOpenSearch = () => setSearchOpen(true);
    const onOpenCookies = () => {
      const current = cookieConsent || DEFAULT_COOKIE_PREFERENCES;
      setDraftPrefToggle(current.preferences);
      setDraftUtmToggle(current.analytics_utm);
      setCookiePrefsExpanded(true);
      setCookieBannerOpen(true);
    };
    const onToggleThemeEvt = () => handleToggleTheme();

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("rovana:open-search", onOpenSearch);
    window.addEventListener("rovana:open-cookie-preferences", onOpenCookies);
    window.addEventListener("rovana:toggle-theme", onToggleThemeEvt);

    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("rovana:open-search", onOpenSearch);
      window.removeEventListener("rovana:open-cookie-preferences", onOpenCookies);
      window.removeEventListener("rovana:toggle-theme", onToggleThemeEvt);
    };
  }, [cookieConsent, handleToggleTheme, helpOpen, searchOpen]);

  // Focus search input and hydrate live hubs & authenticated rides on demand
  useEffect(() => {
    if (!searchOpen) return;
    window.setTimeout(() => {
      searchInputRef.current?.focus();
    }, 20);

    if (fetchedSearchContextRef.current) return;
    fetchedSearchContextRef.current = true;
    setSearchLoadingData(true);

    const tasks: Promise<void>[] = [
      api
        .getLocations()
        .then((locs) => setSearchHubs(locs))
        .catch(() => {}),
    ];
    if (isAuthenticated) {
      tasks.push(
        api
          .listNormalizedBookings({ limit: 15 })
          .then((items) => setSearchBookings(Array.isArray(items) ? items : []))
          .catch(() => {}),
        api
          .listNormalizedRideRequests({ limit: 15 })
          .then((items) => setSearchRequests(Array.isArray(items) ? items : []))
          .catch(() => {})
      );
    }

    void Promise.all(tasks).finally(() => {
      setSearchLoadingData(false);
    });
  }, [isAuthenticated, searchOpen]);

  // Reset search fetch cache when auth state changes
  useEffect(() => {
    fetchedSearchContextRef.current = false;
  }, [isAuthenticated]);

  const searchResults = useMemo(
    () =>
      searchSiteCatalog({
        query: searchQuery,
        role: user?.role || null,
        hubs: searchHubs,
        bookings: isAuthenticated ? searchBookings : [],
        requests: isAuthenticated ? searchRequests : [],
      }),
    [searchQuery, user?.role, searchHubs, isAuthenticated, searchBookings, searchRequests]
  );

  const safeSelectedIndex =
    searchResults.length > 0 ? Math.min(selectedIndex, searchResults.length - 1) : 0;

  const handleSearchKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (searchResults.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setSelectedIndex((safeSelectedIndex + 1) % searchResults.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setSelectedIndex(
        (safeSelectedIndex - 1 + searchResults.length) % searchResults.length
      );
    } else if (e.key === "Enter") {
      e.preventDefault();
      const target = searchResults[safeSelectedIndex];
      if (target) {
        setSearchOpen(false);
        router.push(target.href);
      }
    }
  };

  const handleScrollToTop = () => {
    const prefersReduced =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({
      top: 0,
      behavior: prefersReduced ? "auto" : "smooth",
    });
  };

  return (
    <>
      {/* Global 2px Scroll Progress Indicator */}
      <div
        aria-hidden="true"
        className="no-print fixed top-0 left-0 right-0 lg:left-60 h-0.5 z-50 bg-transparent pointer-events-none"
      >
        <div
          className="h-full bg-[#14533C] transition-[width] duration-75"
          style={{ width: `${scrollPct}%` }}
        />
      </div>

      {/* Desktop Sticky Utility Header (Search + Theme Toggle) */}
      <header className="no-print hidden lg:flex sticky top-0 z-25 bg-white border-b border-[#E2E4E0] px-10 py-3 items-center justify-between gap-4">
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          aria-label="Open full-site search"
          className="w-full max-w-md flex items-center justify-between gap-3 px-3.5 py-2 rounded-lg border border-[#E2E4E0] bg-[#F7F7F5] hover:bg-[#EFEFED] text-xs text-[#6E7571] transition-colors cursor-pointer"
        >
          <span className="flex items-center gap-2 truncate">
            <Search className="h-3.5 w-3.5 text-[#14533C] shrink-0" />
            <span className="truncate">
              Search pages, hubs, rides, and FAQs...
            </span>
          </span>
          <kbd className="px-1.5 py-0.5 rounded bg-white border border-[#E2E4E0] text-[10px] font-mono text-[#4B524E] shrink-0">
            Ctrl K
          </kbd>
        </button>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={handleToggleTheme}
            aria-label={
              theme === "dark" ? "Switch to light mode" : "Switch to dark mode"
            }
            aria-pressed={theme === "dark"}
            className="btn-secondary px-3 py-1.5 text-xs"
          >
            {theme === "dark" ? (
              <>
                <Sun className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Light</span>
              </>
            ) : (
              <>
                <Moon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Dark</span>
              </>
            )}
          </button>
        </div>
      </header>

      {/* Main Content Slot */}
      {children}

      {/* Floating Scroll-to-Top & Contact/Help Action Stack */}
      <div className="no-print fixed bottom-20 right-4 lg:bottom-6 lg:right-6 z-30 flex flex-col items-end gap-2">
        {showScrollTop && (
          <button
            type="button"
            onClick={handleScrollToTop}
            aria-label="Scroll to top"
            title="Scroll to top"
            className="h-10 w-10 rounded-lg bg-white border border-[#C7CBC4] text-[#111312] hover:bg-[#EFEFED] shadow-sm flex items-center justify-center transition-colors cursor-pointer"
          >
            <ArrowUp className="h-4 w-4" aria-hidden="true" />
          </button>
        )}

        <button
          type="button"
          onClick={() => setHelpOpen(true)}
          aria-label="Open help and contact options"
          className="h-10 px-3.5 rounded-lg bg-[#14533C] hover:bg-[#0F402E] text-white text-xs font-semibold shadow-sm inline-flex items-center gap-1.5 transition-colors cursor-pointer"
        >
          <LifeBuoy className="h-4 w-4" aria-hidden="true" />
          <span>Help</span>
        </button>
      </div>

      {/* Full-Site Search Dialog */}
      {searchOpen && (
        <div
          className="no-print fixed inset-0 z-50 bg-[#111312]/45 flex items-start justify-center p-4 sm:pt-16 overflow-y-auto"
          onClick={() => setSearchOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Search Rovana website"
            className="w-full max-w-2xl rounded-xl bg-white border border-[#E2E4E0] shadow-md overflow-hidden text-[#111312]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-2.5 px-4 py-3 border-b border-[#E2E4E0]">
              <Search className="h-4 w-4 text-[#14533C] shrink-0" />
              <input
                ref={searchInputRef}
                type="search"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setSelectedIndex(0);
                }}
                onKeyDown={handleSearchKeyDown}
                placeholder="Search pages, corridor hubs, FAQs, ride requests, or bookings..."
                aria-label="Search site catalog"
                className="w-full text-sm bg-transparent text-[#111312] placeholder-[#6E7571] focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setSearchOpen(false)}
                aria-label="Close search"
                className="p-1.5 rounded-md text-[#6E7571] hover:text-[#111312] hover:bg-[#EFEFED]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="max-h-96 overflow-y-auto divide-y divide-[#E2E4E0]">
              {searchLoadingData && searchResults.length === 0 ? (
                <div className="p-6 text-center text-xs text-[#6E7571]">
                  Loading searchable corridor hubs and rides...
                </div>
              ) : searchResults.length === 0 ? (
                <div className="p-8 text-center space-y-1">
                  <p className="text-sm font-semibold text-[#111312]">
                    No matching results for &ldquo;{searchQuery}&rdquo;
                  </p>
                  <p className="text-xs text-[#6E7571]">
                    Try searching a hub name (CSMT, BKC, Bandra), booking,
                    driver verification, or FAQ topic.
                  </p>
                </div>
              ) : (
                searchResults.map((item, idx) => {
                  const active = idx === safeSelectedIndex;
                  return (
                    <Link
                      key={item.id}
                      href={item.href}
                      onClick={() => setSearchOpen(false)}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`px-4 py-3 flex items-center justify-between gap-3 transition-colors ${
                        active ? "bg-[#ECF3F0]" : "hover:bg-[#F7F7F5]"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#EFEFED] text-[#4B524E] border border-[#E2E4E0]">
                            {item.category}
                          </span>
                          <p className="text-sm font-semibold text-[#111312] truncate">
                            {item.title}
                          </p>
                        </div>
                        <p className="text-xs text-[#6E7571] truncate mt-1">
                          {item.subtitle}
                        </p>
                      </div>
                      <ChevronRight className="h-4 w-4 text-[#6E7571] shrink-0" />
                    </Link>
                  );
                })
              )}
            </div>

            <div className="px-4 py-2.5 bg-[#F7F7F5] border-t border-[#E2E4E0] flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#6E7571]">
              <span>Use Arrow keys to navigate, Enter to open, Esc to close</span>
              {searchLoadingData && <span>Syncing live hubs...</span>}
            </div>
          </div>
        </div>
      )}

      {/* Floating Contact & Help Modal */}
      {helpOpen && (
        <div
          className="no-print fixed inset-0 z-50 bg-[#111312]/45 flex items-center justify-center p-4"
          onClick={() => setHelpOpen(false)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="rovana-help-title"
            className="w-full max-w-md rounded-xl bg-white border border-[#E2E4E0] shadow-md p-6 space-y-4 text-[#111312]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-[#E2E4E0] pb-3">
              <div className="flex items-center gap-2">
                <HelpCircle className="h-5 w-5 text-[#14533C]" />
                <div>
                  <h2
                    id="rovana-help-title"
                    className="text-base font-semibold text-[#111312]"
                  >
                    Rovana Help &amp; Support
                  </h2>
                  <p className="text-xs text-[#6E7571]">
                    Navigation assistance, safety reporting, and operator contact
                  </p>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close help dialog"
                onClick={() => setHelpOpen(false)}
                className="p-1.5 rounded-md text-[#6E7571] hover:text-[#111312] hover:bg-[#EFEFED]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs">
              <div className="surface-subtle p-3.5 space-y-2">
                <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                  <Mail className="h-3.5 w-3.5 text-[#14533C]" />
                  Platform Support Email
                </p>
                <div className="flex items-center justify-between gap-2">
                  <a
                    href={`mailto:${SUPPORT_CONTACT_EMAIL}`}
                    className="font-mono font-semibold text-[#14533C] hover:underline truncate"
                  >
                    {SUPPORT_CONTACT_EMAIL}
                  </a>
                  <CopyButton
                    value={SUPPORT_CONTACT_EMAIL}
                    label="Copy"
                    ariaLabel="Copy support email"
                  />
                </div>
              </div>

              <div className="surface-subtle p-3.5 space-y-1.5">
                <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                  <ShieldAlert className="h-3.5 w-3.5 text-[#9A5B13]" />
                  In-Trip Safety Incident Reporting
                </p>
                <p className="text-[#4B524E] leading-relaxed">
                  For active trip incidents, open your shared trip screen from
                  My Bookings to alert platform administrators directly. Emergency
                  reporting alerts platform admins and does not dispatch public
                  emergency responders.
                </p>
              </div>

              <div className="grid grid-cols-2 gap-2 pt-1">
                <Link
                  href="/how-it-works"
                  onClick={() => setHelpOpen(false)}
                  className="btn-secondary py-2 px-3 text-xs"
                >
                  <Compass className="h-3.5 w-3.5" />
                  Read FAQs
                </Link>
                <Link
                  href="/trips"
                  onClick={() => setHelpOpen(false)}
                  className="btn-primary py-2 px-3 text-xs"
                >
                  My Bookings
                  <ExternalLink className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Cookie Consent & Preferences Banner */}
      {cookieBannerOpen && (
        <aside
          aria-label="Cookie preferences"
          className="no-print fixed bottom-20 left-4 right-4 sm:right-auto sm:w-[27rem] lg:left-64 lg:bottom-5 z-45 rounded-xl bg-white border border-[#E2E4E0] shadow-md p-4 text-[#111312] space-y-3"
        >
          <div className="flex items-start justify-between gap-2.5">
            <div className="flex items-start gap-2.5">
              <div className="h-8 w-8 rounded-lg bg-[#ECF3F0] text-[#14533C] flex items-center justify-center shrink-0">
                <Cookie className="h-4 w-4" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs font-semibold text-[#111312]">
                  Privacy &amp; Cookie Preferences
                </p>
                <p className="text-[11px] text-[#4B524E] leading-relaxed mt-0.5">
                  Essential storage keeps authentication and security active.
                  Optional storage remembers theme choice and UTM campaign tags.
                </p>
              </div>
            </div>
          </div>

          {cookiePrefsExpanded && (
            <div className="surface-subtle p-3 space-y-2 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-[#111312]">
                  Essential session &amp; security
                </span>
                <span className="text-[11px] font-semibold text-[#14533C]">
                  Always active
                </span>
              </div>
              <label className="flex items-center justify-between gap-2 cursor-pointer">
                <span className="text-[#4B524E]">
                  UI preferences (Dark / Light theme)
                </span>
                <input
                  type="checkbox"
                  checked={draftPrefToggle}
                  onChange={(e) => setDraftPrefToggle(e.target.checked)}
                  className="h-4 w-4 accent-[#14533C]"
                />
              </label>
              <label className="flex items-center justify-between gap-2 cursor-pointer">
                <span className="text-[#4B524E]">
                  Campaign attribution (UTM parameters)
                </span>
                <input
                  type="checkbox"
                  checked={draftUtmToggle}
                  onChange={(e) => setDraftUtmToggle(e.target.checked)}
                  className="h-4 w-4 accent-[#14533C]"
                />
              </label>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => persistCookieDecision(true, true)}
              className="btn-primary px-3 py-1.5 text-xs"
            >
              Accept All
            </button>
            <button
              type="button"
              onClick={() => persistCookieDecision(false, false)}
              className="btn-secondary px-3 py-1.5 text-xs"
            >
              Reject Non-Essential
            </button>
            {cookiePrefsExpanded ? (
              <button
                type="button"
                onClick={() =>
                  persistCookieDecision(draftPrefToggle, draftUtmToggle)
                }
                className="px-3 py-1.5 rounded-lg text-xs font-semibold text-[#14533C] hover:bg-[#ECF3F0] transition-colors cursor-pointer"
              >
                Save Preferences
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setCookiePrefsExpanded(true)}
                className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-[#4B524E] hover:bg-[#EFEFED] inline-flex items-center gap-1 transition-colors cursor-pointer"
              >
                <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
                Preferences
              </button>
            )}
          </div>
        </aside>
      )}
    </>
  );
};
