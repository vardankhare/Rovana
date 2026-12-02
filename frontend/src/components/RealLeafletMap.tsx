"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type LeafletNamespace from "leaflet";
import type {
  LatLngExpression,
  Layer as LeafletLayer,
  Map as LeafletMap,
  Marker as LeafletMarker,
  TileLayer as LeafletTileLayer,
} from "leaflet";
import { LiveLocationPoint, RouteProgressSnapshot, StopPoint } from "@/types";
import {
  buildDirectCorridorPath,
  buildOsrmRouteCacheKey,
  isValidCoordinate,
  sanitizeRouteStops,
} from "@/utils/normalizedUtils";
import {
  AlertTriangle,
  Compass,
  Maximize2,
  MapPin,
  Navigation,
  Pause,
  Play,
  RefreshCw,
  ShieldCheck,
  Tag,
} from "lucide-react";

interface RealLeafletMapProps {
  stops: StopPoint[];
  distanceKm?: number;
  durationMin?: number;
  compact?: boolean;
  interactive?: boolean;
  liveLocation?: LiveLocationPoint | null;
  routeProgress?: RouteProgressSnapshot | null;
}

type MapLayerType = "streets" | "detailed" | "satellite";

const LAYER_CONFIGS: Record<
  MapLayerType,
  { name: string; url: string; subdomains?: string; maxZoom: number; attribution: string }
> = {
  streets: {
    name: "Mumbai Roads",
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
    maxZoom: 18,
    attribution: "Esri, DeLorme, NAVTEQ",
  },
  detailed: {
    name: "Urban Transit",
    url: "https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
    subdomains: "abc",
    maxZoom: 19,
    attribution: "OpenStreetMap contributors, HOT",
  },
  satellite: {
    name: "Satellite",
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    maxZoom: 18,
    attribution: "Esri, Maxar, Earthstar Geographics",
  },
};

// Bounded client-side OSRM route cache to avoid duplicate calls on modal reopen/layer toggles
const MAX_OSRM_CACHE_ENTRIES = 50;
const OSRM_ROUTE_CACHE = new Map<string, [number, number][]>();

function getCachedOsrmRoute(cacheKey: string): [number, number][] | null {
  return OSRM_ROUTE_CACHE.get(cacheKey) ?? null;
}

function setCachedOsrmRoute(cacheKey: string, coords: [number, number][]): void {
  if (!cacheKey || coords.length < 2) return;
  if (OSRM_ROUTE_CACHE.has(cacheKey)) {
    OSRM_ROUTE_CACHE.delete(cacheKey);
  } else if (OSRM_ROUTE_CACHE.size >= MAX_OSRM_CACHE_ENTRIES) {
    const oldestKey = OSRM_ROUTE_CACHE.keys().next().value;
    if (oldestKey) OSRM_ROUTE_CACHE.delete(oldestKey);
  }
  OSRM_ROUTE_CACHE.set(cacheKey, coords);
}

function escapeMapHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function resolveStopStyle(
  stop: StopPoint,
  index: number,
  total: number
): {
  bgColor: string;
  textColor: string;
  roleLabel: string;
  legendCategory: "user" | "waypoint" | "copassenger" | "destination";
} {
  const role = stop.stop_role;
  const isWaypoint =
    role === "waypoint" || stop.passenger_name === "Driver Route Hub";
  const isUser = Boolean(stop.is_user);
  const isOrigin = role === "origin" || (!isWaypoint && index === 0);
  const isDestination =
    role === "destination" || (!isWaypoint && index === total - 1 && total > 1);

  if (isWaypoint) {
    return {
      bgColor: "#4B524E",
      textColor: "#FFFFFF",
      roleLabel: "Route Hub",
      legendCategory: "waypoint",
    };
  }
  if (isUser) {
    return {
      bgColor: "#14533C",
      textColor: "#FFFFFF",
      roleLabel:
        role === "origin"
          ? "Origin (You)"
          : role === "destination"
          ? "Destination (You)"
          : stop.type === "pickup"
          ? "You (Pickup)"
          : "You (Drop)",
      legendCategory: "user",
    };
  }
  if (isDestination) {
    return {
      bgColor: "#2E7D4E",
      textColor: "#FFFFFF",
      roleLabel: `${stop.passenger_name.split(" ")[0] || "Stop"} (End)`,
      legendCategory: "destination",
    };
  }
  if (isOrigin) {
    return {
      bgColor: "#2E7D4E",
      textColor: "#FFFFFF",
      roleLabel: `${stop.passenger_name.split(" ")[0] || "Stop"} (Start)`,
      legendCategory: "copassenger",
    };
  }
  const firstWord = stop.passenger_name.split(" ")[0] || "Rider";
  return {
    bgColor: "#5F7D67",
    textColor: "#FFFFFF",
    roleLabel: stop.type === "pickup" ? `${firstWord} (Pickup)` : `${firstWord} (Drop)`,
    legendCategory: "copassenger",
  };
}

export default function RealLeafletMap({
  stops,
  distanceKm,
  durationMin,
  compact = false,
  interactive = true,
  liveLocation = null,
  routeProgress = null,
}: RealLeafletMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const leafletRef = useRef<typeof LeafletNamespace | null>(null);
  const mapInstanceRef = useRef<LeafletMap | null>(null);
  const tileLayerRef = useRef<LeafletTileLayer | null>(null);
  const polylineLayersRef = useRef<LeafletLayer[]>([]);
  const markersRef = useRef<LeafletMarker[]>([]);
  const carMarkerRef = useRef<LeafletMarker | null>(null);
  const liveGpsMarkerRef = useRef<LeafletMarker | null>(null);
  const animFrameRef = useRef<number | null>(null);
  const resizeObserverRef = useRef<ResizeObserver | null>(null);

  const [activeLayer, setActiveLayer] = useState<MapLayerType>("streets");
  const [activeStopIndex, setActiveStopIndex] = useState<number | null>(null);
  const [showPermanentLabels, setShowPermanentLabels] = useState<boolean>(!compact);
  const [isSimulating, setIsSimulating] = useState<boolean>(false);
  const [simProgress, setSimProgress] = useState<number>(0);
  const simProgressRef = useRef<number>(0);

  const [routeState, setRouteState] = useState<{
    key: string;
    coordinates: [number, number][];
    source: "osrm" | "fallback" | "single" | "none";
    loading: boolean;
  }>({
    key: "",
    coordinates: [],
    source: "none",
    loading: false,
  });
  const [retryNonce, setRetryNonce] = useState(0);
  const [mapReady, setMapReady] = useState<boolean>(false);
  const [mapInitFailed, setMapInitFailed] = useState<boolean>(false);

  const validStops = useMemo(() => sanitizeRouteStops(stops || []), [stops]);
  const routeCacheKey = useMemo(
    () => buildOsrmRouteCacheKey(validStops),
    [validStops]
  );

  // Stop any running animation cleanly whenever corridor changes
  const prevCacheKeyRef = useRef(routeCacheKey);
  useEffect(() => {
    if (prevCacheKeyRef.current !== routeCacheKey) {
      prevCacheKeyRef.current = routeCacheKey;
      if (carMarkerRef.current && mapInstanceRef.current) {
        mapInstanceRef.current.removeLayer(carMarkerRef.current);
        carMarkerRef.current = null;
      }
      if (liveGpsMarkerRef.current && mapInstanceRef.current) {
        mapInstanceRef.current.removeLayer(liveGpsMarkerRef.current);
        liveGpsMarkerRef.current = null;
      }
    }
  }, [routeCacheKey]);

  // Fetch road route from OSRM with bounded LRU cache, AbortController cleanup & honest fallback
  useEffect(() => {
    let isCancelled = false;
    const controller = new AbortController();
    let timeoutId: ReturnType<typeof setTimeout> | null = null;

    async function resolveCorridorGeometry() {
      await Promise.resolve();
      if (validStops.length === 0) {
        if (!isCancelled) {
          setRouteState({
            key: "",
            coordinates: [],
            source: "none",
            loading: false,
          });
        }
        return;
      }

      if (validStops.length === 1) {
        if (!isCancelled) {
          setRouteState({
            key: "single",
            coordinates: [[validStops[0].lat, validStops[0].lng]],
            source: "single",
            loading: false,
          });
        }
        return;
      }

      const cached = retryNonce === 0 ? getCachedOsrmRoute(routeCacheKey) : null;
      if (cached && cached.length >= 2) {
        if (!isCancelled) {
          setRouteState({
            key: routeCacheKey,
            coordinates: cached,
            source: "osrm",
            loading: false,
          });
        }
        return;
      }

      if (!isCancelled) {
        setRouteState((prev) => ({
          key: routeCacheKey,
          coordinates:
            prev.key === routeCacheKey && prev.coordinates.length >= 2
              ? prev.coordinates
              : buildDirectCorridorPath(validStops),
          source: "fallback",
          loading: true,
        }));
      }

      const url = `https://router.project-osrm.org/route/v1/driving/${routeCacheKey}?overview=full&geometries=geojson`;

      try {
        timeoutId = setTimeout(() => controller.abort(), 2800);
        const res = await fetch(url, { signal: controller.signal });
        if (timeoutId) clearTimeout(timeoutId);

        if (!res.ok) {
          throw new Error(`OSRM status ${res.status}`);
        }
        const data = (await res.json()) as {
          code?: string;
          routes?: Array<{ geometry?: { coordinates?: [number, number][] } }>;
        };
        const rawCoords = data?.routes?.[0]?.geometry?.coordinates;
        if (data?.code === "Ok" && Array.isArray(rawCoords) && rawCoords.length >= 2) {
          const latLngs: [number, number][] = rawCoords.map(
            (c) => [c[1], c[0]] as [number, number]
          );
          setCachedOsrmRoute(routeCacheKey, latLngs);
          if (!isCancelled) {
            setRouteState({
              key: routeCacheKey,
              coordinates: latLngs,
              source: "osrm",
              loading: false,
            });
          }
          return;
        }
      } catch {
        // Controlled fallback below without crashing UI
      } finally {
        if (timeoutId) clearTimeout(timeoutId);
      }

      if (!isCancelled) {
        setRouteState({
          key: routeCacheKey,
          coordinates: buildDirectCorridorPath(validStops),
          source: "fallback",
          loading: false,
        });
      }
    }

    void resolveCorridorGeometry();

    return () => {
      isCancelled = true;
      if (timeoutId) clearTimeout(timeoutId);
      controller.abort();
    };
  }, [routeCacheKey, validStops, retryNonce]);

  // Initialize Leaflet Map cleanly once when valid stops exist
  const hasValidStops = validStops.length > 0;
  useEffect(() => {
    if (!hasValidStops || typeof window === "undefined" || !containerRef.current) {
      return;
    }

    let isMounted = true;
    const containerEl = containerRef.current;
    const timers: ReturnType<typeof setTimeout>[] = [];

    async function initMap() {
      try {
        const LModule = await import("leaflet");
        const L = LModule.default;
        if (!isMounted || !containerEl) return;

        leafletRef.current = L;

        if (mapInstanceRef.current) {
          mapInstanceRef.current.remove();
          mapInstanceRef.current = null;
        }

        const initialCenter: LatLngExpression =
          validStops[0] ? [validStops[0].lat, validStops[0].lng] : [19.03, 72.85];

        const map = L.map(containerEl, {
          center: initialCenter,
          zoom: 12,
          zoomControl: false,
          attributionControl: false,
          zoomAnimation: false,
          fadeAnimation: false,
          markerZoomAnimation: false,
          dragging: interactive,
          scrollWheelZoom: interactive,
          doubleClickZoom: interactive,
          boxZoom: interactive,
          touchZoom: interactive,
        });

        mapInstanceRef.current = map;

        const cfg = LAYER_CONFIGS.streets;
        const tileLayer = L.tileLayer(cfg.url, {
          subdomains: cfg.subdomains || "",
          maxZoom: cfg.maxZoom,
        }).addTo(map);
        tileLayerRef.current = tileLayer;

        L.control.zoom({ position: "bottomright" }).addTo(map);

        if (typeof ResizeObserver !== "undefined") {
          const ro = new ResizeObserver(() => {
            if (mapInstanceRef.current) {
              mapInstanceRef.current.invalidateSize({ pan: false });
            }
          });
          ro.observe(containerEl);
          resizeObserverRef.current = ro;
        }

        timers.push(
          setTimeout(() => {
            if (isMounted && mapInstanceRef.current) {
              mapInstanceRef.current.invalidateSize({ pan: false });
            }
          }, 120)
        );

        if (isMounted) {
          setMapInitFailed(false);
          setMapReady(true);
        }
      } catch {
        if (isMounted) {
          setMapInitFailed(true);
          setMapReady(false);
        }
      }
    }

    void initMap();

    return () => {
      isMounted = false;
      setMapReady(false);
      timers.forEach((t) => clearTimeout(t));
      if (animFrameRef.current) {
        cancelAnimationFrame(animFrameRef.current);
        animFrameRef.current = null;
      }
      if (resizeObserverRef.current) {
        resizeObserverRef.current.disconnect();
        resizeObserverRef.current = null;
      }
      if (carMarkerRef.current && mapInstanceRef.current) {
        mapInstanceRef.current.removeLayer(carMarkerRef.current);
        carMarkerRef.current = null;
      }
      if (liveGpsMarkerRef.current && mapInstanceRef.current) {
        mapInstanceRef.current.removeLayer(liveGpsMarkerRef.current);
        liveGpsMarkerRef.current = null;
      }
      if (mapInstanceRef.current) {
        mapInstanceRef.current.remove();
        mapInstanceRef.current = null;
      }
      tileLayerRef.current = null;
      polylineLayersRef.current = [];
      markersRef.current = [];
    };
    // Intentionally initialize once per valid-stops mount lifecycle; layer/stops updates are handled separately
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hasValidStops, interactive]);

  // Switch tile layer cleanly using cached Leaflet module
  useEffect(() => {
    const map = mapInstanceRef.current;
    const L = leafletRef.current;
    if (!mapReady || !map || !L) return;

    if (tileLayerRef.current) {
      map.removeLayer(tileLayerRef.current);
    }
    const cfg = LAYER_CONFIGS[activeLayer];
    const newLayer = L.tileLayer(cfg.url, {
      subdomains: cfg.subdomains || "",
      maxZoom: cfg.maxZoom,
    }).addTo(map);
    tileLayerRef.current = newLayer;
  }, [mapReady, activeLayer]);

  // Render route polyline & fit bounds to full route + stop markers
  useEffect(() => {
    const map = mapInstanceRef.current;
    const L = leafletRef.current;
    if (!mapReady || !map || !L) return;

    polylineLayersRef.current.forEach((layer) => map.removeLayer(layer));
    polylineLayersRef.current = [];

    if (routeState.coordinates.length >= 2) {
      const isFallback = routeState.source === "fallback";
      const glowPolyline = L.polyline(routeState.coordinates, {
        color: isFallback ? "#C7CBC4" : "#8FA99E",
        weight: isFallback ? 8 : 11,
        opacity: isFallback ? 0.25 : 0.35,
        lineCap: "round",
        lineJoin: "round",
      }).addTo(map);

      const roadPolyline = L.polyline(routeState.coordinates, {
        color: "#14533C",
        weight: isFallback ? 4 : 5.5,
        opacity: isFallback ? 0.85 : 0.96,
        dashArray: isFallback ? "6, 8" : undefined,
        lineCap: "round",
        lineJoin: "round",
      }).addTo(map);

      const layers: LeafletLayer[] = [glowPolyline, roadPolyline];
      if (!isFallback) {
        const dashPolyline = L.polyline(routeState.coordinates, {
          color: "#E2D4C6",
          weight: 2.5,
          opacity: 0.95,
          dashArray: "8, 14",
          lineCap: "round",
        }).addTo(map);
        layers.push(dashPolyline);
      }
      polylineLayersRef.current = layers;
    }

    map.invalidateSize({ pan: false });
    const boundPoints: [number, number][] = [
      ...routeState.coordinates,
      ...validStops.map((s) => [s.lat, s.lng] as [number, number]),
    ];

    if (boundPoints.length >= 2) {
      const bounds = L.latLngBounds(boundPoints);
      if (bounds.isValid()) {
        map.fitBounds(bounds, {
          paddingTopLeft: compact ? [32, 76] : [48, 92],
          paddingBottomRight: compact ? [32, 48] : [48, 64],
          maxZoom: 14,
        });
      }
    } else if (boundPoints.length === 1) {
      map.setView(boundPoints[0], 14);
    }
  }, [mapReady, routeState.coordinates, routeState.source, validStops, compact]);

  // Render deduplicated visual markers with escaped HTML & role distinction
  useEffect(() => {
    const map = mapInstanceRef.current;
    const L = leafletRef.current;
    if (!mapReady || !map || !L) return;

    markersRef.current.forEach((m) => map.removeLayer(m));
    markersRef.current = [];

    validStops.forEach((stop, idx) => {
      const style = resolveStopStyle(stop, idx, validStops.length);
      const rawName = stop.location_name || "Transit Hub";
      const cleanLocName = rawName.split("(")[0].trim() || rawName;
      const shortName =
        cleanLocName.length > 20 ? `${cleanLocName.slice(0, 18)}…` : cleanLocName;

      const safeOrder = escapeMapHtml(String(stop.sequence_order));
      const safeRoleText = escapeMapHtml(style.roleLabel);
      const safeShortName = escapeMapHtml(shortName);
      const safeFullName = escapeMapHtml(rawName);
      const safeEta = escapeMapHtml(stop.estimated_time || "Scheduled");
      const safeRider = escapeMapHtml(
        stop.is_user
          ? "You (Verified)"
          : stop.passenger_name || "Corridor Participant"
      );
      const arrow = style.legendCategory === "waypoint"
        ? "◆"
        : stop.type === "pickup"
        ? "↑"
        : "↓";

      const pinHtml = `
        <div style="position: relative; width: 32px; height: 38px; display: flex; flex-direction: column; align-items: center; cursor: pointer;">
          <div style="position: relative; width: 32px; height: 32px; border-radius: ${
            style.legendCategory === "waypoint" ? "10px" : "50%"
          }; background: ${style.bgColor}; color: ${
        style.textColor
      }; border: 3px solid #FFFFFF; box-shadow: 0 6px 16px rgba(0,0,0,0.3); display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 900; z-index: 2;">
            ${safeOrder}
          </div>
          <div style="width: 8px; height: 8px; background: ${
            style.bgColor
          }; border-right: 2px solid #FFFFFF; border-bottom: 2px solid #FFFFFF; transform: rotate(45deg); margin-top: -5px; z-index: 1;"></div>
        </div>
      `;

      const customIcon = L.divIcon({
        html: pinHtml,
        className: "custom-map-pin",
        iconSize: [32, 38],
        iconAnchor: [16, 38],
        popupAnchor: [0, -38],
        tooltipAnchor: [0, -38],
      });

      const marker = L.marker([stop.lat, stop.lng], {
        icon: customIcon,
        zIndexOffset: stop.is_user ? 300 : idx * 10,
      }).addTo(map);

      if (showPermanentLabels) {
        const tooltipHtml = `
          <div style="display: flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 700; font-family: inherit; color: #111312; white-space: nowrap;">
            <span style="color: ${
              stop.is_user ? "#14533C" : "#4B524E"
            }; font-weight: 700;">${arrow} ${safeRoleText}</span>
            <span style="opacity: 0.35;">·</span>
            <span>${safeShortName}</span>
          </div>
        `;
        marker.bindTooltip(tooltipHtml, {
          permanent: true,
          direction: "top",
          className: "custom-leaflet-tooltip",
          offset: [0, -4],
        });
      }

      const popupContent = `
        <div style="font-family: inherit; padding: 6px 8px; min-width: 210px; color: #111312;">
          <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 6px; padding-bottom: 4px; border-bottom: 1px solid #E2E4E0;">
            <span style="font-size: 11px; font-weight: 700; text-transform: uppercase; color: ${
              stop.is_user ? "#14533C" : "#4B524E"
            };">
              Stop #${safeOrder} · ${safeRoleText}
            </span>
            <span style="font-size: 11px; font-weight: 600; background: #ECF3F0; color: #14533C; padding: 2px 7px; border-radius: 6px;">
              ${safeEta}
            </span>
          </div>
          <div style="font-size: 13px; font-weight: 700; line-height: 1.35; margin-bottom: 6px;">
            ${safeFullName}
          </div>
          <div style="font-size: 11px; color: #6E7571; display: flex; align-items: center; justify-content: space-between; gap: 6px;">
            <span>Participant:</span>
            <strong style="color: #111312;">${safeRider}</strong>
          </div>
        </div>
      `;

      marker.bindPopup(popupContent, {
        className: "custom-leaflet-popup",
        closeButton: false,
        offset: [0, -36],
      });

      marker.on("click", () => {
        setActiveStopIndex(idx);
      });

      markersRef.current.push(marker);
    });

    return () => {
      if (mapInstanceRef.current) {
        markersRef.current.forEach((m) => mapInstanceRef.current?.removeLayer(m));
      }
      markersRef.current = [];
    };
  }, [mapReady, validStops, showPermanentLabels]);

  // Live Driver GPS Vehicle Marker (strictly distinct from static route pins; null removes marker cleanly)
  const liveLat = liveLocation?.latitude ?? null;
  const liveLng = liveLocation?.longitude ?? null;
  const liveSpeedMps = liveLocation?.speed_mps ?? null;

  useEffect(() => {
    const map = mapInstanceRef.current;
    const L = leafletRef.current;
    if (!mapReady || !map || !L) return;

    if (
      liveLat === null ||
      liveLng === null ||
      !isValidCoordinate(liveLat, liveLng)
    ) {
      if (liveGpsMarkerRef.current) {
        map.removeLayer(liveGpsMarkerRef.current);
        liveGpsMarkerRef.current = null;
      }
      return;
    }

    const latLng: [number, number] = [liveLat, liveLng];
    const safeSpeed =
      typeof liveSpeedMps === "number"
        ? `~${Math.round(liveSpeedMps * 3.6)} km/h`
        : "Active";

    if (liveGpsMarkerRef.current) {
      liveGpsMarkerRef.current.setLatLng(latLng);
      liveGpsMarkerRef.current.setPopupContent(
        `<div style="font-family: inherit; padding: 6px 8px; font-size: 11px; color: #111312;">
          <strong style="color: #14533C;">LIVE DRIVER POSITION</strong><br/>
          Speed: ${escapeMapHtml(safeSpeed)}
        </div>`
      );
    } else {
      const livePinHtml = `
        <div style="position: relative; width: 38px; height: 38px; display: flex; align-items: center; justify-content: center;">
          <div style="position: absolute; inset: 0; border-radius: 50%; background: rgba(20, 83, 60, 0.22);"></div>
          <div style="position: relative; width: 28px; height: 28px; border-radius: 50%; background: #111312; color: #FFFFFF; border: 3px solid #14533C; box-shadow: 0 4px 12px rgba(17,19,18,0.28); display: flex; align-items: center; justify-content: center; font-size: 10px; font-weight: 700;">
            GPS
          </div>
        </div>
      `;
      const icon = L.divIcon({
        html: livePinHtml,
        className: "custom-live-gps-pin",
        iconSize: [38, 38],
        iconAnchor: [19, 19],
        popupAnchor: [0, -18],
      });
      const marker = L.marker(latLng, {
        icon,
        zIndexOffset: 1200,
      }).addTo(map);
      marker.bindPopup(
        `<div style="font-family: inherit; padding: 6px 8px; font-size: 11px; color: #111312;">
          <strong style="color: #14533C;">LIVE DRIVER POSITION</strong><br/>
          Speed: ${escapeMapHtml(safeSpeed)}
        </div>`,
        { className: "custom-leaflet-popup", closeButton: false }
      );
      liveGpsMarkerRef.current = marker;
    }
  }, [mapReady, liveLat, liveLng, liveSpeedMps]);

  // Corridor preview drive simulation (client playback over resolved route path)
  useEffect(() => {
    const map = mapInstanceRef.current;
    const L = leafletRef.current;
    if (!isSimulating || !mapReady || !map || !L || routeState.coordinates.length < 2) {
      return;
    }

    const coords = routeState.coordinates;
    const totalPoints = coords.length;
    let currentIndex = Math.floor((simProgressRef.current / 100) * (totalPoints - 1));
    let cancelled = false;

    if (!carMarkerRef.current) {
      const carIconHtml = `
        <div style="position: relative; width: 32px; height: 32px; border-radius: 50%; background: #14533C; border: 2.5px solid #FFFFFF; display: flex; align-items: center; justify-content: center; box-shadow: 0 4px 12px rgba(17,19,18,0.28);">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.5 2.8C2.1 11.1 2 11.5 2 12v4c0 .6.4 1 1 1h2"/>
            <circle cx="7" cy="17" r="2"/>
            <path d="M9 17h6"/>
            <circle cx="17" cy="17" r="2"/>
          </svg>
        </div>
      `;
      const carIcon = L.divIcon({
        html: carIconHtml,
        className: "custom-sim-car",
        iconSize: [32, 32],
        iconAnchor: [16, 16],
      });
      carMarkerRef.current = L.marker(coords[currentIndex], {
        icon: carIcon,
        zIndexOffset: 1000,
      }).addTo(map);
    }

    let lastTime = performance.now();
    const speedMs = 11000;

    const animateStep = (time: number) => {
      if (cancelled) return;
      const delta = time - lastTime;
      lastTime = time;
      currentIndex += (delta / speedMs) * totalPoints;

      if (currentIndex >= totalPoints - 1) {
        if (carMarkerRef.current) {
          carMarkerRef.current.setLatLng(coords[totalPoints - 1]);
        }
        simProgressRef.current = 100;
        setIsSimulating(false);
        setSimProgress(100);
        return;
      }

      const pointIndex = Math.min(Math.floor(currentIndex), totalPoints - 1);
      if (carMarkerRef.current && coords[pointIndex]) {
        carMarkerRef.current.setLatLng(coords[pointIndex]);
      }
      simProgressRef.current = (pointIndex / (totalPoints - 1)) * 100;
      animFrameRef.current = requestAnimationFrame(animateStep);
    };

    animFrameRef.current = requestAnimationFrame(animateStep);

    return () => {
      cancelled = true;
      if (animFrameRef.current) {
        cancelAnimationFrame(animFrameRef.current);
        animFrameRef.current = null;
      }
    };
  }, [isSimulating, mapReady, routeState.coordinates]);

  const handleRecenter = () => {
    const map = mapInstanceRef.current;
    const L = leafletRef.current;
    if (!map || !L) return;

    const pts: [number, number][] = [
      ...routeState.coordinates,
      ...validStops.map((s) => [s.lat, s.lng] as [number, number]),
    ];
    if (pts.length >= 2) {
      const bounds = L.latLngBounds(pts);
      if (bounds.isValid()) {
        map.fitBounds(bounds, {
          paddingTopLeft: compact ? [32, 76] : [48, 92],
          paddingBottomRight: compact ? [32, 48] : [48, 64],
          maxZoom: 14,
        });
      }
    } else if (pts.length === 1) {
      map.setView(pts[0], 14);
    }
  };

  const handleSelectStop = (idx: number) => {
    setActiveStopIndex(idx);
    const stop = validStops[idx];
    const map = mapInstanceRef.current;
    if (map && stop) {
      map.flyTo([stop.lat, stop.lng], 14, { duration: 0.7 });
      if (markersRef.current[idx]) {
        markersRef.current[idx].openPopup();
      }
    }
  };

  // Honest Empty State when zero valid coordinates exist (never invent fake stops)
  if (validStops.length === 0) {
    return (
      <div className="surface-card p-8 text-center text-xs text-[#4B524E] space-y-2">
        <MapPin className="h-7 w-7 text-[#6E7571] mx-auto" />
        <p className="font-bold text-[#111312]">
          Route Map Coordinates Unavailable
        </p>
        <p className="max-w-md mx-auto">
          Valid latitude and longitude coordinates are not available for this
          route yet. Stop timeline details remain visible in the trip card.
        </p>
      </div>
    );
  }

  const metricsLabel =
    typeof distanceKm === "number" &&
    Number.isFinite(distanceKm) &&
    typeof durationMin === "number" &&
    Number.isFinite(durationMin)
      ? `${distanceKm.toFixed(1)} km · ${Math.round(durationMin)} min`
      : typeof distanceKm === "number" && Number.isFinite(distanceKm)
      ? `${distanceKm.toFixed(1)} km`
      : "Corridor Route";

  return (
    <div
      className={`relative overflow-hidden rounded-xl border border-[#E2E4E0] bg-white text-[#111312] flex flex-col ${
        compact ? "h-[380px] sm:h-[420px]" : "h-[430px] sm:h-[510px]"
      }`}
    >
      {/* Top Toolbar (clean border bar outside map clutter) */}
      <div className="relative z-10 border-b border-[#E2E4E0] bg-white px-3 py-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold max-w-full">
          <span className="flex h-2 w-2 rounded-full bg-[#14533C] shrink-0" />
          <span className="text-[#111312] font-bold truncate">{metricsLabel}</span>
          <span className="text-[11px] font-semibold text-[#14533C] bg-[#ECF3F0] px-2 py-0.5 rounded-md shrink-0">
            {validStops.length} Stop{validStops.length === 1 ? "" : "s"}
          </span>
          {routeProgress && liveLocation && (
            <span
              className={`text-[11px] font-semibold px-2 py-0.5 rounded-md border shrink-0 ${
                routeProgress.is_deviated
                  ? "bg-[#FDF6EC] text-[#9A5B13] border-[#F0D6B3]"
                  : "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]"
              }`}
            >
              {Math.round(routeProgress.completion_pct)}%
              {routeProgress.eta_is_live && typeof routeProgress.eta_minutes === "number"
                ? ` · ~${routeProgress.eta_minutes} min ETA`
                : ""}
              {routeProgress.is_deviated ? " · Off Route" : ""}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1 rounded-lg bg-[#F7F7F5] p-0.5 border border-[#E2E4E0]">
          {(["streets", "detailed", "satellite"] as MapLayerType[]).map((layerKey) => (
            <button
              key={layerKey}
              type="button"
              onClick={() => setActiveLayer(layerKey)}
              className={`px-2 sm:px-2.5 py-1 rounded-md text-[11px] font-semibold transition-colors cursor-pointer ${
                activeLayer === layerKey
                  ? "bg-[#14533C] text-white"
                  : "text-[#4B524E] hover:text-[#111312]"
              }`}
            >
              {LAYER_CONFIGS[layerKey].name}
            </button>
          ))}

          <button
            type="button"
            onClick={() => setShowPermanentLabels((prev) => !prev)}
            title={showPermanentLabels ? "Hide Pin Labels" : "Show Pin Labels"}
            aria-label={showPermanentLabels ? "Hide Pin Labels" : "Show Pin Labels"}
            aria-pressed={showPermanentLabels}
            className={`p-1.5 rounded-md transition-colors cursor-pointer ${
              showPermanentLabels
                ? "bg-[#ECF3F0] text-[#14533C]"
                : "text-[#4B524E] hover:text-[#111312]"
            }`}
          >
            <Tag className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={handleRecenter}
            title="Recenter Route"
            aria-label="Recenter Route"
            className="p-1.5 rounded-md text-[#4B524E] hover:text-[#111312] transition-colors cursor-pointer"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Fallback Banner when OSRM is unavailable */}
      {!routeState.loading && routeState.source === "fallback" && validStops.length >= 2 && (
        <div
          role="status"
          className="absolute bottom-28 sm:bottom-24 left-3 z-[450] flex items-center gap-2 rounded-md bg-[#FDF6EC] border border-[#F0D6B3] px-3 py-1 text-[11px] font-semibold text-[#9A5B13]"
        >
          <AlertTriangle className="h-3 w-3 shrink-0" />
          <span>Direct corridor preview (road API offline)</span>
          <button
            type="button"
            onClick={() => setRetryNonce((n) => n + 1)}
            className="inline-flex items-center gap-1 underline font-bold cursor-pointer"
          >
            <RefreshCw className="h-2.5 w-2.5" />
            Retry
          </button>
        </div>
      )}

      {/* Map Canvas Container */}
      <div ref={containerRef} className="relative w-full flex-1 z-0 min-h-[220px]" />

      {/* Leaflet Initialization Error Overlay */}
      {mapInitFailed && (
        <div
          role="alert"
          className="absolute inset-0 z-[450] flex flex-col items-center justify-center bg-white p-6 text-center text-xs space-y-2"
        >
          <AlertTriangle className="h-6 w-6 text-[#9A5B13]" />
          <p className="font-bold text-[#111312]">Interactive map canvas failed to initialize</p>
          <p className="text-[#4B524E]">Use the stop sequence controls below to review route stops.</p>
        </div>
      )}

      {/* OSRM Route Loading Indicator */}
      {routeState.loading && (
        <div className="absolute inset-0 z-[400] flex items-center justify-center bg-white/75 pointer-events-none">
          <div className="flex items-center gap-2 rounded-lg bg-white px-4 py-2 border border-[#E2E4E0] shadow-xs text-xs font-semibold text-[#111312]">
            <Compass className="h-4 w-4 animate-spin text-[#14533C]" />
            Loading road corridor...
          </div>
        </div>
      )}

      {/* Bottom Interactive Itinerary & Legend Strip */}
      <div className="relative z-10 border-t border-[#E2E4E0] bg-[#F7F7F5] p-2.5 sm:px-4 space-y-2">
        <div className="flex items-center justify-between gap-2 overflow-x-auto pb-0.5 scrollbar-none">
          <div className="flex items-center gap-1.5 flex-nowrap min-w-max text-xs">
            <span className="text-xs font-semibold text-[#4B524E] mr-1 flex items-center gap-1">
              <Navigation className="h-3 w-3 text-[#14533C]" />
              Stops:
            </span>
            {validStops.map((s, idx) => {
              const isSelected = activeStopIndex === idx;
              const style = resolveStopStyle(s, idx, validStops.length);
              return (
                <button
                  key={`${s.sequence_order}-${s.location_id}-${idx}`}
                  type="button"
                  onClick={() => handleSelectStop(idx)}
                  className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-semibold border transition-colors cursor-pointer ${
                    isSelected
                      ? "bg-[#14533C] text-white border-[#14533C]"
                      : s.is_user
                      ? "bg-[#ECF3F0] border-[#B7D2C6] text-[#14533C]"
                      : "bg-white border-[#E2E4E0] text-[#4B524E] hover:text-[#111312]"
                  }`}
                >
                  <span
                    className={`flex h-4 w-4 items-center justify-center text-[10px] font-bold ${
                      style.legendCategory === "waypoint" ? "rounded-xs" : "rounded-full"
                    } ${
                      isSelected
                        ? "bg-white text-[#14533C]"
                        : "bg-[#14533C] text-white"
                    }`}
                  >
                    {s.sequence_order}
                  </span>
                  <span>{(s.location_name || "Hub").split("(")[0].trim()}</span>
                  <span className="opacity-70 text-[10px]">({s.estimated_time})</span>
                </button>
              );
            })}
          </div>

          {routeState.coordinates.length >= 2 && (
            <div className="flex items-center gap-1 flex-shrink-0">
              <button
                type="button"
                onClick={() => {
                  if (simProgressRef.current >= 100) {
                    simProgressRef.current = 0;
                    setSimProgress(0);
                  }
                  setIsSimulating((prev) => !prev);
                }}
                className="btn-secondary px-3 py-1 text-[11px]"
              >
                {isSimulating ? (
                  <>
                    <Pause className="h-3 w-3" />
                    <span>Pause Preview</span>
                  </>
                ) : (
                  <>
                    <Play className="h-3 w-3 fill-current" />
                    <span>{simProgress >= 100 ? "Replay Route" : "Preview Drive"}</span>
                  </>
                )}
              </button>
            </div>
          )}
        </div>

        {/* Categorical Legend & Tile/OSRM Attribution */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#4B524E] pt-1 border-t border-[#E2E4E0]">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="flex items-center gap-1 font-medium">
              <span className="h-2 w-2 rounded-full bg-[#14533C]" />
              Your Stops
            </span>
            <span className="flex items-center gap-1 font-medium">
              <span className="h-2 w-2 rounded-xs bg-[#4B524E]" />
              Driver Hub
            </span>
            <span className="flex items-center gap-1 font-medium">
              <span className="h-2 w-2 rounded-full bg-[#6E7571]" />
              Co-Rider Stop
            </span>
            {liveLocation &&
              isValidCoordinate(liveLocation.latitude, liveLocation.longitude) && (
                <span className="flex items-center gap-1 font-semibold text-[#14533C]">
                  <span className="h-2.5 w-2.5 rounded-full bg-[#111312] border-2 border-[#14533C]" />
                  Live GPS
                </span>
              )}
          </div>

          <div className="flex items-center gap-1 text-[11px] text-[#6E7571]">
            <ShieldCheck className="h-3 w-3 text-[#14533C] shrink-0" />
            <span>
              {LAYER_CONFIGS[activeLayer].attribution}
              {routeState.source === "osrm" ? " · OSRM Routing" : ""}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
