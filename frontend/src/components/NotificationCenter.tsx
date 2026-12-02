"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Bell,
  Check,
  CheckCheck,
  ChevronRight,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/services/api";
import type { UserNotification } from "@/types";
import { projectNotificationForSafeDisplay } from "@/utils/normalizedUtils";

const PAGE_SIZE = 15;
const POLL_INTERVAL_MS = 30000;

export interface NotificationCenterProps {
  variant?: "sidebar" | "compact";
  initialOpen?: boolean;
  initialNotifications?: UserNotification[];
  initialUnreadCount?: number;
  initialError?: string | null;
}

function getCategoryBadgeClasses(category: string): string {
  switch (category) {
    case "booking":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "match":
      return "bg-sky-50 text-sky-700 border-sky-200";
    case "trip":
      return "bg-indigo-50 text-indigo-700 border-indigo-200";
    case "driver_fleet":
      return "bg-amber-50 text-amber-800 border-amber-200";
    case "admin_ops":
      return "bg-purple-50 text-purple-700 border-purple-200";
    case "account":
      return "bg-rose-50 text-rose-700 border-rose-200";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export default function NotificationCenter({
  variant = "sidebar",
  initialOpen = false,
  initialNotifications = [],
  initialUnreadCount = 0,
  initialError = null,
}: NotificationCenterProps) {
  const { user, isAuthenticated, isLoading: authLoading } = useAuth();
  const [open, setOpen] = useState(initialOpen);
  const [filterMode, setFilterMode] = useState<"all" | "unread">("all");
  const [items, setItems] = useState<UserNotification[]>(initialNotifications);
  const [total, setTotal] = useState<number>(initialNotifications.length);
  const [unreadCount, setUnreadCount] = useState<number>(initialUnreadCount);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busyAll, setBusyAll] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(initialError);

  const openRef = useRef(open);
  const filterRef = useRef(filterMode);

  useEffect(() => {
    openRef.current = open;
    filterRef.current = filterMode;
  }, [open, filterMode]);

  const fetchUnreadCount = useCallback(async () => {
    if (!isAuthenticated || authLoading) return;
    try {
      const res = await api.getUnreadNotificationCount();
      setUnreadCount(res.unread_count);
    } catch {
      // Keep badge non-intrusive if background poll transiently fails
    }
  }, [isAuthenticated, authLoading]);

  const fetchNotificationsPage = useCallback(
    async (mode: "all" | "unread", offset: number, append: boolean) => {
      if (!isAuthenticated || authLoading) return;
      try {
        const res = await api.listNotifications({
          is_read: mode === "unread" ? false : undefined,
          limit: PAGE_SIZE,
          offset,
        });
        setItems((prev) => {
          if (!append) return res.items;
          const seen = new Set(prev.map((n) => n.id));
          return [...prev, ...res.items.filter((n) => !seen.has(n.id))];
        });
        setTotal(res.total);
        setUnreadCount(res.unread_count);
        setErrorMsg(null);
      } catch (err) {
        const msg =
          err instanceof Error && err.message
            ? err.message
            : "Could not load notifications right now.";
        setErrorMsg(msg);
      } finally {
        setLoadingList(false);
        setLoadingMore(false);
      }
    },
    [isAuthenticated, authLoading]
  );

  // Initial unread fetch, polling, focus sync, and cross-page event refresh
  useEffect(() => {
    if (!isAuthenticated || authLoading) return;

    let cancelled = false;
    const syncNow = async () => {
      try {
        if (openRef.current) {
          const res = await api.listNotifications({
            is_read: filterRef.current === "unread" ? false : undefined,
            limit: PAGE_SIZE,
            offset: 0,
          });
          if (!cancelled) {
            setItems(res.items);
            setTotal(res.total);
            setUnreadCount(res.unread_count);
            setErrorMsg(null);
          }
        } else {
          const res = await api.getUnreadNotificationCount();
          if (!cancelled) {
            setUnreadCount(res.unread_count);
          }
        }
      } catch {
        // Non-blocking background sync
      }
    };

    void syncNow();

    const intervalId = window.setInterval(() => {
      void syncNow();
    }, POLL_INTERVAL_MS);

    const handleFocus = () => {
      void syncNow();
    };
    const handleRefreshEvent = () => {
      void syncNow();
    };

    window.addEventListener("focus", handleFocus);
    window.addEventListener("rovana:notifications-refresh", handleRefreshEvent);

    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
      window.removeEventListener("focus", handleFocus);
      window.removeEventListener(
        "rovana:notifications-refresh",
        handleRefreshEvent
      );
    };
  }, [isAuthenticated, authLoading]);

  // Escape key closes panel
  useEffect(() => {
    if (!open || typeof window === "undefined") return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open]);

  if (!isAuthenticated || !user) {
    return null;
  }

  const handleToggleOpen = () => {
    const nextOpen = !open;
    setOpen(nextOpen);
    if (nextOpen) {
      setLoadingList(true);
      setErrorMsg(null);
      void fetchNotificationsPage(filterMode, 0, false);
    }
  };

  const handleFilterChange = (nextMode: "all" | "unread") => {
    setFilterMode(nextMode);
    setLoadingList(true);
    setErrorMsg(null);
    void fetchNotificationsPage(nextMode, 0, false);
  };

  const handleManualRefresh = () => {
    setLoadingList(true);
    setErrorMsg(null);
    void fetchNotificationsPage(filterMode, 0, false);
  };

  const handleMarkRead = async (id: string) => {
    if (busyId === id) return;
    setBusyId(id);
    try {
      const updated = await api.markNotificationRead(id);
      setItems((prev) =>
        filterMode === "unread"
          ? prev.filter((item) => item.id !== id)
          : prev.map((item) => (item.id === id ? updated : item))
      );
      if (filterMode === "unread") {
        setTotal((prev) => Math.max(0, prev - 1));
      }
      setUnreadCount((prev) => Math.max(0, prev - 1));
      void fetchUnreadCount();
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to mark notification read."
      );
    } finally {
      setBusyId(null);
    }
  };

  const handleMarkAllRead = async () => {
    if (busyAll || unreadCount === 0) return;
    setBusyAll(true);
    try {
      const res = await api.markAllNotificationsRead();
      const nowIso = new Date().toISOString();
      setItems((prev) =>
        filterMode === "unread"
          ? []
          : prev.map((item) =>
              item.is_read ? item : { ...item, is_read: true, read_at: nowIso }
            )
      );
      if (filterMode === "unread") {
        setTotal(0);
      }
      setUnreadCount(res.unread_count);
      setErrorMsg(null);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to mark all as read."
      );
    } finally {
      setBusyAll(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (busyId === id) return;
    setBusyId(id);
    try {
      const res = await api.deleteNotification(id);
      setItems((prev) => prev.filter((item) => item.id !== id));
      setTotal((prev) => Math.max(0, prev - 1));
      setUnreadCount(res.unread_count);
      setErrorMsg(null);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : "Failed to delete notification."
      );
    } finally {
      setBusyId(null);
    }
  };

  const handleLoadMore = () => {
    if (loadingMore || items.length >= total) return;
    setLoadingMore(true);
    void fetchNotificationsPage(filterMode, items.length, true);
  };

  const badgeLabel = unreadCount > 99 ? "99+" : String(unreadCount);

  return (
    <>
      {variant === "compact" ? (
        <button
          type="button"
          onClick={handleToggleOpen}
          aria-label="Open notifications"
          aria-expanded={open}
          aria-controls="notification-center-panel"
          className="relative inline-flex items-center justify-center w-10 h-10 rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 hover:text-slate-900 transition-colors cursor-pointer"
        >
          <Bell className="w-5 h-5" />
          {unreadCount > 0 && (
            <span
              aria-live="polite"
              className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-[#14533C] text-white text-[10px] font-bold flex items-center justify-center"
            >
              {badgeLabel}
            </span>
          )}
        </button>
      ) : (
        <button
          type="button"
          onClick={handleToggleOpen}
          aria-label="Open notifications"
          aria-expanded={open}
          aria-controls="notification-center-panel"
          className={`w-full flex items-center justify-between px-3 py-2 rounded-lg border text-xs font-semibold transition-colors cursor-pointer ${
            open
              ? "bg-[#ECF3F0] border-[#14533C]/30 text-[#14533C]"
              : "bg-white border-[#E2E4E0] text-[#4B524E] hover:bg-[#F7F7F5] hover:text-[#111312]"
          }`}
        >
          <span className="flex items-center gap-2">
            <Bell className="w-4 h-4 text-[#14533C]" />
            <span>Notifications</span>
          </span>
          {unreadCount > 0 ? (
            <span
              aria-live="polite"
              className="px-2 py-0.5 rounded-md bg-[#14533C] text-white text-[11px] font-bold"
            >
              {badgeLabel}
            </span>
          ) : (
            <span className="text-[11px] text-[#6E7571] font-medium">
              All read
            </span>
          )}
        </button>
      )}

      {open && (
        <>
          <div
            aria-hidden="true"
            onClick={() => setOpen(false)}
            className="fixed inset-0 bg-[#111312]/25 z-[55]"
          />

          <section
            id="notification-center-panel"
            role="dialog"
            aria-label="Notifications"
            className="fixed top-16 right-3 left-3 sm:left-auto sm:right-5 md:top-5 z-[60] sm:w-[25rem] max-h-[min(38rem,calc(100vh-5rem))] flex flex-col rounded-xl bg-white border border-[#E2E4E0] shadow-lg overflow-hidden"
          >
            {/* Header */}
            <div className="px-4 py-3.5 border-b border-[#E2E4E0] bg-[#F7F7F5] flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <Bell className="w-4 h-4 text-[#14533C] shrink-0" />
                <div className="min-w-0">
                  <h2 className="text-sm font-bold text-[#111312] flex items-center gap-2">
                    Notifications
                    {unreadCount > 0 && (
                      <span className="px-2 py-0.5 rounded-md bg-[#14533C] text-white text-[11px] font-semibold">
                        {badgeLabel} unread
                      </span>
                    )}
                  </h2>
                </div>
              </div>

              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  onClick={handleManualRefresh}
                  title="Refresh notifications"
                  aria-label="Refresh notifications"
                  className="p-2 rounded-lg text-[#6E7571] hover:text-[#111312] hover:bg-[#EFEFED] transition-colors cursor-pointer"
                >
                  <RefreshCw
                    className={`w-4 h-4 ${loadingList ? "animate-spin" : ""}`}
                  />
                </button>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  title="Close notifications"
                  aria-label="Close notifications"
                  className="p-2 rounded-lg text-[#6E7571] hover:text-[#111312] hover:bg-[#EFEFED] transition-colors cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Filter & Bulk Action Bar */}
            <div className="px-4 py-2.5 border-b border-[#E2E4E0] flex items-center justify-between gap-2 bg-white">
              <div className="inline-flex rounded-lg bg-[#EFEFED] p-0.5 text-xs font-medium">
                <button
                  type="button"
                  onClick={() => handleFilterChange("all")}
                  className={`px-2.5 py-1 rounded-md transition-colors cursor-pointer ${
                    filterMode === "all"
                      ? "bg-white text-[#111312] font-semibold border border-[#E2E4E0]"
                      : "text-[#6E7571] hover:text-[#111312]"
                  }`}
                >
                  All
                </button>
                <button
                  type="button"
                  onClick={() => handleFilterChange("unread")}
                  className={`px-2.5 py-1 rounded-md transition-colors cursor-pointer ${
                    filterMode === "unread"
                      ? "bg-white text-[#111312] font-semibold border border-[#E2E4E0]"
                      : "text-[#6E7571] hover:text-[#111312]"
                  }`}
                >
                  Unread
                </button>
              </div>

              <button
                type="button"
                onClick={handleMarkAllRead}
                disabled={busyAll || unreadCount === 0}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-semibold text-[#14533C] hover:bg-[#ECF3F0] disabled:opacity-40 disabled:pointer-events-none transition-colors cursor-pointer"
              >
                <CheckCheck className="w-3.5 h-3.5" />
                Mark all read
              </button>
            </div>

            {/* Error Alert */}
            {errorMsg && (
              <div
                role="alert"
                className="mx-4 mt-3 px-3 py-2 rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 text-xs text-[#B42318] flex items-center justify-between gap-2"
              >
                <span className="truncate">{errorMsg}</span>
                <button
                  type="button"
                  onClick={handleManualRefresh}
                  className="font-semibold underline shrink-0 cursor-pointer"
                >
                  Retry
                </button>
              </div>
            )}

            {/* Notification List Body */}
            <div className="flex-1 overflow-y-auto divide-y divide-[#E2E4E0]">
              {loadingList && items.length === 0 ? (
                <div className="p-6 text-center text-xs text-[#6E7571]">
                  Loading your notifications...
                </div>
              ) : items.length === 0 ? (
                <div className="p-8 text-center">
                  <div className="w-10 h-10 rounded-full bg-[#EFEFED] text-[#6E7571] flex items-center justify-center mx-auto mb-2.5">
                    <Bell className="w-5 h-5" />
                  </div>
                  <p className="text-sm font-semibold text-[#111312]">
                    {filterMode === "unread"
                      ? "No unread notifications"
                      : "You are all caught up"}
                  </p>
                  <p className="text-xs text-[#6E7571] mt-1">
                    {filterMode === "unread"
                      ? "Switch to All to review past updates."
                      : "New booking, trip, match, and fleet updates will appear here."}
                  </p>
                </div>
              ) : (
                items.map((raw) => {
                  const view = projectNotificationForSafeDisplay(raw, user.role);
                  const isBusy = busyId === view.id;

                  return (
                    <article
                      key={view.id}
                      className={`p-4 transition-colors ${
                        view.isRead
                          ? "bg-white hover:bg-[#F7F7F5]"
                          : "bg-[#ECF3F0]/55 hover:bg-[#ECF3F0]/80"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          {!view.isRead && (
                            <span
                              aria-label="Unread"
                              className="w-2 h-2 rounded-full bg-[#14533C] shrink-0"
                            />
                          )}
                          <span
                            className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${getCategoryBadgeClasses(
                              view.category
                            )}`}
                          >
                            {view.categoryLabel}
                          </span>
                        </div>
                        <span className="text-[11px] text-[#6E7571] shrink-0">
                          {view.createdAtLabel}
                        </span>
                      </div>

                      <h3 className="mt-1.5 text-xs font-semibold text-[#111312]">
                        {view.title}
                      </h3>
                      {view.message && (
                        <p className="mt-1 text-xs text-[#4B524E] leading-relaxed">
                          {view.message}
                        </p>
                      )}

                      <div className="mt-2.5 flex items-center justify-between gap-2">
                        <div>
                          {view.href && (
                            <Link
                              href={view.href}
                              onClick={() => {
                                if (!view.isRead) {
                                  void handleMarkRead(view.id);
                                }
                                setOpen(false);
                              }}
                              className="inline-flex items-center gap-1 text-xs font-semibold text-[#14533C] hover:text-[#0F402E]"
                            >
                              <span>View details</span>
                              <ChevronRight className="w-3.5 h-3.5" />
                            </Link>
                          )}
                        </div>

                        <div className="flex items-center gap-1">
                          {!view.isRead && (
                            <button
                              type="button"
                              onClick={() => void handleMarkRead(view.id)}
                              disabled={isBusy}
                              title="Mark as read"
                              aria-label="Mark as read"
                              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium text-[#4B524E] hover:text-[#14533C] hover:bg-[#ECF3F0] disabled:opacity-40 cursor-pointer"
                            >
                              <Check className="w-3.5 h-3.5" />
                              Read
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => void handleDelete(view.id)}
                            disabled={isBusy}
                            title="Delete notification"
                            aria-label="Delete notification"
                            className="p-1.5 rounded-md text-[#6E7571] hover:text-[#B42318] hover:bg-[#FEF3F2] disabled:opacity-40 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>
                    </article>
                  );
                })
              )}
            </div>

            {/* Footer Pagination */}
            {items.length < total && (
              <div className="px-4 py-2.5 border-t border-[#E2E4E0] bg-[#F7F7F5] text-center">
                <button
                  type="button"
                  onClick={handleLoadMore}
                  disabled={loadingMore}
                  className="w-full py-1.5 rounded-lg text-xs font-semibold text-[#111312] hover:bg-[#EFEFED] disabled:opacity-50 transition-colors cursor-pointer"
                >
                  {loadingMore
                    ? "Loading more..."
                    : `Load more (${items.length} of ${total})`}
                </button>
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
