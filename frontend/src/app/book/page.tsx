"use client";

import React, { useState, useEffect, useCallback, useMemo, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Header } from "@/components/Header";
import { SchematicRouteMap } from "@/components/SchematicRouteMap";
import { AuthGuard } from "@/components/AuthGuard";
import { CopyButton } from "@/components/CopyButton";
import { api, ApiError } from "@/services/api";
import {
  Location,
  NormalizedLuggageTier,
  NormalizedRideRequest,
  StopPoint,
} from "@/types";
import {
  LUGGAGE_TIER_OPTIONS,
  estimateCorridorPreview,
  formatLocalDateTime,
  getDefaultDepartureDateAndTime,
  isRequestEligibleForMatching,
  validateRideRequestForm,
} from "@/utils/normalizedUtils";
import {
  MapPin,
  Navigation,
  Clock,
  Calendar,
  Users,
  Briefcase,
  Accessibility,
  ArrowRight,
  ArrowLeftRight,
  Sliders,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  Eye,
  X,
  Info,
  Sparkles,
} from "lucide-react";

const STATUS_BADGE_STYLES: Record<string, string> = {
  active: "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/25",
  matched: "bg-[#EFEFED] text-[#111312] border-[#C7CBC4]",
  cancelled: "bg-[#FEF3F2] text-[#B42318] border-[#B42318]/25",
  expired: "bg-[#FDF6EC] text-[#9A5B13] border-[#9A5B13]/25",
};

function getStatusBadgeClass(status: string): string {
  return (
    STATUS_BADGE_STYLES[status] ||
    "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0]"
  );
}

function BookRideContent() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const defaultDateTime = useMemo(() => getDefaultDepartureDateAndTime(), []);

  // Locations & request form state (initialized lazily from optional URL params)
  const [locations, setLocations] = useState<Location[]>([]);
  const [locationsLoading, setLocationsLoading] = useState(true);
  const [pickupLocationId, setPickupLocationId] = useState(
    () => searchParams.get("pickup") || "csmt"
  );
  const [dropLocationId, setDropLocationId] = useState(
    () => searchParams.get("dropoff") || "bkc"
  );
  const [departureDate, setDepartureDate] = useState(defaultDateTime.date);
  const [departureTime, setDepartureTime] = useState(() => {
    const paramTime = searchParams.get("time");
    return paramTime && /^\d{2}:\d{2}$/.test(paramTime)
      ? paramTime
      : defaultDateTime.time;
  });
  const [timeWindowMins, setTimeWindowMins] = useState(20);
  const [seatCount, setSeatCount] = useState(() => {
    const parsed = Number(searchParams.get("passengers"));
    return Number.isInteger(parsed) && parsed >= 1 && parsed <= 6 ? parsed : 1;
  });
  const [maxDetourKm, setMaxDetourKm] = useState(4.0);
  const [luggageTier, setLuggageTier] = useState<NormalizedLuggageTier>("cabin");
  const [accessibilityNeeded, setAccessibilityNeeded] = useState(false);

  // Submission & feedback state
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [createdRequest, setCreatedRequest] =
    useState<NormalizedRideRequest | null>(null);

  // Saved normalized ride requests list & detail modal state
  const [requests, setRequests] = useState<NormalizedRideRequest[]>([]);
  const [requestsLoading, setRequestsLoading] = useState(true);
  const [requestsError, setRequestsError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const [detailRequest, setDetailRequest] =
    useState<NormalizedRideRequest | null>(null);
  const [detailLoadingId, setDetailLoadingId] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  // Load curated Mumbai transit hubs
  useEffect(() => {
    let active = true;
    api
      .getLocations()
      .then((locs) => {
        if (!active) return;
        setLocations(locs);
        if (locs.length >= 2) {
          setPickupLocationId((prev) =>
            locs.some((l) => l.id === prev) ? prev : locs[0].id
          );
          setDropLocationId((prev) =>
            locs.some((l) => l.id === prev) ? prev : locs[1].id
          );
        }
      })
      .catch((err) => {
        console.error("Failed to fetch locations:", err);
      })
      .finally(() => {
        if (active) setLocationsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const loadRideRequests = useCallback(async () => {
    setRequestsLoading(true);
    setRequestsError(null);
    try {
      const list = await api.listNormalizedRideRequests({ limit: 50 });
      setRequests(list);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : "Unable to load your ride requests from the server.";
      setRequestsError(message);
    } finally {
      setRequestsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .listNormalizedRideRequests({ limit: 50 })
      .then((list) => {
        if (active) {
          setRequests(list);
          setRequestsError(null);
        }
      })
      .catch((err) => {
        if (!active) return;
        const message =
          err instanceof ApiError
            ? err.message
            : "Unable to load your ride requests from the server.";
        setRequestsError(message);
      })
      .finally(() => {
        if (active) setRequestsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  // Close request details dialog on Escape key
  useEffect(() => {
    if (!detailRequest) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setDetailRequest(null);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [detailRequest]);

  const pickupLoc = useMemo(
    () => locations.find((l) => l.id === pickupLocationId),
    [locations, pickupLocationId]
  );
  const dropLoc = useMemo(
    () => locations.find((l) => l.id === dropLocationId),
    [locations, dropLocationId]
  );

  const previewEstimate = useMemo(
    () =>
      pickupLocationId !== dropLocationId
        ? estimateCorridorPreview(pickupLoc, dropLoc)
        : null,
    [pickupLoc, dropLoc, pickupLocationId, dropLocationId]
  );

  const previewStops: StopPoint[] = useMemo(() => {
    if (!pickupLoc || !dropLoc || pickupLoc.id === dropLoc.id) return [];
    return [
      {
        sequence_order: 1,
        lat: pickupLoc.lat,
        lng: pickupLoc.lng,
        type: "pickup",
        stop_role: "origin",
        passenger_id: "self",
        passenger_name: "You",
        location_id: pickupLoc.id,
        location_name: pickupLoc.name,
        estimated_time: departureTime || "Departure",
        is_user: true,
      },
      {
        sequence_order: 2,
        lat: dropLoc.lat,
        lng: dropLoc.lng,
        type: "dropoff",
        stop_role: "destination",
        passenger_id: "self",
        passenger_name: "You",
        location_id: dropLoc.id,
        location_name: dropLoc.name,
        estimated_time: previewEstimate
          ? `~${previewEstimate.estimatedDurationMin} min est.`
          : "Destination",
        is_user: true,
      },
    ];
  }, [pickupLoc, dropLoc, departureTime, previewEstimate]);

  const filteredRequests = useMemo(() => {
    if (statusFilter === "all") return requests;
    return requests.filter((req) => req.status === statusFilter);
  }, [requests, statusFilter]);

  const handleSwapLocations = () => {
    if (!pickupLocationId || !dropLocationId || pickupLocationId === dropLocationId) {
      return;
    }
    setPickupLocationId(dropLocationId);
    setDropLocationId(pickupLocationId);
    setValidationErrors([]);
    setSubmitError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;

    setSubmitError(null);
    setCreatedRequest(null);

    const validation = validateRideRequestForm({
      pickupLocationId,
      dropLocationId,
      departureDate,
      departureTime,
      timeWindowMins,
      seatCount,
      maxDetourKm,
      luggageTier,
    });

    if (!validation.valid || !validation.departureIso) {
      setValidationErrors(validation.errors);
      return;
    }

    setValidationErrors([]);
    setIsSubmitting(true);

    try {
      const created = await api.createNormalizedRideRequest({
        pickup_location_id: pickupLocationId,
        drop_location_id: dropLocationId,
        departure_at: validation.departureIso,
        time_window_mins: timeWindowMins,
        seat_count: seatCount,
        max_detour_km: maxDetourKm,
        luggage_tier: luggageTier,
        accessibility_needed: accessibilityNeeded,
      });
      setCreatedRequest(created);
      await loadRideRequests();
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : "Failed to save ride request. Please verify your parameters and retry.";
      setSubmitError(message);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleInspectRequest = async (requestId: string) => {
    setDetailError(null);
    setDetailLoadingId(requestId);
    try {
      const fresh = await api.getNormalizedRideRequest(requestId);
      setDetailRequest(fresh);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? err.message
          : "Unable to load request details.";
      setDetailError(message);
    } finally {
      setDetailLoadingId(null);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-8 text-[#111312]">
      <Header
        title="Request a Shared Ride"
        subtitle="Create a persistent corridor ride request and match with compatible riders and shared trips."
        actionButton={
          <button
            type="button"
            onClick={() => router.push("/matches")}
            className="btn-secondary px-4 py-2 text-xs flex items-center gap-1.5"
          >
            <Sparkles className="h-3.5 w-3.5 text-[#14533C]" />
            View Match Offers
          </button>
        }
      />

      {/* Post-Creation Confirmation Banner */}
      {createdRequest && (
        <div
          role="status"
          className="rounded-xl bg-[#ECF3F0] border border-[#14533C]/25 p-4 sm:p-5 flex flex-col md:flex-row md:items-center justify-between gap-4"
        >
          <div className="flex items-start gap-3">
            <div className="p-2 rounded-lg bg-white border border-[#14533C]/20 text-[#14533C] shrink-0">
              <CheckCircle2 className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm font-semibold text-[#111312]">
                Ride request saved
              </p>
              <p className="text-xs text-[#4B524E] mt-0.5">
                {createdRequest.pickup_location?.name ||
                  createdRequest.pickup_location_id}{" "}
                &rarr;{" "}
                {createdRequest.drop_location?.name ||
                  createdRequest.drop_location_id}{" "}
                &middot; {formatLocalDateTime(createdRequest.departure_at)} &middot;{" "}
                {createdRequest.seat_count} seat
                {createdRequest.seat_count > 1 ? "s" : ""}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleInspectRequest(createdRequest.id)}
              className="btn-secondary px-3.5 py-2 text-xs"
            >
              View Details
            </button>
            <button
              type="button"
              onClick={() =>
                router.push(`/matches?request_id=${encodeURIComponent(createdRequest.id)}`)
              }
              className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
            >
              Find Database Matches
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8">
        {/* Left Column: Normalized Ride Request Form */}
        <form
          onSubmit={handleSubmit}
          noValidate
          className="lg:col-span-7 surface-card p-6 sm:p-8 space-y-6"
        >
          <div>
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-sm font-semibold text-[#111312] flex items-center gap-2">
                <span className="flex items-center justify-center w-6 h-6 rounded-full bg-[#ECF3F0] text-[#14533C] border border-[#14533C]/25 text-xs font-semibold">
                  1
                </span>
                Corridor Route &amp; Departure
              </h2>

              <button
                type="button"
                onClick={handleSwapLocations}
                disabled={
                  locationsLoading || pickupLocationId === dropLocationId
                }
                className="inline-flex items-center gap-1 text-xs font-medium text-[#14533C] hover:text-[#0F402E] px-2.5 py-1 rounded-lg bg-[#EFEFED] border border-[#E2E4E0] disabled:opacity-50"
              >
                <ArrowLeftRight className="h-3.5 w-3.5" />
                Swap
              </button>
            </div>

            <div className="space-y-4">
              <div>
                <label
                  htmlFor="pickup-hub"
                  className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center gap-1.5"
                >
                  <MapPin className="h-3.5 w-3.5 text-[#14533C]" />
                  Pickup Hub
                </label>
                <select
                  id="pickup-hub"
                  value={pickupLocationId}
                  onChange={(e) => {
                    setPickupLocationId(e.target.value);
                    setValidationErrors([]);
                    setSubmitError(null);
                  }}
                  disabled={locationsLoading}
                  className="input-editorial p-3 text-sm font-medium"
                >
                  {locations.map((loc) => (
                    <option key={loc.id} value={loc.id}>
                      {loc.name} ({loc.category})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="dropoff-hub"
                  className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center gap-1.5"
                >
                  <Navigation className="h-3.5 w-3.5 text-[#14533C]" />
                  Drop-off Destination Hub
                </label>
                <select
                  id="dropoff-hub"
                  value={dropLocationId}
                  onChange={(e) => {
                    setDropLocationId(e.target.value);
                    setValidationErrors([]);
                    setSubmitError(null);
                  }}
                  disabled={locationsLoading}
                  className="input-editorial p-3 text-sm font-medium"
                >
                  {locations.map((loc) => (
                    <option key={loc.id} value={loc.id}>
                      {loc.name} ({loc.category})
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label
                    htmlFor="departure-date"
                    className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center gap-1.5"
                  >
                    <Calendar className="h-3.5 w-3.5 text-[#14533C]" />
                    Departure Date
                  </label>
                  <input
                    id="departure-date"
                    type="date"
                    value={departureDate}
                    min={defaultDateTime.date}
                    onChange={(e) => {
                      setDepartureDate(e.target.value);
                      setValidationErrors([]);
                      setSubmitError(null);
                    }}
                    className="input-editorial p-2.5 text-sm font-medium"
                  />
                </div>

                <div>
                  <label
                    htmlFor="departure-time"
                    className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center gap-1.5"
                  >
                    <Clock className="h-3.5 w-3.5 text-[#14533C]" />
                    Departure Time
                  </label>
                  <input
                    id="departure-time"
                    type="time"
                    value={departureTime}
                    onChange={(e) => {
                      setDepartureTime(e.target.value);
                      setValidationErrors([]);
                      setSubmitError(null);
                    }}
                    className="input-editorial p-2.5 text-sm font-medium"
                  />
                </div>
              </div>
            </div>
          </div>

          <hr className="border-[#E2E4E0]" />

          {/* Section 2: Seats, Flexibility & Detour */}
          <div className="space-y-4">
            <h2 className="text-sm font-semibold text-[#111312] flex items-center gap-2">
              <span className="flex items-center justify-center w-6 h-6 rounded-full bg-[#ECF3F0] text-[#14533C] border border-[#14533C]/25 text-xs font-semibold">
                2
              </span>
              Seats &amp; Matching Preferences
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <span className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center gap-1.5">
                  <Users className="h-3.5 w-3.5 text-[#14533C]" />
                  Seats Needed (1–6)
                </span>
                <div className="grid grid-cols-6 gap-1.5">
                  {[1, 2, 3, 4, 5, 6].map((num) => (
                    <button
                      key={num}
                      type="button"
                      onClick={() => setSeatCount(num)}
                      aria-pressed={seatCount === num}
                      className={`py-2 rounded-lg border text-xs font-semibold transition-colors ${
                        seatCount === num
                          ? "bg-[#14533C] text-white border-[#14533C]"
                          : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
                      }`}
                    >
                      {num}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label
                  htmlFor="time-window-mins"
                  className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center justify-between"
                >
                  <span className="flex items-center gap-1.5">
                    <Clock className="h-3.5 w-3.5 text-[#14533C]" />
                    Departure Window
                  </span>
                  <span className="text-[#14533C] font-semibold">
                    &plusmn;{timeWindowMins} min
                  </span>
                </label>
                <div className="flex flex-wrap gap-1.5">
                  {[10, 20, 30, 45, 60].map((mins) => (
                    <button
                      key={mins}
                      type="button"
                      onClick={() => setTimeWindowMins(mins)}
                      aria-pressed={timeWindowMins === mins}
                      className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold transition-colors ${
                        timeWindowMins === mins
                          ? "bg-[#14533C] text-white border-[#14533C]"
                          : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
                      }`}
                    >
                      {mins}m
                    </button>
                  ))}
                </div>
                <input
                  id="time-window-mins"
                  type="range"
                  min={5}
                  max={180}
                  step={5}
                  value={timeWindowMins}
                  onChange={(e) => setTimeWindowMins(Number(e.target.value))}
                  aria-label="Departure flexibility in minutes"
                  className="mt-2 w-full accent-[#14533C]"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="max-detour-km"
                className="flex justify-between text-xs font-semibold text-[#111312] mb-1.5"
              >
                <span className="flex items-center gap-1.5">
                  <Sliders className="h-3.5 w-3.5 text-[#14533C]" />
                  Maximum Detour Tolerance
                </span>
                <span className="text-[#14533C] font-semibold">
                  {maxDetourKm.toFixed(1)} km
                </span>
              </label>
              <input
                id="max-detour-km"
                type="range"
                min={0.5}
                max={25.0}
                step={0.5}
                value={maxDetourKm}
                onChange={(e) => setMaxDetourKm(Number(e.target.value))}
                className="w-full accent-[#14533C]"
              />
              <div className="flex justify-between text-xs text-[#6E7571] mt-1">
                <span>0.5 km (Direct)</span>
                <span>25.0 km (Flexible)</span>
              </div>
            </div>

            <div>
              <span className="block text-xs font-semibold text-[#111312] mb-1.5 flex items-center gap-1.5">
                <Briefcase className="h-3.5 w-3.5 text-[#14533C]" />
                Luggage Tier
              </span>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {LUGGAGE_TIER_OPTIONS.map((option) => (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => setLuggageTier(option.value)}
                    aria-pressed={luggageTier === option.value}
                    className={`text-left p-2.5 rounded-lg border transition-colors ${
                      luggageTier === option.value
                        ? "bg-[#ECF3F0] border-[#14533C] text-[#111312]"
                        : "bg-[#F7F7F5] border-[#E2E4E0] text-[#4B524E] hover:bg-[#EFEFED]"
                    }`}
                  >
                    <span className="block text-xs font-semibold">{option.label}</span>
                    <span className="block text-[11px] text-[#6E7571] mt-0.5">
                      {option.description}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            <label className="flex items-center gap-2.5 p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] cursor-pointer">
              <input
                type="checkbox"
                checked={accessibilityNeeded}
                onChange={(e) => setAccessibilityNeeded(e.target.checked)}
                className="h-4 w-4 rounded accent-[#14533C]"
              />
              <Accessibility className="h-4 w-4 text-[#14533C] shrink-0" />
              <span className="text-xs font-medium text-[#111312]">
                Require wheelchair-accessible / step-free vehicle
              </span>
            </label>
          </div>

          {/* Client-side & Backend Error Banners */}
          {validationErrors.length > 0 && (
            <div
              role="alert"
              className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13] space-y-1"
            >
              <div className="font-semibold flex items-center gap-1.5">
                <AlertCircle className="h-4 w-4 text-[#9A5B13] shrink-0" />
                Please review the request parameters:
              </div>
              <ul className="list-disc pl-5 space-y-0.5">
                {validationErrors.map((err) => (
                  <li key={err}>{err}</li>
                ))}
              </ul>
            </div>
          )}

          {submitError && (
            <div
              role="alert"
              className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-3 text-xs font-medium text-[#B42318] flex items-center gap-2"
            >
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{submitError}</span>
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting || locationsLoading}
            className="w-full btn-primary py-3 text-sm flex items-center justify-center gap-2 disabled:opacity-60"
          >
            {isSubmitting ? "Submitting Request..." : "Submit Ride Request"}
            <ArrowRight className="h-4 w-4" />
          </button>
        </form>

        {/* Right Column: Pre-Submit Route Preview & Map */}
        <aside className="lg:col-span-5 space-y-5">
          <div className="surface-card p-5 sm:p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-[#E2E4E0] pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#111312]">
                  Estimated Corridor Preview
                </h3>
                <p className="text-xs text-[#6E7571]">
                  Geometric estimate from hub coordinates before matching
                </p>
              </div>
              <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-[#EFEFED] text-[#4B524E] border border-[#E2E4E0]">
                Pre-Submit
              </span>
            </div>

            {previewEstimate ? (
              <div className="grid grid-cols-2 gap-3 text-center">
                <div className="surface-subtle p-3">
                  <span className="text-xs text-[#6E7571] block">
                    Est. Corridor Distance
                  </span>
                  <span className="text-lg font-semibold text-[#111312]">
                    {previewEstimate.distanceKm} km
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-xs text-[#6E7571] block">
                    Est. Travel Time
                  </span>
                  <span className="text-lg font-semibold text-[#111312]">
                    ~{previewEstimate.estimatedDurationMin} min
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-xs text-[#6E7571] block">
                    Est. Solo Fare
                  </span>
                  <span className="text-base font-semibold text-[#4B524E]">
                    &#8377;{previewEstimate.estimatedSoloFareInr}
                  </span>
                </div>
                <div className="p-3 rounded-lg bg-[#ECF3F0] border border-[#14533C]/25">
                  <span className="text-xs text-[#14533C] font-medium block">
                    Est. Pooled Range
                  </span>
                  <span className="text-base font-semibold text-[#14533C]">
                    &#8377;{previewEstimate.estimatedPooledMinInr}–&#8377;
                    {previewEstimate.estimatedPooledMaxInr}
                  </span>
                </div>
              </div>
            ) : (
              <div className="p-4 rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 text-xs text-[#9A5B13]">
                Select two distinct Mumbai corridor hubs to preview route
                distance and estimated pooled range.
              </div>
            )}

            <div className="flex items-start gap-2 rounded-lg bg-[#F7F7F5] p-3 text-xs text-[#4B524E] border border-[#E2E4E0]">
              <Info className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
              <span>
                Submitting creates your saved request. On the next step, the
                matching engine evaluates actual overlap, detour, and offers.
              </span>
            </div>
          </div>

          {previewStops.length === 2 && previewEstimate && (
            <SchematicRouteMap
              stops={previewStops}
              distanceKm={previewEstimate.distanceKm}
              durationMin={previewEstimate.estimatedDurationMin}
              compact
            />
          )}
        </aside>
      </div>

      {/* Section 3: Persisted User Ride Requests Management */}
      <section
        aria-labelledby="my-requests-heading"
        className="surface-card p-6 sm:p-8 space-y-5"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#E2E4E0] pb-4">
          <div>
            <h2
              id="my-requests-heading"
              className="text-lg font-semibold text-[#111312]"
            >
              Your Ride Requests
            </h2>
            <p className="text-xs text-[#6E7571] mt-0.5">
              Saved requests owned by your signed-in account. Select an active
              request to run corridor matching.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {["all", "active", "matched", "cancelled", "expired"].map((st) => (
              <button
                key={st}
                type="button"
                onClick={() => setStatusFilter(st)}
                aria-pressed={statusFilter === st}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold capitalize border transition-colors ${
                  statusFilter === st
                    ? "bg-[#14533C] text-white border-[#14533C]"
                    : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
                }`}
              >
                {st}
              </button>
            ))}

            <button
              type="button"
              onClick={() => void loadRideRequests()}
              disabled={requestsLoading}
              className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1.5"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${requestsLoading ? "animate-spin" : ""}`}
              />
              Refresh
            </button>
          </div>
        </div>

        {detailError && (
          <div
            role="alert"
            className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-3 text-xs font-medium text-[#B42318] flex items-center gap-2"
          >
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{detailError}</span>
          </div>
        )}

        {requestsLoading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[1, 2].map((skeleton) => (
              <div
                key={skeleton}
                className="h-36 rounded-xl bg-[#EFEFED] animate-pulse border border-[#E2E4E0]"
              />
            ))}
          </div>
        ) : requestsError ? (
          <div
            role="alert"
            className="rounded-xl bg-[#FEF3F2] border border-[#B42318]/25 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
          >
            <div className="flex items-center gap-2 text-xs font-medium text-[#B42318]">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{requestsError}</span>
            </div>
            <button
              type="button"
              onClick={() => void loadRideRequests()}
              className="btn-secondary px-3.5 py-1.5 text-xs self-start sm:self-auto"
            >
              Retry
            </button>
          </div>
        ) : filteredRequests.length === 0 ? (
          <div className="surface-card p-8 text-center space-y-2">
            <p className="text-sm font-semibold text-[#111312]">
              {statusFilter === "all"
                ? "No normalized ride requests yet"
                : `No ${statusFilter} ride requests found`}
            </p>
            <p className="text-xs text-[#6E7571]">
              Use the form above to submit a real ride request for a Mumbai
              corridor.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {filteredRequests.map((req) => {
              const pickupName =
                req.pickup_location?.name || req.pickup_location_id;
              const dropName = req.drop_location?.name || req.drop_location_id;
              const eligible = isRequestEligibleForMatching(req);

              return (
                <article
                  key={req.id}
                  className="surface-card p-4 flex flex-col justify-between gap-3"
                >
                  <div className="space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-[#111312]">
                          {pickupName} &rarr; {dropName}
                        </p>
                        <p className="text-xs text-[#6E7571] mt-0.5">
                          Departure: {formatLocalDateTime(req.departure_at)}
                        </p>
                      </div>
                      <span
                        className={`text-[11px] font-semibold uppercase px-2.5 py-0.5 rounded-full border shrink-0 ${getStatusBadgeClass(
                          req.status
                        )}`}
                      >
                        {req.status}
                      </span>
                    </div>

                    <div className="flex flex-wrap gap-2 text-xs text-[#4B524E]">
                      <span className="px-2 py-0.5 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] font-medium">
                        {req.seat_count} seat{req.seat_count > 1 ? "s" : ""}
                      </span>
                      <span className="px-2 py-0.5 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] font-medium">
                        &plusmn;{req.time_window_mins}m window
                      </span>
                      <span className="px-2 py-0.5 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] font-medium">
                        &le;{req.max_detour_km.toFixed(1)} km detour
                      </span>
                      <span className="px-2 py-0.5 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] font-medium capitalize">
                        {req.luggage_tier} luggage
                      </span>
                      {req.accessibility_needed && (
                        <span className="px-2 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C] border border-[#14533C]/25 font-medium">
                          Accessible
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-[#E2E4E0]">
                    <button
                      type="button"
                      onClick={() => handleInspectRequest(req.id)}
                      disabled={detailLoadingId === req.id}
                      className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1.5"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      {detailLoadingId === req.id ? "Loading..." : "Details"}
                    </button>

                    {eligible ? (
                      <button
                        type="button"
                        onClick={() =>
                          router.push(
                            `/matches?request_id=${encodeURIComponent(req.id)}`
                          )
                        }
                        className="btn-primary px-3.5 py-1.5 text-xs flex items-center gap-1.5"
                      >
                        Find Matches
                        <ArrowRight className="h-3.5 w-3.5" />
                      </button>
                    ) : (
                      <span className="text-xs font-medium text-[#6E7571]">
                        Matching unavailable ({req.status})
                      </span>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Request Detail Dialog */}
      {detailRequest && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#111312]/45 p-4"
          onClick={() => setDetailRequest(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="request-detail-title"
            className="w-full max-w-lg rounded-xl bg-white border border-[#E2E4E0] p-6 shadow-md space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-[#E2E4E0] pb-3">
              <div>
                <h3
                  id="request-detail-title"
                  className="text-base font-semibold text-[#111312]"
                >
                  Ride Request Details
                </h3>
                <div className="flex flex-wrap items-center gap-2 mt-0.5">
                  <p className="text-xs text-[#6E7571] font-mono">
                    ID: {detailRequest.id}
                  </p>
                  <CopyButton
                    value={detailRequest.id}
                    label="Copy ID"
                    ariaLabel="Copy ride request ID"
                  />
                </div>
              </div>
              <button
                type="button"
                aria-label="Close ride request details"
                onClick={() => setDetailRequest(null)}
                className="p-1.5 rounded-lg bg-[#EFEFED] text-[#4B524E] hover:bg-[#E2E4E0] hover:text-[#111312] transition-colors"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-2.5 text-xs">
              <div className="flex justify-between gap-4 py-1.5 border-b border-[#E2E4E0]">
                <span className="text-[#6E7571] font-medium">Status</span>
                <span
                  className={`font-semibold uppercase px-2.5 py-0.5 rounded-full border text-[11px] ${getStatusBadgeClass(
                    detailRequest.status
                  )}`}
                >
                  {detailRequest.status}
                </span>
              </div>
              <div className="flex justify-between gap-4 py-1.5 border-b border-[#E2E4E0]">
                <span className="text-[#6E7571] font-medium">Pickup Hub</span>
                <span className="font-semibold text-[#111312] text-right">
                  {detailRequest.pickup_location?.name ||
                    detailRequest.pickup_location_id}
                </span>
              </div>
              <div className="flex justify-between gap-4 py-1.5 border-b border-[#E2E4E0]">
                <span className="text-[#6E7571] font-medium">Drop-off Hub</span>
                <span className="font-semibold text-[#111312] text-right">
                  {detailRequest.drop_location?.name ||
                    detailRequest.drop_location_id}
                </span>
              </div>
              <div className="flex justify-between gap-4 py-1.5 border-b border-[#E2E4E0]">
                <span className="text-[#6E7571] font-medium">Departure</span>
                <span className="font-semibold text-[#111312]">
                  {formatLocalDateTime(detailRequest.departure_at)}
                </span>
              </div>
              <div className="flex justify-between gap-4 py-1.5 border-b border-[#E2E4E0]">
                <span className="text-[#6E7571] font-medium">
                  Window / Seats / Max Detour
                </span>
                <span className="font-semibold text-[#111312]">
                  &plusmn;{detailRequest.time_window_mins}m &middot;{" "}
                  {detailRequest.seat_count} seat(s) &middot;{" "}
                  {detailRequest.max_detour_km.toFixed(1)} km
                </span>
              </div>
              <div className="flex justify-between gap-4 py-1.5 border-b border-[#E2E4E0]">
                <span className="text-[#6E7571] font-medium">
                  Luggage / Accessibility
                </span>
                <span className="font-semibold text-[#111312] capitalize">
                  {detailRequest.luggage_tier} &middot;{" "}
                  {detailRequest.accessibility_needed
                    ? "Step-free required"
                    : "Standard"}
                </span>
              </div>
              <div className="flex justify-between gap-4 py-1.5">
                <span className="text-[#6E7571] font-medium">Created At</span>
                <span className="font-medium text-[#4B524E]">
                  {formatLocalDateTime(detailRequest.created_at)}
                </span>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#E2E4E0]">
              <button
                type="button"
                onClick={() => setDetailRequest(null)}
                className="btn-secondary px-4 py-2 text-xs"
              >
                Close
              </button>
              {isRequestEligibleForMatching(detailRequest) && (
                <button
                  type="button"
                  onClick={() => {
                    const reqId = detailRequest.id;
                    setDetailRequest(null);
                    router.push(`/matches?request_id=${encodeURIComponent(reqId)}`);
                  }}
                  className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
                >
                  Run Matching
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function BookRidePage() {
  return (
    <AuthGuard
      title="Sign In to Request a Shared Ride"
      description="Create and manage persistent corridor ride requests linked securely to your Rovana commuter profile."
    >
      <Suspense
        fallback={
          <div className="p-10 text-center text-xs text-[#6E7571]">
            Loading ride request planner...
          </div>
        }
      >
        <BookRideContent />
      </Suspense>
    </AuthGuard>
  );
}
