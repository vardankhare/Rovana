"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "@/services/api";
import type {
  TrackingWebSocketEvent,
  TripTrackingState,
} from "@/types";
import {
  formatBrowserGeolocationError,
  formatLocalDateTime,
  mergeWebSocketEventIntoTrackingState,
} from "@/utils/normalizedUtils";
import { useTripTrackingWebSocket } from "@/utils/useTripTrackingWebSocket";
import {
  AlertCircle,
  Compass,
  Navigation,
  Pause,
  Play,
  Radio,
  RefreshCw,
  ShieldCheck,
  Square,
  Wifi,
  WifiOff,
} from "lucide-react";

interface DriverLiveTrackingPanelProps {
  tripId: string;
  tripStatus: string;
  onTrackingStateChange?: (state: TripTrackingState | null) => void;
}

const MIN_SEND_INTERVAL_MS = 3000;

export const DriverLiveTrackingPanel: React.FC<DriverLiveTrackingPanelProps> = ({
  tripId,
  tripStatus,
  onTrackingStateChange,
}) => {
  const [tracking, setTracking] = useState<TripTrackingState | null>(null);
  const [loading, setLoading] = useState(false);
  const [busyAction, setBusyAction] = useState<"start" | "pause" | "stop" | null>(
    null
  );
  const [watchingGps, setWatchingGps] = useState(false);
  const [gpsError, setGpsError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const watchIdRef = useRef<number | null>(null);
  const lastSentMsRef = useRef<number>(0);
  const inFlightSendRef = useRef<boolean>(false);
  const mountedRef = useRef<boolean>(true);
  const optedInWatchRef = useRef<boolean>(false);

  const clearGeolocationWatch = useCallback(() => {
    if (
      watchIdRef.current !== null &&
      typeof navigator !== "undefined" &&
      navigator.geolocation
    ) {
      navigator.geolocation.clearWatch(watchIdRef.current);
    }
    watchIdRef.current = null;
    if (mountedRef.current) {
      setWatchingGps(false);
    }
  }, []);

  const syncTrackingFromServer = useCallback(async () => {
    if (!tripId) return null;
    try {
      const fresh = await api.getTripTracking(tripId);
      if (!mountedRef.current) return fresh;
      setTracking(fresh);
      setServerError(null);
      onTrackingStateChange?.(fresh);
      return fresh;
    } catch (err) {
      if (!mountedRef.current) return null;
      setServerError(
        err instanceof ApiError
          ? err.message
          : "Unable to verify live tracking status from server."
      );
      return null;
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [tripId, onTrackingStateChange]);

  useEffect(() => {
    mountedRef.current = true;
    let active = true;

    async function initialFetch() {
      await Promise.resolve();
      if (!active || !tripId) return;
      try {
        const fresh = await api.getTripTracking(tripId);
        if (!active) return;
        setTracking(fresh);
        onTrackingStateChange?.(fresh);
      } catch {
        // Non-blocking initial load; driver still sees lifecycle gate
      }
    }

    void initialFetch();

    return () => {
      active = false;
      mountedRef.current = false;
      clearGeolocationWatch();
    };
  }, [tripId, clearGeolocationWatch, onTrackingStateChange]);

  // Stop geolocation watch immediately if trip leaves in_progress and reconcile state cleanly
  useEffect(() => {
    if (tripStatus === "in_progress") return;
    optedInWatchRef.current = false;
    if (
      watchIdRef.current !== null &&
      typeof navigator !== "undefined" &&
      navigator.geolocation
    ) {
      navigator.geolocation.clearWatch(watchIdRef.current);
      watchIdRef.current = null;
    }
    let active = true;
    async function reconcileNonActiveTrip() {
      await Promise.resolve();
      if (!active || !tripId) return;
      setWatchingGps(false);
      try {
        const fresh = await api.getTripTracking(tripId);
        if (!active) return;
        setTracking(fresh);
        onTrackingStateChange?.(fresh);
      } catch {
        // Trip status guard keeps tracking UI inactive without leaking stale fix
      }
    }
    void reconcileNonActiveTrip();
    return () => {
      active = false;
    };
  }, [tripStatus, tripId, onTrackingStateChange]);

  const startDeviceGeolocationWatch = useCallback(() => {
    if (typeof navigator === "undefined" || !navigator.geolocation) {
      setGpsError(
        "This browser does not support device geolocation for live GPS tracking."
      );
      return;
    }
    if (watchIdRef.current !== null) {
      // Prevent duplicate device geolocation watchers on repeated clicks/reconnects
      navigator.geolocation.clearWatch(watchIdRef.current);
      watchIdRef.current = null;
    }
    setGpsError(null);
    optedInWatchRef.current = true;

    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        if (typeof navigator !== "undefined" && navigator.onLine === false) {
          return;
        }
        const nowMs = Date.now();
        if (
          inFlightSendRef.current ||
          nowMs - lastSentMsRef.current < MIN_SEND_INTERVAL_MS
        ) {
          return;
        }
        inFlightSendRef.current = true;
        lastSentMsRef.current = nowMs;

        const payload = {
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          recorded_at: new Date(pos.timestamp || nowMs).toISOString(),
          accuracy_m:
            typeof pos.coords.accuracy === "number" &&
            Number.isFinite(pos.coords.accuracy)
              ? Math.min(5000, Math.max(0, pos.coords.accuracy))
              : null,
          heading_deg:
            typeof pos.coords.heading === "number" &&
            Number.isFinite(pos.coords.heading) &&
            pos.coords.heading >= 0 &&
            pos.coords.heading <= 360
              ? pos.coords.heading
              : null,
          speed_mps:
            typeof pos.coords.speed === "number" &&
            Number.isFinite(pos.coords.speed) &&
            pos.coords.speed >= 0 &&
            pos.coords.speed <= 60
              ? pos.coords.speed
              : null,
        };

        void api
          .sendTripLocationUpdate(tripId, payload)
          .then((updated) => {
            if (!mountedRef.current) return;
            setTracking(updated);
            setServerError(null);
            setGpsError(null);
            onTrackingStateChange?.(updated);
          })
          .catch((err) => {
            if (!mountedRef.current) return;
            if (err instanceof ApiError && err.status === 429) {
              // Rate limit hit gracefully ignored until next window
              return;
            }
            if (
              err instanceof ApiError &&
              (err.status === 409 || err.status === 403)
            ) {
              optedInWatchRef.current = false;
              clearGeolocationWatch();
              void syncTrackingFromServer();
            }
            setServerError(
              err instanceof ApiError
                ? err.message
                : "Failed to upload live GPS coordinate."
            );
          })
          .finally(() => {
            inFlightSendRef.current = false;
          });
      },
      (geoErr) => {
        if (!mountedRef.current) return;
        if (geoErr.code === 1) {
          optedInWatchRef.current = false;
        }
        clearGeolocationWatch();
        setGpsError(
          formatBrowserGeolocationError(geoErr.code, geoErr.message)
        );
      },
      {
        enableHighAccuracy: true,
        maximumAge: 5000,
        timeout: 12000,
      }
    );

    watchIdRef.current = watchId;
    setWatchingGps(true);
  }, [tripId, clearGeolocationWatch, onTrackingStateChange, syncTrackingFromServer]);

  // Pause GPS broadcast cleanly on hidden tab/offline, then reconcile with server & resume if still active
  useEffect(() => {
    if (typeof document === "undefined" || typeof window === "undefined") return;
    const handleVisibility = () => {
      if (document.visibilityState !== "visible") {
        clearGeolocationWatch();
      } else if (tripStatus === "in_progress") {
        void syncTrackingFromServer().then((fresh) => {
          if (
            mountedRef.current &&
            fresh?.tracking_status === "active" &&
            optedInWatchRef.current
          ) {
            startDeviceGeolocationWatch();
          }
        });
      }
    };
    const handleOffline = () => {
      clearGeolocationWatch();
      setServerError("Device offline. Live GPS uploads paused until connection recovers.");
    };
    const handleOnline = () => {
      setServerError(null);
      if (tripStatus === "in_progress") {
        void syncTrackingFromServer().then((fresh) => {
          if (
            mountedRef.current &&
            fresh?.tracking_status === "active" &&
            optedInWatchRef.current &&
            document.visibilityState === "visible"
          ) {
            startDeviceGeolocationWatch();
          }
        });
      }
    };
    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("offline", handleOffline);
    window.addEventListener("online", handleOnline);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("offline", handleOffline);
      window.removeEventListener("online", handleOnline);
    };
  }, [tripStatus, clearGeolocationWatch, syncTrackingFromServer, startDeviceGeolocationWatch]);

  const handleDriverWsEvent = useCallback(
    (evt: TrackingWebSocketEvent) => {
      if (
        evt.type === "tracking.terminated" ||
        evt.tracking_status === "stopped" ||
        evt.tracking_status === "paused" ||
        evt.trip_status !== "in_progress"
      ) {
        optedInWatchRef.current = false;
        clearGeolocationWatch();
      }
      setTracking((prev) => mergeWebSocketEventIntoTrackingState(prev, evt));
    },
    [clearGeolocationWatch]
  );

  // Sync latest tracking state to parent cleanly post-render (avoids React 19 setState-in-render warnings)
  useEffect(() => {
    if (!onTrackingStateChange) return;
    onTrackingStateChange(tracking);
  }, [tracking, onTrackingStateChange]);

  const handleDriverWsRevoked = useCallback(
    (detail: string) => {
      optedInWatchRef.current = false;
      clearGeolocationWatch();
      setServerError(detail);
    },
    [clearGeolocationWatch]
  );

  const { connectionState: wsConnectionState, isOnline: wsOnline, reconnectNow: reconnectWs } =
    useTripTrackingWebSocket({
      tripId,
      tripStatus,
      trackingStatus: tracking?.tracking_status,
      enabled: tripStatus === "in_progress",
      onEvent: handleDriverWsEvent,
      onRevoked: handleDriverWsRevoked,
      onFallbackSync: (fresh) => {
        setTracking(fresh);
        onTrackingStateChange?.(fresh);
        if (fresh.tracking_status !== "active") {
          optedInWatchRef.current = false;
          clearGeolocationWatch();
        }
      },
    });

  const handleStartTracking = async () => {
    if (busyAction || tripStatus !== "in_progress") return;
    setBusyAction("start");
    setServerError(null);
    setGpsError(null);

    try {
      const started = await api.startTripTracking(tripId);
      if (!mountedRef.current) return;
      setTracking(started);
      onTrackingStateChange?.(started);
      if (started.tracking_status === "active") {
        startDeviceGeolocationWatch();
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setServerError(
        err instanceof ApiError
          ? err.message
          : "Unable to start live GPS tracking session."
      );
    } finally {
      if (mountedRef.current) setBusyAction(null);
    }
  };

  const handlePauseTracking = async () => {
    if (busyAction) return;
    optedInWatchRef.current = false;
    clearGeolocationWatch();
    setBusyAction("pause");
    setServerError(null);
    try {
      const paused = await api.pauseTripTracking(tripId);
      if (!mountedRef.current) return;
      setTracking(paused);
      onTrackingStateChange?.(paused);
    } catch (err) {
      if (!mountedRef.current) return;
      setServerError(
        err instanceof ApiError ? err.message : "Unable to pause tracking."
      );
    } finally {
      if (mountedRef.current) setBusyAction(null);
    }
  };

  const handleStopTracking = async () => {
    if (busyAction) return;
    optedInWatchRef.current = false;
    clearGeolocationWatch();
    setBusyAction("stop");
    setServerError(null);
    try {
      const stopped = await api.stopTripTracking(tripId, "Stopped by driver");
      if (!mountedRef.current) return;
      setTracking(stopped);
      onTrackingStateChange?.(stopped);
    } catch (err) {
      if (!mountedRef.current) return;
      setServerError(
        err instanceof ApiError ? err.message : "Unable to stop tracking."
      );
    } finally {
      if (mountedRef.current) setBusyAction(null);
    }
  };

  const currentStatus = tracking?.tracking_status || "not_started";
  const isTripActive = tripStatus === "in_progress";

  return (
    <section
      aria-labelledby="driver-live-tracking-title"
      className="surface-card p-5 space-y-3.5 text-[#111312]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3">
        <div className="flex items-center gap-2">
          <div className="h-8 w-8 rounded-lg bg-[#ECF3F0] text-[#14533C] flex items-center justify-center shrink-0">
            <Radio className={`h-4 w-4 ${watchingGps ? "animate-pulse" : ""}`} />
          </div>
          <div>
            <h3
              id="driver-live-tracking-title"
              className="text-sm font-semibold text-[#111312]"
            >
              Live GPS Tracking Control
            </h3>
            <p className="text-xs text-[#6E7571]">
              Server state:{" "}
              <strong className="uppercase">{currentStatus.replace("_", " ")}</strong>
              {watchingGps && currentStatus === "active"
                ? " · Broadcasting device GPS"
                : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {isTripActive && (
            <span
              className={`px-2 py-0.5 rounded-full border text-[11px] font-semibold inline-flex items-center gap-1 ${
                wsConnectionState === "connected"
                  ? "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/25"
                  : wsConnectionState === "revoked" || wsConnectionState === "error"
                  ? "bg-[#FEF3F2] text-[#B42318] border-[#B42318]/25"
                  : "bg-[#EFEFED] text-[#4B524E] border-[#C7CBC4]"
              }`}
            >
              {wsConnectionState === "connected" ? (
                <Wifi className="h-2.5 w-2.5" />
              ) : (
                <WifiOff className="h-2.5 w-2.5" />
              )}
              {!wsOnline
                ? "Offline"
                : wsConnectionState === "connected"
                ? "Connected"
                : wsConnectionState === "reconnecting"
                ? "Reconnecting..."
                : wsConnectionState === "revoked"
                ? "Access Revoked"
                : "Disconnected"}
            </span>
          )}
          <button
            type="button"
            onClick={() => {
              setLoading(true);
              void syncTrackingFromServer();
              if (wsConnectionState === "error") {
                reconnectWs();
              }
            }}
            disabled={loading}
            className="btn-secondary px-2.5 py-1.5 text-xs inline-flex items-center gap-1"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
            Sync
          </button>
        </div>
      </div>

      {/* Explicit explanation before requesting browser location */}
      <div className="surface-subtle p-3 text-xs text-[#4B524E] flex items-start gap-2">
        <ShieldCheck className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
        <span>
          Device location is only requested after you start live tracking during an{" "}
          <strong>in-progress</strong> trip, visible only to verified booked
          passengers and automatically purged on trip completion or cancellation.
        </span>
      </div>

      {gpsError && (
        <div
          role="alert"
          className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13] flex items-center justify-between gap-2"
        >
          <span className="flex items-center gap-1.5 font-medium">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {gpsError}
          </span>
          {isTripActive && currentStatus === "active" && (
            <button
              type="button"
              onClick={startDeviceGeolocationWatch}
              className="underline font-semibold shrink-0 cursor-pointer"
            >
              Retry GPS
            </button>
          )}
        </div>
      )}

      {serverError && (
        <div
          role="alert"
          className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-3 text-xs text-[#B42318] font-medium flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{serverError}</span>
        </div>
      )}

      {!isTripActive ? (
        <p className="text-xs text-[#6E7571] bg-[#F7F7F5] border border-[#E2E4E0] rounded-lg p-3">
          {tripStatus === "upcoming" || tripStatus === "scheduled"
            ? "Start the trip first to activate live GPS sharing."
            : "Live tracking is unavailable because this trip is completed or cancelled."}
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          {(currentStatus === "not_started" || currentStatus === "paused") && (
            <button
              type="button"
              onClick={() => void handleStartTracking()}
              disabled={busyAction !== null}
              className="btn-primary px-3.5 py-2 text-xs inline-flex items-center gap-1.5 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" />
              {busyAction === "start"
                ? "Activating..."
                : currentStatus === "paused"
                ? "Resume Live GPS"
                : "Start Live GPS"}
            </button>
          )}

          {currentStatus === "active" && !watchingGps && (
            <button
              type="button"
              onClick={startDeviceGeolocationWatch}
              className="btn-primary px-3.5 py-2 text-xs inline-flex items-center gap-1.5"
            >
              <Navigation className="h-3.5 w-3.5" />
              Connect Device GPS
            </button>
          )}

          {currentStatus === "active" && (
            <button
              type="button"
              onClick={() => void handlePauseTracking()}
              disabled={busyAction !== null}
              className="btn-secondary px-3.5 py-2 text-xs inline-flex items-center gap-1.5 disabled:opacity-60"
            >
              <Pause className="h-3.5 w-3.5" />
              Pause
            </button>
          )}

          {(currentStatus === "active" || currentStatus === "paused") && (
            <button
              type="button"
              onClick={() => void handleStopTracking()}
              disabled={busyAction !== null}
              className="px-3.5 py-2 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] hover:bg-[#FEE4E2] border border-[#B42318]/25 inline-flex items-center gap-1.5 disabled:opacity-60 transition-colors"
            >
              <Square className="h-3 w-3 fill-current" />
              Stop &amp; Purge
            </button>
          )}
        </div>
      )}

      {tracking?.location && (
        <div className="rounded-lg bg-[#ECF3F0] border border-[#14533C]/20 px-3 py-2 text-xs space-y-1 text-[#14533C]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <Compass className="h-3.5 w-3.5" />
              Confirmed Fix: {tracking.location.latitude.toFixed(4)},{" "}
              {tracking.location.longitude.toFixed(4)}
              {typeof tracking.location.accuracy_m === "number"
                ? ` (±${Math.round(tracking.location.accuracy_m)}m)`
                : ""}
            </span>
            <span className="font-medium">
              {tracking.updates_count} updates ·{" "}
              {formatLocalDateTime(tracking.location.recorded_at)}
            </span>
          </div>
          {tracking.route_progress && (
            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-[#14533C]/15 text-[11px]">
              <span className="font-semibold">
                Progress: {tracking.route_progress.completion_pct.toFixed(0)}% ({tracking.route_progress.remaining_distance_km.toFixed(1)} km left)
                {!tracking.is_stale &&
                tracking.tracking_status === "active" &&
                tracking.route_progress.eta_is_live &&
                typeof tracking.route_progress.eta_minutes === "number"
                  ? ` · ETA ~${tracking.route_progress.eta_minutes} min`
                  : " · ETA paused"}
              </span>
              {tracking.route_progress.is_deviated && (
                <span className="px-2 py-0.5 rounded-full bg-[#FDF6EC] text-[#9A5B13] border border-[#9A5B13]/25 font-semibold">
                  Off Route (~{Math.round(tracking.route_progress.distance_from_route_m)}m)
                </span>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
};
