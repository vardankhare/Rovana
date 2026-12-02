"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ApiError, api } from "@/services/api";
import type { AdminTrackingHealth } from "@/types";
import {
  formatLocalDateTime,
  getTrackingHealthBadgeConfig,
} from "@/utils/normalizedUtils";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Radio,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Wifi,
} from "lucide-react";

interface AdminTrackingHealthPanelProps {
  initialHealth?: AdminTrackingHealth | null;
  initialError?: string | null;
  initialLoading?: boolean;
}

const SNAPSHOT_STALE_SECONDS = 60;

export const AdminTrackingHealthPanel: React.FC<
  AdminTrackingHealthPanelProps
> = ({ initialHealth = null, initialError = null, initialLoading }) => {
  const [health, setHealth] = useState<AdminTrackingHealth | null>(
    initialHealth
  );
  const [loading, setLoading] = useState<boolean>(
    initialLoading ?? (!initialHealth && !initialError)
  );
  const [error, setError] = useState<string | null>(initialError);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const fetchHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.adminGetTrackingHealth();
      setHealth(data);
      setNowMs(Date.now());
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to retrieve tracking operational health."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialHealth !== null || initialError !== null) return;
    let active = true;
    async function load() {
      await Promise.resolve();
      if (!active) return;
      try {
        const data = await api.adminGetTrackingHealth();
        if (!active) return;
        setHealth(data);
        setError(null);
        setNowMs(Date.now());
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Unable to retrieve tracking operational health."
        );
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [initialHealth, initialError]);

  const badge = getTrackingHealthBadgeConfig(
    health?.overall_status,
    Boolean(error)
  );

  const generatedMs = health?.generated_at ? Date.parse(health.generated_at) : NaN;
  const snapshotAgeSec = Number.isFinite(generatedMs)
    ? Math.max(0, Math.floor((nowMs - generatedMs) / 1000))
    : null;
  const isSnapshotStale =
    snapshotAgeSec !== null && snapshotAgeSec > SNAPSHOT_STALE_SECONDS;

  if (loading && !health) {
    return (
      <section
        aria-label="Tracking Health Loading"
        className="space-y-4 surface-card p-6"
      >
        <div className="h-6 w-56 rounded-lg bg-[#EFEFED] animate-pulse" />
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <div
              key={i}
              className="h-24 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] animate-pulse"
            />
          ))}
        </div>
      </section>
    );
  }

  if (error && !health) {
    return (
      <section
        role="alert"
        className="surface-card bg-[#FEF3F2] border-[#B42318]/25 p-6 text-xs text-[#B42318] flex flex-col sm:flex-row sm:items-center justify-between gap-4"
      >
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <span
              className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${badge.classes}`}
            >
              {badge.label}
            </span>
            <h3 className="text-sm font-semibold text-[#111312]">
              Tracking Health Unavailable
            </h3>
          </div>
          <p>{error}</p>
        </div>
        <button
          type="button"
          onClick={() => void fetchHealth()}
          className="btn-secondary border-[#B42318]/30 text-[#B42318] px-4 py-2 text-xs self-start sm:self-auto"
        >
          Retry Health Check
        </button>
      </section>
    );
  }

  if (!health) {
    return null;
  }

  return (
    <div className="space-y-6 text-[#111312]">
      {/* Header & Overall Health Summary */}
      <section className="surface-card p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E2E4E0] pb-3.5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <Radio className="h-4 w-4 text-[#14533C]" />
              <h2 className="text-base font-semibold text-[#111312]">
                Live GPS &amp; WebSocket Operational Health
              </h2>
              <span
                className={`px-2.5 py-0.5 rounded-full border text-[11px] font-semibold uppercase ${badge.classes}`}
              >
                {badge.label}
              </span>
              {isSnapshotStale && (
                <span className="px-2 py-0.5 rounded-full border bg-[#FDF6EC] border-[#9A5B13]/25 text-[#9A5B13] text-[11px] font-semibold">
                  Snapshot Stale ({snapshotAgeSec}s ago)
                </span>
              )}
            </div>
            <p className="text-xs text-[#6E7571]">
              Aggregated, privacy-safe diagnostics (zero GPS coordinates,
              tokens, emails, or user PII). Generated{" "}
              {formatLocalDateTime(health.generated_at)}.
            </p>
          </div>

          <button
            type="button"
            onClick={() => void fetchHealth()}
            disabled={loading}
            className="btn-secondary px-3.5 py-2 text-xs inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
            Refresh Health
          </button>
        </div>

        <div className="rounded-lg bg-[#ECF3F0] border border-[#14533C]/20 p-3 text-xs text-[#14533C] flex items-start gap-2">
          <ShieldCheck className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
          <span>{health.single_process_note}</span>
        </div>

        {/* Core Operational Metric Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="surface-subtle p-3.5">
            <span className="text-xs font-medium text-[#6E7571] flex items-center justify-between">
              Active Sessions <Activity className="h-3.5 w-3.5 text-[#14533C]" />
            </span>
            <p className="text-2xl font-semibold text-[#111312] mt-1">
              {health.active_sessions_count}
            </p>
            <p className="text-xs text-[#6E7571] mt-0.5">
              {health.live_sessions_count} live · {health.paused_sessions_count}{" "}
              paused · {health.not_started_sessions_count} not started
            </p>
          </div>

          <div className="surface-subtle p-3.5">
            <span className="text-xs font-medium text-[#6E7571] flex items-center justify-between">
              Stale / Awaiting <Clock className="h-3.5 w-3.5 text-[#9A5B13]" />
            </span>
            <p className="text-2xl font-semibold text-[#111312] mt-1">
              {health.stale_sessions_count}
            </p>
            <p className="text-xs text-[#6E7571] mt-0.5">
              {health.awaiting_gps_sessions_count} awaiting GPS ·{" "}
              {health.stopped_sessions_total} stopped total
            </p>
          </div>

          <div className="surface-subtle p-3.5">
            <span className="text-xs font-medium text-[#6E7571] flex items-center justify-between">
              WS Connections <Wifi className="h-3.5 w-3.5 text-[#14533C]" />
            </span>
            <p className="text-2xl font-semibold text-[#111312] mt-1">
              {health.total_active_ws_connections}
            </p>
            <p className="text-xs text-[#6E7571] mt-0.5">
              {health.active_ws_trip_channels} active channels ·{" "}
              {health.sessions_with_subscribers_count} subscribed
            </p>
          </div>

          <div className="surface-subtle p-3.5">
            <span className="text-xs font-medium text-[#6E7571] flex items-center justify-between">
              Failures &amp; Rejections{" "}
              <ShieldAlert className="h-3.5 w-3.5 text-[#B42318]" />
            </span>
            <p className="text-2xl font-semibold text-[#111312] mt-1">
              {health.recent_gps_rejections_count +
                health.recent_ws_rejections_count}
            </p>
            <p className="text-xs text-[#6E7571] mt-0.5">
              {health.recent_gps_rejections_count} GPS ·{" "}
              {health.recent_ws_rejections_count} WS ·{" "}
              {health.recent_cleanup_failures_count} cleanup
            </p>
          </div>
        </div>
      </section>

      {/* Rejection & Failure Classifications */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="surface-card p-5 space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-[#111312] border-b border-[#E2E4E0] pb-2">
            GPS Rejection Classifications ({health.recent_gps_rejections_count})
          </h3>
          {health.gps_rejection_reasons.length === 0 ? (
            <p className="text-[#6E7571] flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#14533C]" />
              No recent GPS ingestion rejections recorded.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {health.gps_rejection_reasons.map((item) => (
                <li
                  key={item.reason_code}
                  className="flex items-center justify-between surface-subtle px-3 py-2"
                >
                  <span className="font-mono font-semibold text-[#111312]">
                    {item.reason_code}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-[#FDF6EC] text-[#9A5B13] font-semibold">
                    {item.count}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="surface-card p-5 space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-[#111312] border-b border-[#E2E4E0] pb-2">
            WebSocket &amp; Cleanup Failures ({health.recent_ws_rejections_count + health.recent_cleanup_failures_count + health.recent_ws_broadcast_failures_count})
          </h3>
          {health.recent_cleanup_failures_count > 0 && (
            <div
              role="alert"
              className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-2.5 text-[#B42318] font-medium flex items-center gap-2"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>
                Cleanup warnings detected: {health.recent_cleanup_failures_count}{" "}
                failure(s) recorded.
              </span>
            </div>
          )}
          {health.ws_rejection_reasons.length === 0 &&
          health.recent_ws_broadcast_failures_count === 0 &&
          health.recent_cleanup_failures_count === 0 ? (
            <p className="text-[#6E7571] flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#14533C]" />
              No WebSocket rejection, delivery, or cleanup warnings recorded.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {health.ws_rejection_reasons.map((item) => (
                <li
                  key={item.reason_code}
                  className="flex items-center justify-between surface-subtle px-3 py-2"
                >
                  <span className="font-mono font-semibold text-[#111312]">
                    {item.reason_code}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-[#FEF3F2] text-[#B42318] font-semibold">
                    {item.count}
                  </span>
                </li>
              ))}
              {health.recent_ws_broadcast_failures_count > 0 && (
                <li className="flex items-center justify-between rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 px-3 py-2">
                  <span className="font-mono font-semibold text-[#B42318]">
                    ws_broadcast_failure
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-[#FEE4E2] text-[#B42318] font-semibold">
                    {health.recent_ws_broadcast_failures_count}
                  </span>
                </li>
              )}
            </ul>
          )}
        </section>
      </div>

      {/* Active Session Channels & Bounded Diagnostic Events */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="surface-card p-5 space-y-3 text-xs">
          <h3 className="text-sm font-semibold text-[#111312] border-b border-[#E2E4E0] pb-2">
            Active In-Progress Trip Channels ({health.in_progress_trips_count})
          </h3>
          {health.active_session_channels.length === 0 ? (
            <p className="text-[#6E7571]">
              No trips are currently in progress with live tracking sessions.
            </p>
          ) : (
            <ul className="space-y-2">
              {health.active_session_channels.map((ch) => (
                <li
                  key={ch.trip_id}
                  className="surface-subtle p-3 flex flex-wrap items-center justify-between gap-2"
                >
                  <div>
                    <p className="font-mono font-semibold text-[#111312]">
                      {ch.trip_id}
                    </p>
                    <p className="text-xs text-[#6E7571]">
                      Session: {ch.tracking_status} · Freshness:{" "}
                      {ch.freshness_status}
                      {typeof ch.age_seconds === "number"
                        ? ` (${ch.age_seconds}s ago)`
                        : ""}
                    </p>
                  </div>
                  <div className="text-right text-xs font-semibold text-[#14533C]">
                    <div>{ch.subscriber_count} WS sub(s)</div>
                    <div className="text-[#6E7571] font-normal">
                      {ch.updates_count} updates
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="surface-card p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between border-b border-[#E2E4E0] pb-2">
            <h3 className="text-sm font-semibold text-[#111312]">
              Recent Sanitized Diagnostic Events
            </h3>
            <span className="text-xs font-mono text-[#6E7571]">
              Buffer {health.event_buffer_size}/{health.event_buffer_capacity}
            </span>
          </div>
          {health.recent_events.length === 0 ? (
            <p className="text-[#6E7571]">
              No recent tracking diagnostic events recorded in this process.
            </p>
          ) : (
            <ul className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {health.recent_events.map((ev, idx) => (
                <li
                  key={`${ev.event_name}-${ev.occurred_at}-${idx}`}
                  className="surface-subtle p-2.5 space-y-0.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-mono font-semibold text-[#111312]">
                      {ev.event_name}
                    </span>
                    <span className="text-[11px] text-[#6E7571]">
                      {formatLocalDateTime(ev.occurred_at)}
                    </span>
                  </div>
                  <p className="text-xs text-[#4B524E]">
                    {ev.detail_summary}
                  </p>
                  <p className="text-[11px] font-mono text-[#6E7571]">
                    {ev.category} · {ev.severity}
                    {ev.reason_code ? ` · ${ev.reason_code}` : ""}
                    {ev.trip_ref ? ` · ${ev.trip_ref}` : ""}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
};
