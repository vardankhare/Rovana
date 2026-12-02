"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AuthGuard } from "@/components/AuthGuard";
import { Header } from "@/components/Header";
import { SchematicRouteMap } from "@/components/SchematicRouteMap";
import { PassengerLiveTrackingCard } from "@/components/PassengerLiveTrackingCard";
import { StatusPill } from "@/components/StatusPill";
import { CopyButton } from "@/components/CopyButton";
import { api, ApiError } from "@/services/api";
import {
  LiveLocationPoint,
  RouteProgressSnapshot,
  SharedTripDetail,
  TripSafetyIncident,
  TripSafetyIncidentType,
} from "@/types";
import {
  formatLocalDateTime,
  getActiveRouteStopsForMap,
  projectSharedTripForSafeDisplay,
} from "@/utils/normalizedUtils";
import {
  ArrowLeft,
  AlertCircle,
  RefreshCw,
  Clock,
  Car,
  User,
  Users,
  MapPin,
  Accessibility,
  ShieldCheck,
} from "lucide-react";

function SharedTripContent() {
  const params = useParams<{ tripId: string }>();
  const tripId =
    typeof params?.tripId === "string" ? decodeURIComponent(params.tripId) : "";

  const [trip, setTrip] = useState<SharedTripDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [liveLocation, setLiveLocation] = useState<LiveLocationPoint | null>(null);
  const [routeProgress, setRouteProgress] = useState<RouteProgressSnapshot | null>(null);
  const [safetyType, setSafetyType] = useState<TripSafetyIncidentType>("sos_emergency");
  const [safetyDesc, setSafetyDesc] = useState("");
  const [safetySubmitting, setSafetySubmitting] = useState(false);
  const [safetyError, setSafetyError] = useState<string | null>(null);
  const [safetyReceipt, setSafetyReceipt] = useState<TripSafetyIncident | null>(null);

  const handleSubmitSafetyReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trip || safetySubmitting) return;
    setSafetySubmitting(true);
    setSafetyError(null);
    try {
      const created = await api.reportTripEmergency(trip.id, {
        incident_type: safetyType,
        severity: safetyType === "sos_emergency" || safetyType === "medical" ? "critical" : "high",
        description: safetyDesc.trim(),
        latitude: liveLocation?.latitude ?? null,
        longitude: liveLocation?.longitude ?? null,
      });
      setSafetyReceipt(created);
      setSafetyDesc("");
    } catch (err) {
      setSafetyError(
        err instanceof ApiError ? err.message : "Unable to submit safety report."
      );
    } finally {
      setSafetySubmitting(false);
    }
  };

  const refreshTrip = useCallback(async () => {
    if (!tripId) return;
    setRefreshing(true);
    setErrorMessage(null);
    try {
      const fresh = await api.getNormalizedSharedTrip(tripId);
      setTrip(fresh);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to load shared trip details.";
      setErrorMessage(msg);
      if (err instanceof ApiError && (err.status === 403 || err.status === 404)) {
        setTrip(null);
      }
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }, [tripId]);

  useEffect(() => {
    let active = true;
    if (!tripId) return;
    api
      .getNormalizedSharedTrip(tripId)
      .then((fresh) => {
        if (!active) return;
        setTrip(fresh);
        setErrorMessage(null);
      })
      .catch((err) => {
        if (!active) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "Unable to retrieve this shared trip.";
        setErrorMessage(msg);
        setTrip(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tripId]);

  const safe = trip ? projectSharedTripForSafeDisplay(trip) : null;
  const activeMapStops = trip ? getActiveRouteStopsForMap(trip.stops) : [];
  const sortedStops = trip
    ? [...trip.stops].sort((a, b) => a.sequence_order - b.sequence_order)
    : [];

  return (
    <div className="max-w-6xl mx-auto space-y-6 text-[#111312]">
      <Header
        title="Shared Trip Overview"
        subtitle="Authoritative corridor capacity, anonymized co-passenger seat allocation, and stop itinerary."
        actionButton={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void refreshTrip()}
              disabled={refreshing}
              className="btn-secondary px-3.5 py-2 text-xs"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              />
              Refresh
            </button>
            <Link href="/trips" className="btn-primary px-4 py-2 text-xs">
              <ArrowLeft className="h-3.5 w-3.5" />
              My Bookings
            </Link>
          </div>
        }
      />

      {loading ? (
        <div className="surface-card p-10 text-center text-xs text-[#4B524E] animate-pulse">
          Loading shared trip from backend...
        </div>
      ) : errorMessage && !trip ? (
        <div
          role="alert"
          className="surface-card border-[#F6C8C4] p-8 text-center space-y-4"
        >
          <AlertCircle className="h-8 w-8 text-[#B42318] mx-auto" />
          <div className="space-y-1">
            <h2 className="text-base font-bold text-[#111312]">
              Shared Trip Inaccessible
            </h2>
            <p className="text-xs text-[#B42318] max-w-md mx-auto">
              {errorMessage}
            </p>
          </div>
          <Link href="/trips" className="btn-primary px-4 py-2 text-xs inline-flex">
            <ArrowLeft className="h-3.5 w-3.5" />
            Return to My Bookings
          </Link>
        </div>
      ) : safe ? (
        <>
          {/* Summary Header */}
          <section className="surface-card p-5 sm:p-7 space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E2E4E0] pb-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] text-[#111312]">
                    {safe.id}
                  </span>
                  <CopyButton
                    value={safe.id}
                    label="Copy Trip ID"
                    ariaLabel="Copy shared trip ID"
                  />
                  <StatusPill status={safe.status} prefix="Trip" />
                </div>
                <h2 className="text-xl font-bold text-[#111312]">
                  {safe.originName} &rarr; {safe.destinationName}
                </h2>
                <p className="text-xs text-[#4B524E] flex flex-wrap items-center gap-1.5">
                  <Clock className="h-3.5 w-3.5 text-[#14533C]" />
                  <span>
                    Scheduled: {formatLocalDateTime(safe.scheduledDepartureAt)}
                  </span>
                  {safe.estimatedArrivalAt && (
                    <span>
                      &middot; Est. Arrival{" "}
                      {formatLocalDateTime(safe.estimatedArrivalAt)}
                    </span>
                  )}
                  {safe.startedAt && (
                    <span>
                      &middot; Started {formatLocalDateTime(safe.startedAt)}
                    </span>
                  )}
                  {safe.completedAt && (
                    <span>
                      &middot; Completed {formatLocalDateTime(safe.completedAt)}
                    </span>
                  )}
                </p>
              </div>

              <div className="text-right">
                <span className="text-[11px] text-[#6E7571] block">
                  Total Pooled Trip Fare
                </span>
                <span className="text-xl font-bold text-[#14533C]">
                  &#8377;{safe.totalPooledFareInr}
                </span>
              </div>
            </div>

            {safe.status === "cancelled" && (
              <div className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] p-3.5 text-xs text-[#B42318]">
                <span className="font-bold">Trip Cancelled:</span>{" "}
                {safe.cancellationReason || "All passenger bookings cancelled."}
                {safe.cancelledAt &&
                  ` (${formatLocalDateTime(safe.cancelledAt)})`}
              </div>
            )}

            {/* Capacity & Telemetry Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
              <div className="p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
                <span className="text-[11px] text-[#6E7571] block">
                  Booked / Capacity
                </span>
                <span className="text-base font-bold text-[#111312]">
                  {safe.seatsBooked} / {safe.seatCapacity} seats
                </span>
              </div>
              <div className="p-3 rounded-lg bg-[#ECF3F0] border border-[#B7D2C6]">
                <span className="text-[11px] text-[#14533C] font-semibold block">
                  Available Seats
                </span>
                <span className="text-base font-bold text-[#14533C]">
                  {safe.availableSeats} open
                </span>
              </div>
              <div className="p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
                <span className="text-[11px] text-[#6E7571] block">
                  Corridor Distance
                </span>
                <span className="text-sm font-bold text-[#111312]">
                  {safe.totalDistanceKm.toFixed(1)} km
                </span>
              </div>
              <div className="p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
                <span className="text-[11px] text-[#6E7571] block">
                  Est. Duration
                </span>
                <span className="text-sm font-bold text-[#111312]">
                  {safe.totalDurationMin} mins
                </span>
              </div>
            </div>

            {/* Public Vehicle & Driver Info (zero PII or plate) */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-4 flex items-center gap-3 text-xs">
                <User className="h-5 w-5 text-[#14533C] shrink-0" />
                <div>
                  <p className="text-[11px] font-semibold text-[#6E7571]">
                    Driver Summary
                  </p>
                  <p className="text-sm font-bold text-[#111312]">
                    {safe.driver.displayName}
                  </p>
                  <p className="text-[11px] text-[#4B524E]">
                    Rating {safe.driver.rating.toFixed(1)} &middot;{" "}
                    {safe.driver.totalTrips} completed trips
                  </p>
                </div>
              </div>

              <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-4 flex items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-3">
                  <Car className="h-5 w-5 text-[#14533C] shrink-0" />
                  <div>
                    <p className="text-[11px] font-semibold text-[#6E7571]">
                      Assigned Vehicle
                    </p>
                    <p className="text-sm font-bold text-[#111312]">
                      {safe.vehicle.makeModel} ({safe.vehicle.category})
                    </p>
                    <p className="text-[11px] text-[#4B524E] capitalize">
                      {safe.vehicle.fuelType}
                      {safe.vehicle.color ? ` · ${safe.vehicle.color}` : ""} &middot;{" "}
                      {safe.vehicle.luggageCapacity} luggage capacity
                    </p>
                  </div>
                </div>
                {safe.vehicle.wheelchairAccessible && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C]">
                    <Accessibility className="h-3 w-3" />
                    Accessible
                  </span>
                )}
              </div>
            </div>
          </section>

          {/* Route Map + Stops & Participants */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 space-y-6">
              {activeMapStops.length >= 2 ? (
                <SchematicRouteMap
                  stops={activeMapStops}
                  distanceKm={safe.totalDistanceKm}
                  durationMin={safe.totalDurationMin}
                  liveLocation={liveLocation}
                  routeProgress={routeProgress}
                />
              ) : (
                <div className="surface-card p-8 text-center text-xs text-[#4B524E] space-y-2">
                  <MapPin className="h-6 w-6 text-[#6E7571] mx-auto" />
                  <p className="font-bold text-[#111312]">
                    No active map route to display
                  </p>
                  <p>
                    Fewer than two active (non-cancelled) corridor stops remain
                    on this trip.
                  </p>
                </div>
              )}

              <PassengerLiveTrackingCard
                tripId={safe.id}
                tripStatus={safe.status}
                canViewLiveTracking={
                  safe.participants.some((p) => p.isSelf)
                    ? safe.participants.some(
                        (p) =>
                          p.isSelf &&
                          (p.status === "confirmed" || p.status === "boarded")
                      )
                    : true
                }
                onLiveLocationChange={setLiveLocation}
                onRouteProgressChange={setRouteProgress}
              />

              {/* Anonymized Participants */}
              <section className="surface-card p-5 space-y-3">
                <div className="flex items-center justify-between border-b border-[#E2E4E0] pb-3">
                  <h3 className="text-sm font-bold text-[#111312] flex items-center gap-1.5">
                    <Users className="h-4 w-4 text-[#14533C]" />
                    Participant Seat Allocations ({safe.participants.length})
                  </h3>
                  <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#14533C]">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Anonymized
                  </span>
                </div>

                {safe.participants.length === 0 ? (
                  <p className="text-xs text-[#6E7571]">
                    No participants currently recorded.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {safe.participants.map((participant, idx) => (
                      <li
                        key={`${participant.label}-${idx}`}
                        className={`rounded-lg p-3 border text-xs flex flex-wrap items-center justify-between gap-2 ${
                          participant.isSelf
                            ? "bg-[#ECF3F0] border-[#B7D2C6]"
                            : "bg-[#F7F7F5] border-[#E2E4E0]"
                        }`}
                      >
                        <div>
                          <p className="font-bold text-[#111312]">
                            {participant.label}
                          </p>
                          <p className="text-[11px] text-[#4B524E]">
                            {participant.pickupName} &rarr;{" "}
                            {participant.dropName} &middot;{" "}
                            {participant.seatsAllocated} seat(s)
                          </p>
                        </div>
                        <StatusPill status={participant.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            {/* Chronological Stops Timeline */}
            <section className="lg:col-span-5 surface-card p-5 space-y-3 h-fit">
              <h3 className="text-sm font-bold text-[#111312] flex items-center gap-1.5 border-b border-[#E2E4E0] pb-3">
                <MapPin className="h-4 w-4 text-[#14533C]" />
                All Stops Timeline ({sortedStops.length})
              </h3>

              {sortedStops.length === 0 ? (
                <p className="text-xs text-[#6E7571]">No stops recorded.</p>
              ) : (
                <ul className="space-y-2">
                  {sortedStops.map((stop) => {
                    const isCancelled = stop.status === "cancelled";
                    return (
                      <li
                        key={stop.id}
                        className={`rounded-lg p-3 border text-xs flex items-start justify-between gap-2 ${
                          isCancelled
                            ? "bg-[#FEF3F2] border-[#F6C8C4] opacity-75"
                            : stop.is_own_stop
                            ? "bg-[#ECF3F0] border-[#B7D2C6]"
                            : "bg-[#F7F7F5] border-[#E2E4E0]"
                        }`}
                      >
                        <div>
                          <p
                            className={`font-bold ${
                              isCancelled
                                ? "line-through text-[#B42318]"
                                : "text-[#111312]"
                            }`}
                          >
                            {stop.sequence_order}. {stop.location_name}
                          </p>
                          <p className="text-[11px] text-[#4B524E] capitalize">
                            {stop.stop_type} &middot;{" "}
                            {stop.is_own_stop
                              ? "Your stop"
                              : stop.stop_type === "waypoint"
                              ? "Driver corridor hub"
                              : "Co-passenger"}
                            {stop.estimated_arrival_at
                              ? ` · ETA ${formatLocalDateTime(
                                  stop.estimated_arrival_at
                                )}`
                              : ""}
                          </p>
                        </div>
                        <StatusPill status={stop.status} />
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </div>

          {(safe.status === "scheduled" ||
            safe.status === "upcoming" ||
            safe.status === "in_progress") && (
            <section className="surface-card border-[#F0D6B3] p-5 sm:p-6 space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h3 className="text-sm font-bold text-[#111312] flex items-center gap-2">
                    <ShieldCheck className="h-4 w-4 text-[#9A5B13]" />
                    In-Trip Safety &amp; Admin Support
                  </h3>
                  <p className="text-xs text-[#4B524E] mt-0.5">
                    Logs an urgent safety report for platform administrators only. This does not dispatch police or emergency services—dial local emergency responders directly if you are in danger.
                  </p>
                </div>
              </div>

              {safetyReceipt && (
                <div className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-3 text-xs text-[#14533C]">
                  <span className="font-bold">Incident Logged ({safetyReceipt.id}):</span>{" "}
                  {safetyReceipt.notice}
                </div>
              )}
              {safetyError && (
                <div className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] p-3 text-xs text-[#B42318]">
                  {safetyError}
                </div>
              )}

              <form onSubmit={(e) => void handleSubmitSafetyReport(e)} className="grid grid-cols-1 md:grid-cols-4 gap-3">
                <select
                  aria-label="Safety incident type"
                  value={safetyType}
                  onChange={(e) => setSafetyType(e.target.value as TripSafetyIncidentType)}
                  className="input-editorial px-3 py-2 text-xs font-medium"
                >
                  <option value="sos_emergency">Urgent Safety SOS</option>
                  <option value="medical">Medical Assistance</option>
                  <option value="vehicle_breakdown">Vehicle Breakdown</option>
                  <option value="route_deviation">Unsafe Route Deviation</option>
                  <option value="safety_concern">General Safety Concern</option>
                </select>
                <input
                  type="text"
                  required
                  minLength={5}
                  maxLength={500}
                  value={safetyDesc}
                  onChange={(e) => setSafetyDesc(e.target.value)}
                  placeholder="Describe the situation briefly (min 5 chars)..."
                  className="md:col-span-2 input-editorial px-3 py-2 text-xs"
                />
                <button
                  type="submit"
                  disabled={safetySubmitting || safetyDesc.trim().length < 5}
                  className="rounded-lg bg-[#9A5B13] hover:bg-[#7F490E] disabled:opacity-50 text-white px-4 py-2 text-xs font-semibold transition-colors"
                >
                  {safetySubmitting ? "Sending Alert..." : "Notify Admin Safety"}
                </button>
              </form>
            </section>
          )}
        </>
      ) : null}
    </div>
  );
}

export default function SharedTripPage() {
  return (
    <AuthGuard
      title="Sign In to View Shared Trip"
      description="Shared trip itineraries and anonymized participant rosters are accessible strictly to trip participants."
    >
      <SharedTripContent />
    </AuthGuard>
  );
}
