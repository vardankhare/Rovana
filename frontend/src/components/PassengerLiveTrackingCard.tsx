"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "@/services/api";
import type {
  LiveLocationPoint,
  RouteProgressSnapshot,
  TrackingWebSocketConnectionState,
  TrackingWebSocketEvent,
  TripTrackingState,
} from "@/types";
import {
  computeEffectiveTrackingFreshness,
  deriveEffectiveRouteProgressDisplay,
  formatLocalDateTime,
  mergeWebSocketEventIntoTrackingState,
  sanitizeLiveLocationForMap,
} from "@/utils/normalizedUtils";
import { useTripTrackingWebSocket } from "@/utils/useTripTrackingWebSocket";
import {
  AlertCircle,
  AlertTriangle,
  Clock,
  Navigation,
  Radio,
  RefreshCw,
  Route,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";

interface PassengerLiveTrackingCardProps {
  tripId: string;
  tripStatus: string;
  canViewLiveTracking: boolean;
  initialTracking?: TripTrackingState | null;
  onLiveLocationChange?: (location: LiveLocationPoint | null) => void;
  onRouteProgressChange?: (progress: RouteProgressSnapshot | null) => void;
}

const FRESHNESS_TICK_MS = 5000;

function getFreshnessBadge(
  freshness: string,
  tripStatus: string,
  trackingStatus?: string
): {
  label: string;
  classes: string;
} {
  if (tripStatus === "completed" || tripStatus === "cancelled") {
    return {
      label: "Trip Ended",
      classes: "bg-slate-100 text-slate-600 border-slate-200",
    };
  }
  if (trackingStatus === "stopped") {
    return {
      label: "Tracking Stopped",
      classes: "bg-slate-100 text-slate-700 border-slate-300",
    };
  }
  switch (freshness) {
    case "live":
      return {
        label: "Live Signal",
        classes: "bg-emerald-100 text-emerald-800 border-emerald-300",
      };
    case "stale":
      return {
        label: "Stale Signal",
        classes: "bg-amber-100 text-amber-800 border-amber-300",
      };
    case "awaiting_signal":
      return {
        label: "Awaiting GPS",
        classes: "bg-sky-100 text-sky-800 border-sky-300",
      };
    case "paused":
      return {
        label: "Paused",
        classes: "bg-slate-100 text-slate-700 border-slate-300",
      };
    default:
      return {
        label: "Awaiting GPS",
        classes: "bg-slate-100 text-slate-600 border-slate-200",
      };
  }
}

function getConnectionBadge(
  state: TrackingWebSocketConnectionState,
  isOnline: boolean,
  tripStatus: string,
  trackingStatus?: string
): {
  label: string;
  classes: string;
} {
  if (tripStatus === "completed" || tripStatus === "cancelled") {
    return {
      label: "Trip Ended",
      classes: "bg-slate-100 text-slate-600 border-slate-200",
    };
  }
  if (trackingStatus === "stopped") {
    return {
      label: "Tracking Stopped",
      classes: "bg-slate-100 text-slate-600 border-slate-200",
    };
  }
  if (!isOnline) {
    return {
      label: "Disconnected (Offline)",
      classes: "bg-amber-50 text-amber-800 border-amber-200",
    };
  }
  switch (state) {
    case "connected":
      return {
        label: "Connected",
        classes: "bg-emerald-50 text-emerald-700 border-emerald-200",
      };
    case "connecting":
    case "authenticating":
      return {
        label: "Connecting...",
        classes: "bg-sky-50 text-sky-700 border-sky-200",
      };
    case "reconnecting":
      return {
        label: "Reconnecting...",
        classes: "bg-amber-50 text-amber-800 border-amber-200",
      };
    case "revoked":
      return {
        label: "Access Revoked",
        classes: "bg-red-50 text-red-700 border-red-200",
      };
    case "stopped":
      return {
        label: "Tracking Stopped",
        classes: "bg-slate-100 text-slate-600 border-slate-200",
      };
    case "error":
      return {
        label: "Disconnected",
        classes: "bg-red-50 text-red-700 border-red-200",
      };
    default:
      return {
        label: "Disconnected",
        classes: "bg-slate-50 text-slate-600 border-slate-200",
      };
  }
}

export const PassengerLiveTrackingCard: React.FC<
  PassengerLiveTrackingCardProps
> = ({
  tripId,
  tripStatus,
  canViewLiveTracking,
  initialTracking = null,
  onLiveLocationChange,
  onRouteProgressChange,
}) => {
  const [tracking, setTracking] = useState<TripTrackingState | null>(
    initialTracking
  );
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [clockMs, setClockMs] = useState<number>(() => Date.now());

  const lastEmittedLocSigRef = useRef<string>("null");
  const lastEmittedProgressSigRef = useRef<string>("null");
  const emitLiveLocationIfChanged = useCallback(
    (nextLoc: LiveLocationPoint | null) => {
      const nextSig = nextLoc
        ? `${nextLoc.latitude.toFixed(6)},${nextLoc.longitude.toFixed(6)},${nextLoc.recorded_at}`
        : "null";
      if (lastEmittedLocSigRef.current !== nextSig) {
        lastEmittedLocSigRef.current = nextSig;
        onLiveLocationChange?.(nextLoc);
      }
    },
    [onLiveLocationChange]
  );

  const handleWsEvent = useCallback(
    (evt: TrackingWebSocketEvent) => {
      setTracking((prev) => mergeWebSocketEventIntoTrackingState(prev, evt));
      setErrorMsg(null);
      setClockMs(Date.now());
    },
    []
  );

  const handleWsRevoked = useCallback(
    (detail: string) => {
      setErrorMsg(detail);
    },
    []
  );

  const handleFallbackSync = useCallback(
    (fresh: TripTrackingState) => {
      setTracking(fresh);
      setClockMs(Date.now());
    },
    []
  );

  const { connectionState, wsError, isOnline, reconnectNow } = useTripTrackingWebSocket({
    tripId,
    tripStatus,
    trackingStatus: tracking?.tracking_status,
    enabled: canViewLiveTracking && tripStatus === "in_progress",
    onEvent: handleWsEvent,
    onRevoked: handleWsRevoked,
    onFallbackSync: handleFallbackSync,
  });

  const fetchTracking = useCallback(async () => {
    if (!tripId || !canViewLiveTracking || tripStatus !== "in_progress") return;
    try {
      const fresh = await api.getTripTracking(tripId);
      setTracking(fresh);
      setErrorMsg(null);
      setClockMs(Date.now());
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Could not retrieve live vehicle location."
      );
    } finally {
      setRefreshing(false);
    }
  }, [tripId, canViewLiveTracking, tripStatus]);

  // Lightweight local freshness ticker so quiet GPS streams age into "Stale Signal" (>45s)
  const shouldTickFreshness =
    canViewLiveTracking &&
    tripStatus === "in_progress" &&
    tracking?.tracking_status === "active" &&
    Boolean(tracking?.location?.recorded_at);

  useEffect(() => {
    if (!shouldTickFreshness || typeof window === "undefined") {
      return;
    }
    const timer = window.setInterval(() => {
      setClockMs(Date.now());
    }, FRESHNESS_TICK_MS);
    return () => window.clearInterval(timer);
  }, [shouldTickFreshness]);

  const effectiveFreshness = computeEffectiveTrackingFreshness(tracking, clockMs);
  const routeDisplay = deriveEffectiveRouteProgressDisplay(
    tracking,
    effectiveFreshness
  );
  const liveLoc = sanitizeLiveLocationForMap(tracking);

  const displayError =
    errorMsg ||
    (!isOnline
      ? "Device offline. Waiting for network connection to restore live tracking."
      : connectionState === "error" || connectionState === "revoked"
      ? wsError
      : null);

  // Sync parent map marker + HUD routeProgress strictly after render & in lockstep with stale aging
  useEffect(() => {
    if (!canViewLiveTracking || tripStatus !== "in_progress" || displayError) {
      emitLiveLocationIfChanged(null);
    } else {
      emitLiveLocationIfChanged(liveLoc);
    }
  }, [canViewLiveTracking, tripStatus, displayError, liveLoc, emitLiveLocationIfChanged]);

  useEffect(() => {
    if (!onRouteProgressChange) return;
    if (
      !tracking ||
      !canViewLiveTracking ||
      tripStatus !== "in_progress" ||
      tracking.tracking_status === "stopped" ||
      !tracking.route_progress
    ) {
      if (lastEmittedProgressSigRef.current !== "null") {
        lastEmittedProgressSigRef.current = "null";
        onRouteProgressChange(null);
      }
      return;
    }

    const baseRp = tracking.route_progress;
    const isStaleNow =
      effectiveFreshness.is_stale || tracking.tracking_status === "paused";
    const syncedRp: RouteProgressSnapshot = isStaleNow
      ? {
          ...baseRp,
          eta_is_live: false,
          eta_minutes: null,
          estimated_arrival_at: null,
          eta_source: "stale_suppressed",
          next_stop_eta_minutes: null,
        }
      : baseRp;
    const sig = `${syncedRp.completion_pct}:${syncedRp.eta_minutes ?? "none"}:${syncedRp.deviation_status}:${syncedRp.eta_is_live}`;
    if (lastEmittedProgressSigRef.current !== sig) {
      lastEmittedProgressSigRef.current = sig;
      onRouteProgressChange(syncedRp);
    }
  }, [
    tracking,
    canViewLiveTracking,
    tripStatus,
    effectiveFreshness.is_stale,
    onRouteProgressChange,
  ]);
  const badge = getFreshnessBadge(
    effectiveFreshness.freshness_status,
    tripStatus,
    tracking?.tracking_status
  );
  const connBadge = getConnectionBadge(
    connectionState,
    isOnline,
    tripStatus,
    tracking?.tracking_status
  );

  return (
    <section
      aria-labelledby="passenger-live-tracking-heading"
      className="surface-card p-4 sm:p-5 space-y-3 text-[#111312]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-2.5">
        <div className="flex items-center gap-2">
          <Radio className="h-4 w-4 text-[#14533C] shrink-0" />
          <div>
            <h3
              id="passenger-live-tracking-heading"
              className="text-xs sm:text-sm font-bold text-[#111312]"
            >
              Live Vehicle Location
            </h3>
            <p className="text-[11px] text-[#4B524E]">
              Shown separately from static route stops while trip is active.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {canViewLiveTracking && tripStatus === "in_progress" && (
            <span
              className={`px-2 py-0.5 rounded-md border text-[11px] font-semibold inline-flex items-center gap-1 ${connBadge.classes}`}
            >
              {connectionState === "connected" ? (
                <Wifi className="h-2.5 w-2.5" />
              ) : (
                <WifiOff className="h-2.5 w-2.5" />
              )}
              {connBadge.label}
            </span>
          )}
          <span
            className={`px-2.5 py-0.5 rounded-md border text-[11px] font-semibold ${badge.classes}`}
          >
            {badge.label}
          </span>
          {canViewLiveTracking && tripStatus === "in_progress" && (
            <button
              type="button"
              onClick={() => {
                setRefreshing(true);
                void fetchTracking();
                if (connectionState === "error") {
                  reconnectNow();
                }
              }}
              disabled={refreshing}
              className="btn-secondary px-2.5 py-1 text-[11px]"
            >
              <RefreshCw
                className={`h-3 w-3 ${refreshing ? "animate-spin" : ""}`}
              />
              {connectionState === "error" ? "Reconnect" : "Refresh"}
            </button>
          )}
        </div>
      </div>

      {!canViewLiveTracking ? (
        <p className="text-xs text-[#5B6F62]">
          Live vehicle tracking is restricted to active confirmed/boarded
          bookings on an in-progress trip.
        </p>
      ) : tripStatus !== "in_progress" ? (
        <p className="text-xs text-[#5B6F62]">
          {tripStatus === "upcoming" || tripStatus === "scheduled"
            ? "Live GPS tracking will become available once your driver starts the trip."
            : "This trip has ended. Historical live GPS coordinates have been cleared."}
        </p>
      ) : displayError ? (
        <div
          role="alert"
          className="rounded-xl bg-red-50 border border-red-200 p-2.5 text-xs text-red-700 flex items-center justify-between gap-2"
        >
          <span className="flex items-center gap-1.5 font-semibold">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {displayError}
          </span>
          {connectionState !== "revoked" && (
            <button
              type="button"
              onClick={() => {
                setRefreshing(true);
                void fetchTracking();
                reconnectNow();
              }}
              className="underline font-bold shrink-0 cursor-pointer"
            >
              Retry
            </button>
          )}
        </div>
      ) : liveLoc ? (
        <div className="space-y-2.5">
          {routeDisplay && (
            <div className="rounded-lg bg-white border border-[#E2E4E0] p-3 text-xs space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Route className="h-3.5 w-3.5 text-[#14533C] shrink-0" />
                  <span className="font-semibold text-[#111312]">
                    Route Progress: {routeDisplay.completionPct.toFixed(0)}%
                  </span>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold ${
                    routeDisplay.deviationTone === "red"
                      ? "bg-[#FEF3F2] text-[#B42318] border-[#B42318]/25"
                      : routeDisplay.deviationTone === "amber"
                      ? "bg-[#FDF6EC] text-[#9A5B13] border-[#9A5B13]/25"
                      : routeDisplay.deviationTone === "sky"
                      ? "bg-[#EFEFED] text-[#4B524E] border-[#C7CBC4]"
                      : "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/25"
                  }`}
                >
                  {routeDisplay.deviationLabel}
                </span>
              </div>

              <div
                role="progressbar"
                aria-label="Route completion percentage"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(routeDisplay.completionPct)}
                className="h-2 w-full overflow-hidden rounded-full bg-[#EFEFED]"
              >
                <div
                  className={`h-full rounded-full transition-all duration-300 ${
                    routeDisplay.isDeviated ? "bg-[#9A5B13]" : "bg-[#14533C]"
                  }`}
                  style={{ width: `${Math.min(100, Math.max(2, routeDisplay.completionPct))}%` }}
                />
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                <div className="surface-subtle px-2.5 py-2">
                  <span className="text-[#6E7571] block text-[11px]">Live ETA</span>
                  <span
                    className={`font-semibold ${
                      routeDisplay.showLiveEta ? "text-[#14533C]" : "text-[#9A5B13]"
                    }`}
                  >
                    {routeDisplay.etaLabel}
                  </span>
                  {routeDisplay.arrivalTimeLabel && (
                    <span className="block text-[11px] text-[#6E7571]">
                      Est. {routeDisplay.arrivalTimeLabel}
                    </span>
                  )}
                </div>

                <div className="surface-subtle px-2.5 py-2">
                  <span className="text-[#6E7571] block text-[11px]">Remaining</span>
                  <span className="font-semibold text-[#111312]">
                    {routeDisplay.remainingDistanceKm.toFixed(1)} km left
                  </span>
                  <span className="block text-[11px] text-[#6E7571]">
                    {routeDisplay.distanceTravelledKm.toFixed(1)} / {routeDisplay.totalDistanceKm.toFixed(1)} km
                  </span>
                </div>

                {routeDisplay.nextStopName && (
                  <div className="col-span-2 sm:col-span-1 surface-subtle px-2.5 py-2">
                    <span className="text-[#6E7571] block text-[11px]">Next Stop</span>
                    <span className="font-semibold text-[#111312] truncate block">
                      {routeDisplay.nextStopName}
                    </span>
                    <span className="block text-[11px] text-[#6E7571]">
                      {typeof routeDisplay.nextStopDistanceKm === "number"
                        ? `${routeDisplay.nextStopDistanceKm.toFixed(1)} km`
                        : "Ahead"}
                      {routeDisplay.nextStopEtaLabel ? ` · ${routeDisplay.nextStopEtaLabel}` : ""}
                    </span>
                  </div>
                )}
              </div>

              {routeDisplay.isDeviated && (
                <div
                  role="status"
                  className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 px-2.5 py-1.5 text-xs text-[#9A5B13] flex items-center gap-1.5 font-medium"
                >
                  <AlertTriangle className="h-3.5 w-3.5 text-[#9A5B13] shrink-0" />
                  <span>
                    Vehicle is temporarily ~{Math.round(routeDisplay.distanceFromRouteM)}m off the planned corridor. ETA reflects off-route adjustment.
                  </span>
                </div>
              )}
            </div>
          )}

          <div className="surface-subtle p-3 text-xs space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-semibold text-[#111312]">
                <Navigation className="h-3.5 w-3.5 text-[#14533C]" />
                Current Position: {liveLoc.latitude.toFixed(4)},{" "}
                {liveLoc.longitude.toFixed(4)}
                {typeof liveLoc.accuracy_m === "number"
                  ? ` (±${Math.round(liveLoc.accuracy_m)}m)`
                  : ""}
              </span>
              {typeof liveLoc.speed_mps === "number" && (
                <span className="text-xs font-medium text-[#4B524E]">
                  ~{Math.round(liveLoc.speed_mps * 3.6)} km/h
                </span>
              )}
            </div>
            <p className="text-xs text-[#6E7571] flex items-center gap-1.5">
              <Clock className="h-3 w-3 text-[#6E7571]" />
              Last GPS fix: {formatLocalDateTime(liveLoc.recorded_at)}
              {typeof effectiveFreshness.age_seconds === "number"
                ? ` (${effectiveFreshness.age_seconds}s ago)`
                : ""}
            </p>
          </div>
        </div>
      ) : (
        <div className="surface-subtle p-3 text-xs text-[#6E7571] flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-[#14533C] shrink-0" />
          <span>
            {tracking?.message ||
              "Waiting for the assigned driver to broadcast a live GPS fix."}
          </span>
        </div>
      )}
    </section>
  );
};
