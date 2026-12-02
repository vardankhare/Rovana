"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Compass,
  Car,
  Users,
  CalendarCheck,
  Route,
  HelpCircle,
  BarChart3,
  Menu,
  X,
  LogOut,
  ChevronRight,
  Search,
  Moon,
  Sun,
  Play,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import NotificationCenter from "@/components/NotificationCenter";

const NAV_ITEMS = [
  { name: "Overview", href: "/", icon: Compass },
  { name: "Book a Ride", href: "/book", icon: Car },
  { name: "Find Shared Rides", href: "/matches", icon: Users },
  { name: "My Bookings", href: "/trips", icon: CalendarCheck },
  { name: "Driver Hub", href: "/driver", icon: Route },
  { name: "How It Works", href: "/how-it-works", icon: HelpCircle },
  { name: "Explore Demo Ride", href: "/demo", icon: Play },
  { name: "Admin & Analytics", href: "/admin", icon: BarChart3 },
];

function isNavItemActive(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  if (href === "/") return pathname === "/";
  if (href === "/trips") {
    return (
      pathname.startsWith("/trips") ||
      pathname.startsWith("/bookings") ||
      pathname.startsWith("/shared-trips")
    );
  }
  return pathname.startsWith(href);
}

export const Navigation: React.FC = () => {
  const pathname = usePathname();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [isDarkTheme, setIsDarkTheme] = useState(false);
  const { user, isAuthenticated, logout } = useAuth();
  const visibleNavItems = NAV_ITEMS.filter(
    (item) => item.href !== "/admin" || user?.role === "admin"
  );

  useEffect(() => {
    if (typeof window === "undefined") return;
    const frame = window.requestAnimationFrame(() => {
      setIsDarkTheme(document.documentElement.dataset.theme === "dark");
    });
    const onThemeChanged = (evt: Event) => {
      const detail = (evt as CustomEvent<string>).detail;
      if (detail === "dark" || detail === "light") {
        setIsDarkTheme(detail === "dark");
      } else {
        setIsDarkTheme(document.documentElement.dataset.theme === "dark");
      }
    };
    window.addEventListener("rovana:theme-changed", onThemeChanged);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("rovana:theme-changed", onThemeChanged);
    };
  }, []);

  return (
    <>
      {/* Desktop Top Navigation */}
      <aside data-intro="navigation-shell" className="hidden lg:flex fixed top-0 inset-x-0 h-[68px] items-center bg-white text-[#111312] border-b border-[#E2E4E0] z-30">
        {/* Brand */}
        <div className="h-full shrink-0 px-5 flex items-center">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="h-8 w-8 rounded-lg overflow-hidden bg-[#030507] border border-[#28302C]/40 flex items-center justify-center shrink-0">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/icons/brand-mark.png"
                alt=""
                aria-hidden="true"
                className="h-full w-full object-cover"
              />
            </span>
            <div>
              <span className="font-bold text-lg tracking-tight text-[#111312] block leading-none">
                Rovana
              </span>
              <span className="text-[11px] text-[#6E7571] font-medium block mt-1">
                Shared Urban Mobility
              </span>
            </div>
          </Link>
        </div>

        {/* Links */}
        <nav data-intro="navigation-links" aria-label="Primary navigation" className="h-full flex-1 min-w-0 px-2 flex items-center justify-center gap-1 overflow-x-auto">
          {visibleNavItems.map((item) => {
            const isActive = isNavItemActive(pathname, item.href);
            const Icon = item.icon;

            return (
              <Link
                key={item.name}
                href={item.href}
                className={`flex items-center gap-2 px-3 py-2 rounded-lg text-xs xl:text-sm whitespace-nowrap font-medium transition-colors duration-150 ${
                  isActive
                    ? "bg-[#ECF3F0] text-[#14533C] font-semibold"
                    : "text-[#4B524E] hover:text-[#111312] hover:bg-[#F7F7F5]"
                }`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 ${
                    isActive ? "text-[#14533C]" : "text-[#6E7571]"
                  }`}
                  strokeWidth={1.9}
                />
                <span>{item.name}</span>
              </Link>
            );
          })}
        </nav>

        {/* Auth & Account Footer */}
        <div className="shrink-0 px-4">
          {isAuthenticated && user ? (
            <>
              <NotificationCenter variant="sidebar" />
              <div className="px-2.5 py-2 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="h-8 w-8 rounded-full bg-[#14533C] text-white flex items-center justify-center font-semibold text-xs shrink-0">
                    {user.full_name?.slice(0, 2).toUpperCase() || "US"}
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-[#111312] truncate">
                      {user.full_name}
                    </p>
                    <p className="text-[11px] text-[#6E7571] truncate">
                      {user.email || user.phone || "Verified account"}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={logout}
                  title="Sign Out"
                  aria-label="Sign Out"
                  className="p-1.5 rounded-md text-[#6E7571] hover:text-[#B42318] hover:bg-white transition-colors"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </div>
            </>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              <Link
                href="/login"
                className="btn-primary py-2 px-3 text-xs text-center"
              >
                Sign In
              </Link>
              <Link
                href="/signup"
                className="btn-secondary py-2 px-3 text-xs text-center"
              >
                Register
              </Link>
            </div>
          )}

          {user?.role === "admin" && (
            <Link
              href="/admin"
              className="flex items-center justify-between px-2.5 py-1.5 rounded-lg text-xs font-semibold text-[#14533C] hover:bg-[#ECF3F0] transition-colors"
            >
              <span>Live Judge Dashboard</span>
              <ChevronRight className="h-3.5 w-3.5" />
            </Link>
          )}
        </div>
      </aside>

      {/* Mobile Top Bar */}
      <header data-intro="navigation-shell" className="lg:hidden sticky top-0 left-0 right-0 z-40 bg-white border-b border-[#E2E4E0] px-4 py-3 flex items-center justify-between">
        <Link href="/" className="flex items-center gap-2">
          <span className="h-8 w-8 rounded-lg overflow-hidden bg-[#030507] border border-[#28302C]/40 flex items-center justify-center shrink-0">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/icons/brand-mark.png"
              alt=""
              aria-hidden="true"
              className="h-full w-full object-cover"
            />
          </span>
          <span className="font-bold text-base tracking-tight text-[#111312]">
            Rovana
          </span>
        </Link>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              if (typeof window !== "undefined") {
                window.dispatchEvent(new CustomEvent("rovana:open-search"));
              }
            }}
            aria-label="Search website"
            className="p-2 rounded-lg text-[#4B524E] hover:text-[#111312] hover:bg-[#EFEFED]"
          >
            <Search className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={() => {
              if (typeof window !== "undefined") {
                window.dispatchEvent(new CustomEvent("rovana:toggle-theme"));
              }
            }}
            aria-label={isDarkTheme ? "Switch to light mode" : "Switch to dark mode"}
            aria-pressed={isDarkTheme}
            className="p-2 rounded-lg text-[#4B524E] hover:text-[#111312] hover:bg-[#EFEFED]"
          >
            {isDarkTheme ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>

          {isAuthenticated && user ? (
            <>
              <NotificationCenter variant="compact" />
              <span className="text-xs font-semibold text-[#111312] px-2.5 py-1 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] truncate max-w-[96px]">
                {user.full_name?.split(" ")[0]}
              </span>
            </>
          ) : (
            <Link href="/login" className="btn-primary text-xs px-3 py-1.5">
              Sign In
            </Link>
          )}

          <button
            type="button"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="p-2 rounded-lg bg-white text-[#4B524E] hover:text-[#111312] border border-[#C7CBC4]"
            aria-label="Toggle navigation menu"
            aria-expanded={mobileMenuOpen}
          >
            {mobileMenuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </header>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="lg:hidden fixed inset-0 top-[57px] z-40 bg-white p-5 overflow-y-auto flex flex-col justify-between text-[#111312]">
          <div className="space-y-5">
            {isAuthenticated && user ? (
              <div className="p-3.5 rounded-xl bg-[#F7F7F5] border border-[#E2E4E0] flex items-center justify-between">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="h-9 w-9 rounded-full bg-[#14533C] text-white flex items-center justify-center font-semibold text-xs shrink-0">
                    {user.full_name?.slice(0, 2).toUpperCase()}
                  </div>
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-[#111312] truncate">
                      {user.full_name}
                    </p>
                    <p className="text-xs text-[#6E7571] truncate">
                      {user.email || user.phone || "Verified account"}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    logout();
                    setMobileMenuOpen(false);
                  }}
                  aria-label="Sign Out"
                  className="p-2 rounded-lg text-[#6E7571] hover:text-[#B42318]"
                >
                  <LogOut className="h-5 w-5" />
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2.5">
                <Link
                  href="/login"
                  onClick={() => setMobileMenuOpen(false)}
                  className="btn-primary py-2.5 text-xs"
                >
                  Sign In
                </Link>
                <Link
                  href="/signup"
                  onClick={() => setMobileMenuOpen(false)}
                  className="btn-secondary py-2.5 text-xs"
                >
                  Register
                </Link>
              </div>
            )}

            <nav aria-label="Mobile menu navigation" className="space-y-1">
              {visibleNavItems.map((item) => {
                const isActive = isNavItemActive(pathname, item.href);
                const Icon = item.icon;

                return (
                  <Link
                    key={item.name}
                    href={item.href}
                    onClick={() => setMobileMenuOpen(false)}
                    className={`flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium ${
                      isActive
                        ? "bg-[#ECF3F0] text-[#14533C] font-semibold"
                        : "text-[#4B524E] hover:bg-[#F7F7F5]"
                    }`}
                  >
                    <Icon
                      className={`h-4 w-4 ${isActive ? "text-[#14533C]" : "text-[#6E7571]"}`}
                      strokeWidth={1.9}
                    />
                    <span>{item.name}</span>
                  </Link>
                );
              })}
            </nav>
          </div>

          <p className="mt-8 pt-4 border-t border-[#E2E4E0] text-xs text-[#6E7571]">
            Rovana Shared Urban Mobility Platform
          </p>
        </div>
      )}

      {/* Mobile Bottom Bar */}
      <nav
        aria-label="Quick navigation"
        className="lg:hidden fixed bottom-0 left-0 right-0 z-40 bg-white border-t border-[#E2E4E0] px-2 py-2 flex items-center justify-around text-[#111312]"
      >
        {visibleNavItems.slice(0, 5).map((item) => {
          const isActive = isNavItemActive(pathname, item.href);
          const Icon = item.icon;

          return (
            <Link
              key={item.name}
              href={item.href}
              className={`flex flex-col items-center py-1 px-2 rounded-md text-[11px] font-medium transition-colors ${
                isActive ? "text-[#14533C] font-semibold" : "text-[#6E7571] hover:text-[#111312]"
              }`}
            >
              <Icon className={`h-4 w-4 mb-0.5 ${isActive ? "text-[#14533C]" : "text-[#6E7571]"}`} />
              <span className="truncate max-w-[60px] text-center">
                {item.name
                  .replace("Find Shared Rides", "Matches")
                  .replace("My Bookings", "Bookings")
                  .replace("Driver Hub", "Driver")}
              </span>
            </Link>
          );
        })}
      </nav>
    </>
  );
};
