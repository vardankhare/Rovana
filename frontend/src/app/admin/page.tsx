"use client";

import React, { useState, useEffect, useCallback } from "react";
import { Header } from "@/components/Header";
import { AuthGuard } from "@/components/AuthGuard";
import { AdminFleetApprovalPanel } from "@/components/AdminFleetApprovalPanel";
import { AdminOverviewAnalytics } from "@/components/admin/AdminOverviewAnalytics";
import { AdminTripManagementPanel } from "@/components/admin/AdminTripManagementPanel";
import { AdminUserManagementPanel } from "@/components/admin/AdminUserManagementPanel";
import { AdminOversightPanel } from "@/components/admin/AdminOversightPanel";
import { AdminTrackingHealthPanel } from "@/components/admin/AdminTrackingHealthPanel";
import { useAuth } from "@/context/AuthContext";
import { api, ApiError } from "@/services/api";
import { AdminPlatformAnalytics } from "@/types";
import {
  BarChart3,
  ShieldCheck,
  Compass,
  Users,
  Ticket,
  RefreshCw,
  Radio,
} from "lucide-react";

type AdminSectionTab =
  | "overview"
  | "fleet"
  | "trips"
  | "users"
  | "oversight"
  | "tracking";

function AdminOperationsContent() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<AdminSectionTab>("overview");
  const [analytics, setAnalytics] = useState<AdminPlatformAnalytics | null>(
    null
  );
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);

  const refreshAnalytics = useCallback(async () => {
    setAnalyticsLoading(true);
    setAnalyticsError(null);
    try {
      const summary = await api.adminGetPlatformAnalytics();
      setAnalytics(summary);
    } catch (err) {
      setAnalyticsError(
        err instanceof ApiError
          ? err.message
          : "Failed to load normalized platform metrics."
      );
    } finally {
      setAnalyticsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .adminGetPlatformAnalytics()
      .then((summary) => {
        if (!active) return;
        setAnalytics(summary);
        setAnalyticsError(null);
      })
      .catch((err) => {
        if (!active) return;
        setAnalyticsError(
          err instanceof ApiError
            ? err.message
            : "Failed to load normalized platform metrics."
        );
      })
      .finally(() => {
        if (active) setAnalyticsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const pendingFleetTotal =
    (analytics?.pending_driver_approvals ?? 0) +
    (analytics?.pending_vehicle_verifications ?? 0);

  const tabs: Array<{
    key: AdminSectionTab;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    badge?: number;
  }> = [
    { key: "overview", label: "Overview & Analytics", icon: BarChart3 },
    {
      key: "fleet",
      label: "Fleet Approvals",
      icon: ShieldCheck,
      badge: pendingFleetTotal > 0 ? pendingFleetTotal : undefined,
    },
    {
      key: "trips",
      label: "Trip Management",
      icon: Compass,
      badge:
        analytics && analytics.upcoming_trips + analytics.active_trips > 0
          ? analytics.upcoming_trips + analytics.active_trips
          : undefined,
    },
    { key: "users", label: "User Directory", icon: Users },
    { key: "oversight", label: "Bookings & Offers", icon: Ticket },
    { key: "tracking", label: "Tracking Health", icon: Radio },
  ];

  return (
    <div className="space-y-6 text-[#111312]">
      <Header
        title="Admin Operations Dashboard"
        subtitle="Real-time normalized metrics, manual fleet verification, trip lifecycle controls, user safety oversight, and booking audits."
        actionButton={
          <button
            type="button"
            onClick={() => void refreshAnalytics()}
            disabled={analyticsLoading}
            className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${
                analyticsLoading ? "animate-spin" : ""
              }`}
            />
            Refresh Live Metrics
          </button>
        }
      />

      {/* Section Navigation Tabs */}
      <nav
        aria-label="Admin dashboard sections"
        className="flex flex-wrap items-center gap-1.5 rounded-xl bg-white border border-[#E2E4E0] p-1.5"
      >
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveTab(tab.key)}
              aria-pressed={isActive}
              className={`px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                isActive
                  ? "bg-[#14533C] text-white"
                  : "text-[#4B524E] hover:bg-[#EFEFED] hover:text-[#111312]"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{tab.label}</span>
              {typeof tab.badge === "number" && (
                <span
                  className={`px-1.5 py-0.5 rounded-full text-[11px] font-semibold ${
                    isActive
                      ? "bg-white/20 text-white"
                      : "bg-[#FDF6EC] text-[#9A5B13]"
                  }`}
                >
                  {tab.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {activeTab === "overview" && (
        <div className="space-y-6">
          <AdminOverviewAnalytics
            analytics={analytics}
            loading={analyticsLoading}
            error={analyticsError}
            onRetry={() => void refreshAnalytics()}
          />
          <AdminFleetApprovalPanel />
        </div>
      )}

      {activeTab === "fleet" && <AdminFleetApprovalPanel />}

      {activeTab === "trips" && (
        <AdminTripManagementPanel
          onMutated={() => void refreshAnalytics()}
        />
      )}

      {activeTab === "users" && (
        <AdminUserManagementPanel
          currentAdminUserId={user?.id}
          onMutated={() => void refreshAnalytics()}
        />
      )}

      {activeTab === "oversight" && <AdminOversightPanel />}

      {activeTab === "tracking" && <AdminTrackingHealthPanel />}
    </div>
  );
}

export default function AdminAnalyticsPage() {
  return (
    <AuthGuard
      requireAdmin
      title="Admin Sign In Required"
      description="Platform analytics, fleet review, user management, and operational controls require verified Administrator authorization."
    >
      <AdminOperationsContent />
    </AuthGuard>
  );
}
