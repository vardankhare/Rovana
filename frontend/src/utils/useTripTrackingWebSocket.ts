"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  getStoredAuthToken,
  getTrackingWebSocketUrl,
} from "@/services/api";
import type {
  TrackingWebSocketConnectionState,
  TrackingWebSocketErrorEvent,
  TrackingWebSocketEvent,
  TripTrackingState,
} from "@/types";
import {
  computeTrackingReconnectDelayMs,
  isTrackingWebSocketPermitted,
  shouldRetryTrackingWebSocket,
  TRACKING_WS_MAX_RECONNECT_ATTEMPTS,
} from "./normalizedUtils";

interface UseTripTrackingWebSocketOptions {
  tripId: string;
  tripStatus: string;
  trackingStatus?: string | null;
  enabled: boolean;
  onEvent: (evt: TrackingWebSocketEvent) => void;
  onRevoked?: (detail: string) => void;
  onFallbackSync?: (state: TripTrackingState) => void;
}

const HEARTBEAT_INTERVAL_MS = 25000;

function generateTabClientKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().slice(0, 16);
  }
  return `tab_${Math.random().toString(36).slice(2, 12)}`;
}

export function useTripTrackingWebSocket({
  tripId,
  tripStatus,
  trackingStatus,
  enabled,
  onEvent,
  onRevoked,
  onFallbackSync,
}: UseTripTrackingWebSocketOptions): {
  connectionState: TrackingWebSocketConnectionState;
  wsError: string | null;
  reconnectAttempts: number;
  isOnline: boolean;
  reconnectNow: () => void;
} {
  const [rawState, setRawState] =
    useState<TrackingWebSocketConnectionState>("disconnected");
  const [wsError, setWsError] = useState<string | null>(null);
  const [reconnectAttempts, setReconnectAttempts] = useState<number>(0);
  const [isTabVisible, setIsTabVisible] = useState<boolean>(() =>
    typeof document !== "undefined"
      ? document.visibilityState === "visible"
      : true
  );
  const [isOnline, setIsOnline] = useState<boolean>(() =>
    typeof navigator !== "undefined" && typeof navigator.onLine === "boolean"
      ? navigator.onLine
      : true
  );
  const [connectNonce, setConnectNonce] = useState<number>(0);

  const onEventRef = useRef(onEvent);
  const onRevokedRef = useRef(onRevoked);
  const onFallbackSyncRef = useRef(onFallbackSync);
  const tripStatusRef = useRef(tripStatus);
  const trackingStatusRef = useRef(trackingStatus);
  const isOnlineRef = useRef(isOnline);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);
  useEffect(() => {
    onRevokedRef.current = onRevoked;
  }, [onRevoked]);
  useEffect(() => {
    onFallbackSyncRef.current = onFallbackSync;
  }, [onFallbackSync]);
  useEffect(() => {
    tripStatusRef.current = tripStatus;
  }, [tripStatus]);
  useEffect(() => {
    trackingStatusRef.current = trackingStatus;
  }, [trackingStatus]);
  useEffect(() => {
    isOnlineRef.current = isOnline;
  }, [isOnline]);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const heartbeatTimerRef = useRef<number | null>(null);
  const attemptRef = useRef<number>(0);
  const lastSeqRef = useRef<number>(0);
  const terminalLockRef = useRef<boolean>(false);
  const clientKeyRef = useRef<string>(generateTabClientKey());

  useEffect(() => {
    if (typeof document === "undefined" || typeof window === "undefined") {
      return;
    }
    const handleVisibility = () => {
      setIsTabVisible(document.visibilityState === "visible");
    };
    const handleOnline = () => {
      setIsOnline(true);
      attemptRef.current = 0;
      setConnectNonce((n) => n + 1);
    };
    const handleOffline = () => {
      setIsOnline(false);
    };
    const handleAuthExpired = () => {
      terminalLockRef.current = true;
      setRawState("revoked");
      setWsError("Authentication expired. Please sign in again.");
      onRevokedRef.current?.("Authentication expired. Please sign in again.");
      setConnectNonce((n) => n + 1);
    };
    document.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    window.addEventListener("rovana:auth-expired", handleAuthExpired);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      window.removeEventListener("rovana:auth-expired", handleAuthExpired);
    };
  }, []);

  const hasToken =
    typeof window !== "undefined" ? Boolean(getStoredAuthToken()) : false;
  const wsPermitted =
    enabled &&
    isOnline &&
    isTrackingWebSocketPermitted(
      tripStatus,
      trackingStatus,
      enabled,
      isTabVisible,
      hasToken
    );

  const clearTimers = useCallback(() => {
    if (reconnectTimerRef.current !== null && typeof window !== "undefined") {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (heartbeatTimerRef.current !== null && typeof window !== "undefined") {
      window.clearInterval(heartbeatTimerRef.current);
      heartbeatTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    terminalLockRef.current = false;
    attemptRef.current = 0;
    lastSeqRef.current = 0;
  }, [tripId]);

  useEffect(() => {
    if (
      !wsPermitted ||
      terminalLockRef.current ||
      typeof window === "undefined" ||
      typeof WebSocket === "undefined"
    ) {
      return;
    }

    let disposed = false;

    const cleanupSocket = (closeReason?: string) => {
      clearTimers();
      const sock = wsRef.current;
      wsRef.current = null;
      if (sock) {
        sock.onopen = null;
        sock.onmessage = null;
        sock.onerror = null;
        sock.onclose = null;
        if (
          sock.readyState === WebSocket.OPEN ||
          sock.readyState === WebSocket.CONNECTING
        ) {
          try {
            sock.close(1000, closeReason || "Client closed tracking socket");
          } catch {
            // ignore close failures during teardown
          }
        }
      }
    };

    const openSocket = () => {
      if (disposed || terminalLockRef.current) return;
      const token = getStoredAuthToken();
      if (!token) {
        setRawState("revoked");
        setWsError("Authentication required for live tracking updates.");
        return;
      }

      cleanupSocket();
      setRawState("connecting");

      let ws: WebSocket;
      try {
        ws = new WebSocket(getTrackingWebSocketUrl(tripId));
      } catch {
        setRawState("error");
        setWsError("Unable to open WebSocket connection.");
        return;
      }
      wsRef.current = ws;

      ws.onopen = () => {
        if (disposed || wsRef.current !== ws) return;
        setRawState("authenticating");
        try {
          ws.send(
            JSON.stringify({
              type: "auth",
              token,
              client_key: clientKeyRef.current,
            })
          );
        } catch {
          cleanupSocket("Auth frame failed");
        }

        if (typeof window !== "undefined") {
          heartbeatTimerRef.current = window.setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
              try {
                ws.send(JSON.stringify({ type: "ping" }));
              } catch {
                // close handler handles retry cleanly
              }
            }
          }, HEARTBEAT_INTERVAL_MS);
        }
      };

      ws.onmessage = (messageEvent) => {
        if (disposed || wsRef.current !== ws) return;
        let parsed: TrackingWebSocketEvent | TrackingWebSocketErrorEvent;
        try {
          parsed = JSON.parse(String(messageEvent.data)) as
            | TrackingWebSocketEvent
            | TrackingWebSocketErrorEvent;
        } catch {
          return;
        }

        if (!parsed || typeof parsed !== "object") return;

        if (parsed.type === "error") {
          const detail = parsed.detail || "Live tracking connection rejected.";
          setWsError(detail);
          if (
            parsed.code === "token_expired" ||
            parsed.code === "unauthorized" ||
            parsed.code === "access_revoked" ||
            parsed.code === "forbidden"
          ) {
            terminalLockRef.current = true;
            setRawState("revoked");
            onRevokedRef.current?.(detail);
          } else if (
            parsed.code === "invalid_tracking_state" ||
            parsed.code === "tracking_stopped" ||
            parsed.code === "not_found"
          ) {
            terminalLockRef.current = true;
            setRawState("stopped");
          }
          return;
        }

        // Valid authenticated tracking event received
        attemptRef.current = 0;
        setReconnectAttempts(0);
        setWsError(null);
        setRawState(
          parsed.type === "tracking.terminated" ? "stopped" : "connected"
        );

        if (parsed.type === "tracking.snapshot") {
          lastSeqRef.current = parsed.event_seq;
        } else if (parsed.event_seq > 0 && parsed.event_seq <= lastSeqRef.current) {
          return;
        } else if (parsed.event_seq > lastSeqRef.current) {
          lastSeqRef.current = parsed.event_seq;
        }

        if (parsed.type === "tracking.terminated") {
          terminalLockRef.current = true;
        }

        onEventRef.current(parsed);
      };

      ws.onerror = () => {
        // Error details flow through close handler without redundant reconnect storms
      };

      ws.onclose = (closeEv) => {
        if (wsRef.current !== ws) return;
        clearTimers();
        wsRef.current = null;
        if (disposed) return;

        if (
          closeEv.code === 4401 ||
          closeEv.code === 4403
        ) {
          terminalLockRef.current = true;
          setRawState("revoked");
          const detail =
            closeEv.reason || "Your live tracking authorization expired or was revoked.";
          setWsError(detail);
          onRevokedRef.current?.(detail);
          return;
        }

        if (
          closeEv.code === 1000 ||
          closeEv.code === 4404 ||
          closeEv.code === 4409 ||
          terminalLockRef.current
        ) {
          terminalLockRef.current = true;
          setRawState("stopped");
          return;
        }

        const nextAttempt = attemptRef.current;
        if (
          shouldRetryTrackingWebSocket(
            closeEv.code,
            nextAttempt,
            TRACKING_WS_MAX_RECONNECT_ATTEMPTS,
            tripStatusRef.current,
            trackingStatusRef.current,
            isOnlineRef.current
          )
        ) {
          attemptRef.current = nextAttempt + 1;
          setReconnectAttempts(nextAttempt + 1);
          setRawState("reconnecting");
          const delayMs = computeTrackingReconnectDelayMs(
            nextAttempt,
            Math.random() * 600
          );

          // Opportunistic authoritative state resync during drop
          void api
            .getTripTracking(tripId)
            .then((fresh) => {
              if (!disposed) {
                onFallbackSyncRef.current?.(fresh);
                if (
                  fresh.trip_status !== "in_progress" ||
                  fresh.tracking_status === "stopped"
                ) {
                  terminalLockRef.current = true;
                  setRawState("stopped");
                }
              }
            })
            .catch((err) => {
              if (!disposed && err instanceof ApiError && (err.status === 401 || err.status === 403)) {
                terminalLockRef.current = true;
                setRawState("revoked");
                setWsError(err.message);
                onRevokedRef.current?.(err.message);
              }
            });

          reconnectTimerRef.current = window.setTimeout(() => {
            if (!disposed && !terminalLockRef.current) {
              openSocket();
            }
          }, delayMs);
        } else {
          setRawState("error");
          setWsError(
            closeEv.code === 4429
              ? closeEv.reason || "Live tracking connection limit reached."
              : "Real-time connection lost. Click Retry to reconnect."
          );
        }
      };
    };

    const startTimer = window.setTimeout(() => {
      if (!disposed) {
        openSocket();
      }
    }, 0);

    return () => {
      disposed = true;
      window.clearTimeout(startTimer);
      cleanupSocket("Tracking subscription paused or unmounted");
    };
  }, [wsPermitted, tripId, connectNonce, clearTimers]);

  const reconnectNow = useCallback(() => {
    terminalLockRef.current = false;
    attemptRef.current = 0;
    setReconnectAttempts(0);
    setWsError(null);
    setConnectNonce((n) => n + 1);
  }, []);

  const derivedState: TrackingWebSocketConnectionState =
    rawState === "revoked"
      ? "revoked"
      : tripStatus !== "in_progress" || trackingStatus === "stopped"
      ? "stopped"
      : !wsPermitted
      ? "disconnected"
      : rawState;

  return {
    connectionState: derivedState,
    wsError,
    reconnectAttempts,
    isOnline,
    reconnectNow,
  };
}
