"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AuthGuard } from "@/components/AuthGuard";
import { Header } from "@/components/Header";
import { StatusPill } from "@/components/StatusPill";
import { SchematicRouteMap } from "@/components/SchematicRouteMap";
import { CopyButton } from "@/components/CopyButton";
import { DriverLiveTrackingPanel } from "@/components/driver/DriverLiveTrackingPanel";
import { api, ApiError } from "@/services/api";
import { DriverTripDetail, Location, TripTrackingState } from "@/types";
import {
  canDriverEditOrCancelTrip,
  canDriverModifyTripRouteOrTime,
  combineLocalDateAndTimeToUtcIso,
  formatLocalDateTime,
  getActiveRouteStopsForMap,
  projectDriverTripForSafeDisplay,
  sanitizeLiveLocationForMap,
} from "@/utils/normalizedUtils";
import {
  ArrowLeft,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  Users,
  MapPin,
  Clock,
  Car,
  XCircle,
  Play,
} from "lucide-react";

function DriverTripManageContent() {
  const params = useParams<{ tripId: string }>();
  const tripId =
    typeof params?.tripId === "string" ? decodeURIComponent(params.tripId) : "";

  const [trip, setTrip] = useState<DriverTripDetail | null>(null);
  const [locations, setLocations] = useState<Location[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Edit form fields hydrated from server response
  const [seatCapacity, setSeatCapacity] = useState<number>(3);
  const [luggageUnits, setLuggageUnits] = useState<number>(2);
  const [accessibilityAvailable, setAccessibilityAvailable] = useState(false);
  const [driverNotes, setDriverNotes] = useState("");
  const [departureDate, setDepartureDate] = useState("");
  const [departureTime, setDepartureTime] = useState("");
  const [cancelReason, setCancelReason] = useState("Driver schedule change");
  const [showCancelDialog, setShowCancelDialog] = useState(false);

  const [isMutating, setIsMutating] = useState(false);
  const [trackingState, setTrackingState] = useState<TripTrackingState | null>(null);
  const mutationLockRef = useRef(false);

  const syncFormFields = (data: DriverTripDetail) => {
    setSeatCapacity(data.seat_capacity);
    setLuggageUnits(data.luggage_capacity_units ?? data.vehicle.luggage_capacity);
    setAccessibilityAvailable(
      data.accessibility_available ?? data.vehicle.wheelchair_accessible
    );
    setDriverNotes(data.driver_notes || "");
    const d = new Date(data.scheduled_departure_at);
    if (!Number.isNaN(d.getTime())) {
      const yyyy = d.getFullYear();
      const mm = String(d.getMonth() + 1).padStart(2, "0");
      const dd = String(d.getDate()).padStart(2, "0");
      const hh = String(d.getHours()).padStart(2, "0");
      const min = String(d.getMinutes()).padStart(2, "0");
      setDepartureDate(`${yyyy}-${mm}-${dd}`);
      setDepartureTime(`${hh}:${min}`);
    }
  };

  const refreshTrip = useCallback(async () => {
    if (!tripId) return;
    setRefreshing(true);
    setErrorMsg(null);
    try {
      const fresh = await api.getDriverTrip(tripId);
      setTrip(fresh);
      syncFormFields(fresh);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Unable to load published trip."
      );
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
    Promise.all([api.getDriverTrip(tripId), api.getLocations().catch(() => [])])
      .then(([fresh, locs]) => {
        if (!active) return;
        setTrip(fresh);
        setLocations(locs);
        syncFormFields(fresh);
        setErrorMsg(null);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof ApiError ? err.message : "Unable to load published trip."
        );
        setTrip(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [tripId]);

  const handleSaveUpdates = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!trip || mutationLockRef.current) return;
    mutationLockRef.current = true;
    setIsMutating(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const canModifySchedule = canDriverModifyTripRouteOrTime(trip);
      const depIso =
        canModifySchedule && (departureDate || departureTime)
          ? combineLocalDateAndTimeToUtcIso(departureDate, departureTime)
          : null;
      if (canModifySchedule && (departureDate || departureTime) && !depIso) {
        setErrorMsg("Please provide a valid future departure date and time.");
        return;
      }

      const updated = await api.updateDriverTrip(trip.id, {
        seat_capacity: seatCapacity,
        luggage_capacity_units: luggageUnits,
        accessibility_available: accessibilityAvailable,
        driver_notes: driverNotes.trim() || null,
        ...(depIso ? { scheduled_departure_at: depIso } : {}),
      });
      setTrip(updated);
      syncFormFields(updated);
      setSuccessMsg("Published trip settings updated successfully.");
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Failed to update trip settings."
      );
    } finally {
      mutationLockRef.current = false;
      setIsMutating(false);
    }
  };

  const handleLifecycleAction = async (
    action: "start" | "complete" | "cancel"
  ) => {
    if (!trip || mutationLockRef.current) return;
    mutationLockRef.current = true;
    setIsMutating(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const updated =
        action === "start"
          ? await api.startDriverTrip(trip.id)
          : action === "complete"
          ? await api.completeDriverTrip(trip.id)
          : await api.cancelDriverTrip(trip.id, { reason: cancelReason });
      setTrip(updated);
      syncFormFields(updated);
      setShowCancelDialog(false);
      setSuccessMsg(
        action === "cancel"
          ? "Trip cancelled and passenger bookings updated cleanly."
          : `Trip transitioned to ${updated.status}.`
      );
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : `Failed to ${action} trip.`
      );
    } finally {
      mutationLockRef.current = false;
      setIsMutating(false);
    }
  };

  const safe = trip ? projectDriverTripForSafeDisplay(trip) : null;
  const mapStops = useMemo(
    () => (trip ? getActiveRouteStopsForMap(trip.stops) : []),
    [trip]
  );
  const sortedStops = useMemo(
    () =>
      trip
        ? [...trip.stops].sort((a, b) => a.sequence_order - b.sequence_order)
        : [],
    [trip]
  );

  useEffect(() => {
    if (!showCancelDialog) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isMutating) setShowCancelDialog(false);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [showCancelDialog, isMutating]);

  return (
    <div className="max-w-6xl mx-auto space-y-6 text-[#111312]">
      <Header
        title="Manage Published Ride"
        subtitle="Inspect anonymized passenger seat allocations, update permitted capacities, or execute trip lifecycle transitions."
        actionButton={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void refreshTrip()}
              disabled={refreshing}
              className="btn-secondary px-3.5 py-2 text-xs flex items-center gap-1.5"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
              />
              Refresh
            </button>
            <Link
              href="/driver"
              className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Driver Hub
            </Link>
          </div>
        }
      />

      {successMsg && (
        <div
          role="status"
          className="rounded-xl bg-[#ECF3F0] border border-[#14533C]/25 p-3.5 text-xs font-medium text-[#14533C] flex items-center gap-2"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded-xl bg-[#FEF3F2] border border-[#B42318]/25 p-3.5 text-xs font-medium text-[#B42318] flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {loading ? (
        <div className="surface-card p-10 text-center text-xs text-[#6E7571] animate-pulse">
          Loading published trip details...
        </div>
      ) : !trip || !safe ? (
        <div className="surface-card border-[#B42318]/25 p-8 text-center space-y-3">
          <AlertCircle className="h-8 w-8 text-[#B42318] mx-auto" />
          <h2 className="text-base font-semibold text-[#111312]">
            Published Trip Unavailable
          </h2>
          <p className="text-xs text-[#4B524E]">
            {errorMsg || "You do not have permission to view this published ride."}
          </p>
          <Link
            href="/driver"
            className="btn-primary px-4 py-2 text-xs inline-flex items-center gap-1.5"
          >
            Back to Driver Hub
          </Link>
        </div>
      ) : (
        <>
          <section className="surface-card p-6 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E2E4E0] pb-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-medium px-2.5 py-0.5 rounded bg-[#EFEFED] border border-[#E2E4E0] text-[#4B524E]">
                    {safe.id}
                  </span>
                  <CopyButton
                    value={safe.id}
                    label="Copy ID"
                    ariaLabel="Copy published trip ID"
                  />
                  <StatusPill status={safe.status} />
                  <span className="text-xs font-medium text-[#6E7571]">
                    {locations.length} Mumbai hubs available
                  </span>
                </div>
                <h2 className="text-xl font-semibold tracking-tight text-[#111312] mt-1.5">
                  {safe.originName} &rarr; {safe.destinationName}
                </h2>
                <p className="text-xs text-[#4B524E] flex items-center gap-1.5 mt-0.5">
                  <Clock className="h-3.5 w-3.5 text-[#6E7571]" />
                  Scheduled: {formatLocalDateTime(safe.scheduledDepartureAt)} &middot;{" "}
                  {safe.totalDistanceKm.toFixed(1)} km &middot; {safe.totalDurationMin}m
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {safe.status === "upcoming" && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void handleLifecycleAction("start")}
                    className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
                  >
                    <Play className="h-3.5 w-3.5" />
                    Start Trip
                  </button>
                )}
                {safe.status === "in_progress" && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => void handleLifecycleAction("complete")}
                    className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Complete Trip
                  </button>
                )}
                {canDriverEditOrCancelTrip(trip) && (
                  <button
                    type="button"
                    disabled={isMutating}
                    onClick={() => setShowCancelDialog(true)}
                    className="px-4 py-2 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] hover:bg-[#FEE4E2] border border-[#B42318]/25 flex items-center gap-1.5 transition-colors"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Cancel Trip
                  </button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center text-xs">
              <div className="surface-subtle p-3">
                <span className="text-[#6E7571] block">Booked / Capacity</span>
                <span className="text-base font-semibold text-[#111312]">
                  {safe.seatsBooked} / {safe.seatCapacity} seats
                </span>
              </div>
              <div className="p-3 rounded-lg bg-[#ECF3F0] border border-[#14533C]/25">
                <span className="text-[#14533C] font-medium block">
                  Available Seats
                </span>
                <span className="text-base font-semibold text-[#14533C]">
                  {safe.availableSeats} open
                </span>
              </div>
              <div className="surface-subtle p-3">
                <span className="text-[#6E7571] block">Vehicle</span>
                <span className="font-semibold text-[#111312] inline-flex items-center gap-1">
                  <Car className="h-3.5 w-3.5 text-[#14533C]" />
                  {safe.vehicle.makeModel}
                </span>
              </div>
              <div className="surface-subtle p-3">
                <span className="text-[#6E7571] block">Passenger Records</span>
                <span className="text-base font-semibold text-[#111312]">
                  {safe.participants.length}
                </span>
              </div>
            </div>
          </section>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <div className="lg:col-span-7 space-y-6">
              {mapStops.length >= 2 ? (
                <SchematicRouteMap
                  stops={mapStops}
                  distanceKm={safe.totalDistanceKm}
                  durationMin={safe.totalDurationMin}
                  liveLocation={sanitizeLiveLocationForMap(trackingState)}
                />
              ) : (
                <div className="surface-card p-8 text-center text-xs text-[#6E7571]">
                  No active corridor stops available for map rendering.
                </div>
              )}

              <DriverLiveTrackingPanel
                tripId={safe.id}
                tripStatus={safe.status}
                onTrackingStateChange={setTrackingState}
              />

              {/* Anonymized Passenger Bookings */}
              <section className="surface-card p-5 space-y-3">
                <h3 className="text-sm font-semibold text-[#111312] flex items-center gap-1.5 border-b border-[#E2E4E0] pb-2">
                  <Users className="h-4 w-4 text-[#14533C]" />
                  Passenger Seat Allocations ({safe.participants.length})
                </h3>
                {safe.participants.length === 0 ? (
                  <p className="text-xs text-[#6E7571]">
                    No passenger bookings confirmed on this trip yet.
                  </p>
                ) : (
                  <ul className="space-y-2 text-xs">
                    {safe.participants.map((p, idx) => (
                      <li
                        key={`${p.label}-${idx}`}
                        className="surface-subtle p-3 flex items-center justify-between gap-2"
                      >
                        <div>
                          <p className="font-semibold text-[#111312]">{p.label}</p>
                          <p className="text-xs text-[#4B524E]">
                            {p.pickupName} &rarr; {p.dropName} &middot;{" "}
                            {p.seatsAllocated} seat(s)
                          </p>
                        </div>
                        <StatusPill status={p.status} />
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>

            {/* Edit Permitted Trip Parameters & Stop Sequence */}
            <div className="lg:col-span-5 space-y-6">
              {canDriverEditOrCancelTrip(trip) && (
                <form
                  onSubmit={(e) => void handleSaveUpdates(e)}
                  className="surface-card p-5 space-y-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-2">
                    <h3 className="text-sm font-semibold text-[#111312]">
                      Update Permitted Trip Settings
                    </h3>
                    <span
                      className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                        canDriverModifyTripRouteOrTime(trip)
                          ? "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/25"
                          : "bg-[#FDF6EC] text-[#9A5B13] border-[#9A5B13]/25"
                      }`}
                    >
                      {canDriverModifyTripRouteOrTime(trip)
                        ? "Schedule Editable"
                        : "Route & Time Locked"}
                    </span>
                  </div>

                  {safe.seatsBooked > 0 && (
                    <p className="text-xs text-[#9A5B13] bg-[#FDF6EC] border border-[#9A5B13]/25 rounded-lg p-2.5">
                      Passenger seats are already booked ({safe.seatsBooked}).
                      Departure schedule and route hubs are locked; you may
                      still expand capacity or update notes.
                    </p>
                  )}

                  <div className="grid grid-cols-2 gap-3 text-xs">
                    <div>
                      <label className="font-semibold text-[#111312] block mb-1">
                        Departure Date
                      </label>
                      <input
                        type="date"
                        value={departureDate}
                        disabled={!canDriverModifyTripRouteOrTime(trip)}
                        onChange={(e) => setDepartureDate(e.target.value)}
                        className="input-editorial p-2 disabled:opacity-60"
                      />
                    </div>
                    <div>
                      <label className="font-semibold text-[#111312] block mb-1">
                        Departure Time
                      </label>
                      <input
                        type="time"
                        value={departureTime}
                        disabled={!canDriverModifyTripRouteOrTime(trip)}
                        onChange={(e) => setDepartureTime(e.target.value)}
                        className="input-editorial p-2 disabled:opacity-60"
                      />
                    </div>
                    <div>
                      <label className="font-semibold text-[#111312] block mb-1">
                        Seat Capacity ({safe.seatsBooked}–{safe.vehicle.passengerSeatCapacity})
                      </label>
                      <input
                        type="number"
                        min={Math.max(1, safe.seatsBooked)}
                        max={safe.vehicle.passengerSeatCapacity}
                        value={seatCapacity}
                        onChange={(e) =>
                          setSeatCapacity(Number(e.target.value) || 1)
                        }
                        className="input-editorial p-2"
                      />
                    </div>
                    <div>
                      <label className="font-semibold text-[#111312] block mb-1">
                        Luggage Units
                      </label>
                      <input
                        type="number"
                        min={0}
                        max={trip.vehicle.luggage_capacity}
                        value={luggageUnits}
                        onChange={(e) =>
                          setLuggageUnits(Number(e.target.value) || 0)
                        }
                        className="input-editorial p-2"
                      />
                    </div>
                  </div>

                  <label className="flex items-center gap-2 text-xs font-medium text-[#111312]">
                    <input
                      type="checkbox"
                      disabled={!safe.vehicle.wheelchairAccessible}
                      checked={accessibilityAvailable}
                      onChange={(e) =>
                        setAccessibilityAvailable(e.target.checked)
                      }
                      className="h-4 w-4 rounded accent-[#14533C]"
                    />
                    Wheelchair accessible
                  </label>

                  <div>
                    <label className="block text-xs font-semibold text-[#111312] mb-1">
                      Driver Notes
                    </label>
                    <input
                      type="text"
                      maxLength={255}
                      value={driverNotes}
                      onChange={(e) => setDriverNotes(e.target.value)}
                      className="input-editorial p-2 text-xs"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={isMutating}
                    className="w-full btn-primary py-2.5 text-xs disabled:opacity-60"
                  >
                    {isMutating ? "Saving..." : "Save Trip Updates"}
                  </button>
                </form>
              )}

              <section className="surface-card p-5 space-y-2.5">
                <h3 className="text-sm font-semibold text-[#111312] flex items-center gap-1.5 border-b border-[#E2E4E0] pb-2">
                  <MapPin className="h-4 w-4 text-[#14533C]" />
                  Stop Timeline ({sortedStops.length})
                </h3>
                {sortedStops.length === 0 ? (
                  <p className="text-xs text-[#6E7571]">No route stops recorded.</p>
                ) : (
                  <ul className="space-y-1.5 text-xs">
                    {sortedStops.map((st) => {
                      const isCancelled = st.status === "cancelled";
                      return (
                        <li
                          key={st.id}
                          className={`rounded-lg border px-3 py-2 flex items-center justify-between gap-2 ${
                            isCancelled
                              ? "bg-[#FEF3F2] border-[#B42318]/25 opacity-75"
                              : st.stop_type === "waypoint"
                              ? "bg-[#ECF3F0]/65 border-[#14533C]/20"
                              : "bg-[#F7F7F5] border-[#E2E4E0]"
                          }`}
                        >
                          <div>
                            <span
                              className={`font-semibold ${
                                isCancelled ? "line-through text-[#B42318]" : "text-[#111312]"
                              }`}
                            >
                              {st.sequence_order}. {st.location_name}
                            </span>
                            <span className="block text-[11px] text-[#6E7571] capitalize">
                              {st.stop_type === "waypoint"
                                ? "Driver corridor hub"
                                : `Passenger ${st.stop_type}`}
                              {st.estimated_arrival_at
                                ? ` · ETA ${formatLocalDateTime(st.estimated_arrival_at)}`
                                : ""}
                            </span>
                          </div>
                          <StatusPill status={st.status} />
                        </li>
                      );
                    })}
                  </ul>
                )}
              </section>
            </div>
          </div>
        </>
      )}

      {showCancelDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#111312]/45 p-4"
          onClick={() => {
            if (!isMutating) setShowCancelDialog(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="cancel-trip-detail-title"
            className="w-full max-w-md rounded-xl bg-white border border-[#E2E4E0] p-6 shadow-md space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <h2
              id="cancel-trip-detail-title"
              className="text-base font-semibold text-[#B42318]"
            >
              Cancel Published Trip?
            </h2>
            <p className="text-xs text-[#4B524E]">
              Active passenger bookings and open offers on this trip will be
              safely transitioned to cancelled while preserving history.
            </p>
            <input
              type="text"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              maxLength={255}
              className="input-editorial p-2.5 text-xs"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowCancelDialog(false)}
                disabled={isMutating}
                className="btn-secondary px-4 py-2 text-xs"
              >
                Keep Trip
              </button>
              <button
                type="button"
                disabled={isMutating}
                onClick={() => void handleLifecycleAction("cancel")}
                className="px-4 py-2 rounded-lg text-xs font-semibold text-white bg-[#B42318] hover:bg-[#911B12] disabled:opacity-60 transition-colors"
              >
                {isMutating ? "Cancelling..." : "Confirm Cancellation"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default function DriverTripManagePage() {
  return (
    <AuthGuard
      title="Sign In to Manage Published Ride"
      description="Published ride modifications and passenger allocations are restricted to the assigned driver."
    >
      <DriverTripManageContent />
    </AuthGuard>
  );
}
