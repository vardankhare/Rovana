"use client";

import React, { useState, useMemo } from "react";
import {
  DriverPrivateProfile,
  DriverTripPublishCreate,
  Location,
  StopPoint,
  VehicleOwner,
} from "@/types";
import { ApiError } from "@/services/api";
import {
  buildDriverPreviewStops,
  computeMultiLegCorridorPreview,
  getDefaultDepartureDateAndTime,
  validateDriverPublishTripForm,
} from "@/utils/normalizedUtils";
import {
  AlertCircle,
  CheckCircle2,
  MapPin,
  Clock,
  Calendar,
  Car,
  Users,
  Accessibility,
  ArrowRight,
  Info,
  Navigation,
} from "lucide-react";

interface PublishTripPanelProps {
  profile: DriverPrivateProfile | null;
  vehicles: VehicleOwner[];
  locations: Location[];
  onPublishTrip: (payload: DriverTripPublishCreate) => Promise<void>;
  renderRouteMap?: (preview: {
    stops: StopPoint[];
    distanceKm: number;
    durationMin: number;
  }) => React.ReactNode;
}

export const PublishTripPanel: React.FC<PublishTripPanelProps> = ({
  profile,
  vehicles,
  locations,
  onPublishTrip,
  renderRouteMap,
}) => {
  const defaultDT = useMemo(() => getDefaultDepartureDateAndTime(), []);
  const eligibleVehicles = useMemo(
    () => vehicles.filter((v) => v.is_eligible_for_trips),
    [vehicles]
  );

  const [vehicleId, setVehicleId] = useState(
    () => eligibleVehicles[0]?.id || ""
  );
  const [originId, setOriginId] = useState(
    () => locations[0]?.id || "csmt"
  );
  const [destinationId, setDestinationId] = useState(
    () => locations[1]?.id || "airport_t2"
  );
  const [waypointId, setWaypointId] = useState("");
  const [departureDate, setDepartureDate] = useState(defaultDT.date);
  const [departureTime, setDepartureTime] = useState(defaultDT.time);
  const [seatCapacity, setSeatCapacity] = useState(
    () => eligibleVehicles[0]?.passenger_seat_capacity || 3
  );
  const [luggageUnits, setLuggageUnits] = useState(
    () => eligibleVehicles[0]?.luggage_capacity ?? 2
  );
  const [accessibilityAvailable, setAccessibilityAvailable] = useState(
    () => eligibleVehicles[0]?.wheelchair_accessible ?? false
  );
  const [driverNotes, setDriverNotes] = useState("");

  const [isPublishing, setIsPublishing] = useState(false);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const selectedVehicle = useMemo(
    () =>
      eligibleVehicles.find((v) => v.id === vehicleId) ??
      eligibleVehicles[0] ??
      null,
    [eligibleVehicles, vehicleId]
  );

  const originLoc = useMemo(
    () => locations.find((l) => l.id === originId),
    [locations, originId]
  );
  const destLoc = useMemo(
    () => locations.find((l) => l.id === destinationId),
    [locations, destinationId]
  );
  const waypointLoc = useMemo(
    () => (waypointId ? locations.find((l) => l.id === waypointId) ?? null : null),
    [locations, waypointId]
  );
  const preview = useMemo(
    () =>
      originId !== destinationId
        ? computeMultiLegCorridorPreview(
            waypointLoc ? [originLoc, waypointLoc, destLoc] : [originLoc, destLoc]
          )
        : null,
    [originId, destinationId, originLoc, waypointLoc, destLoc]
  );
  const previewStops = useMemo(
    () => buildDriverPreviewStops(originLoc, destLoc, waypointLoc, departureTime || "Departure"),
    [originLoc, destLoc, waypointLoc, departureTime]
  );

  const canPublish =
    Boolean(profile?.can_publish_rides) && eligibleVehicles.length > 0;

  const handleVehicleSelect = (nextId: string) => {
    setVehicleId(nextId);
    const v = eligibleVehicles.find((item) => item.id === nextId);
    if (v) {
      setSeatCapacity(Math.min(seatCapacity, v.passenger_seat_capacity) || 1);
      setLuggageUnits(Math.min(luggageUnits, v.luggage_capacity));
      if (!v.wheelchair_accessible) setAccessibilityAvailable(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isPublishing || !canPublish || !selectedVehicle) return;

    setApiError(null);
    setSuccessMsg(null);

    const check = validateDriverPublishTripForm({
      vehicleId: selectedVehicle.id,
      originLocationId: originId,
      destinationLocationId: destinationId,
      waypointLocationIds: waypointId ? [waypointId] : [],
      departureDate,
      departureTime,
      seatCapacity,
      maxVehiclePassengerSeats: selectedVehicle.passenger_seat_capacity,
      luggageCapacityUnits: luggageUnits,
      maxVehicleLuggage: selectedVehicle.luggage_capacity,
      accessibilityAvailable,
      vehicleWheelchairAccessible: selectedVehicle.wheelchair_accessible,
    });

    if (!check.valid || !check.departureIso) {
      setValidationErrors(check.errors);
      return;
    }

    setValidationErrors([]);
    setIsPublishing(true);
    try {
      await onPublishTrip({
        vehicle_id: selectedVehicle.id,
        origin_location_id: originId,
        destination_location_id: destinationId,
        waypoint_location_ids: waypointId ? [waypointId] : [],
        scheduled_departure_at: check.departureIso,
        seat_capacity: seatCapacity,
        luggage_capacity_units: luggageUnits,
        accessibility_available: accessibilityAvailable,
        driver_notes: driverNotes.trim() || null,
      });
      setSuccessMsg(
        "Shared trip published! Compatible commuters can now discover and book seats through normalized matching."
      );
      setDriverNotes("");
    } catch (err) {
      setApiError(
        err instanceof ApiError
          ? err.message
          : "Unable to publish shared trip."
      );
    } finally {
      setIsPublishing(false);
    }
  };

  if (!canPublish) {
    return (
      <div className="surface-card border-[#9A5B13]/25 p-6 sm:p-8 space-y-3 text-[#111312]">
        <div className="flex items-start gap-3">
          <Info className="h-5 w-5 text-[#9A5B13] shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h2 className="text-base font-semibold text-[#111312]">
              Ride Publishing Locked Until Verification Complete
            </h2>
            <p className="text-xs text-[#4B524E]">
              Only approved, active drivers with at least one verified, active
              vehicle can publish shared trips.
            </p>
            <ul className="list-disc pl-5 text-xs text-[#4B524E] space-y-0.5 pt-1">
              <li>
                Driver approval:{" "}
                <strong>{profile ? profile.approval_state : "not onboarded"}</strong>
              </li>
              <li>
                Verified active vehicles:{" "}
                <strong>{eligibleVehicles.length}</strong> of{" "}
                <strong>{vehicles.length}</strong> registered
              </li>
            </ul>
          </div>
        </div>
      </div>
    );
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      noValidate
      className="surface-card p-6 space-y-5 text-[#111312]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3">
        <div>
          <h2 className="text-base font-semibold text-[#111312]">
            Publish a Shared Ride
          </h2>
          <p className="text-xs text-[#6E7571]">
            Configure corridor stops, departure schedule, seat capacity, and
            accessibility within verified vehicle limits.
          </p>
        </div>
        {preview && (
          <span className="text-xs font-semibold px-3 py-1 rounded-full bg-[#ECF3F0] text-[#14533C] border border-[#14533C]/25">
            Est. {preview.distanceKm} km &middot; ~{preview.estimatedDurationMin} min
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="md:col-span-2">
          <label
            htmlFor="pub-vehicle"
            className="block text-xs font-semibold text-[#111312] mb-1 flex items-center gap-1.5"
          >
            <Car className="h-3.5 w-3.5 text-[#14533C]" />
            Verified Active Vehicle *
          </label>
          <select
            id="pub-vehicle"
            value={selectedVehicle?.id || ""}
            onChange={(e) => handleVehicleSelect(e.target.value)}
            className="input-editorial p-2.5 text-xs sm:text-sm font-medium"
          >
            {eligibleVehicles.map((v) => (
              <option key={v.id} value={v.id}>
                {v.make_model} ({v.category}) &middot; {v.plate_number} &middot; Up to{" "}
                {v.passenger_seat_capacity} pax / {v.luggage_capacity} luggage
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor="pub-origin"
            className="block text-xs font-semibold text-[#111312] mb-1 flex items-center gap-1.5"
          >
            <MapPin className="h-3.5 w-3.5 text-[#14533C]" />
            Origin Hub *
          </label>
          <select
            id="pub-origin"
            value={originId}
            onChange={(e) => setOriginId(e.target.value)}
            className="input-editorial p-2.5 text-xs font-medium"
          >
            {locations.map((loc) => (
              <option key={loc.id} value={loc.id}>
                {loc.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor="pub-dest"
            className="block text-xs font-semibold text-[#111312] mb-1 flex items-center gap-1.5"
          >
            <MapPin className="h-3.5 w-3.5 text-[#14533C]" />
            Destination Hub *
          </label>
          <select
            id="pub-dest"
            value={destinationId}
            onChange={(e) => setDestinationId(e.target.value)}
            className="input-editorial p-2.5 text-xs font-medium"
          >
            {locations.map((loc) => (
              <option key={loc.id} value={loc.id}>
                {loc.name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label
            htmlFor="pub-waypoint"
            className="block text-xs font-semibold text-[#111312] mb-1"
          >
            Intermediate Corridor Waypoint (Optional)
          </label>
          <select
            id="pub-waypoint"
            value={waypointId}
            onChange={(e) => setWaypointId(e.target.value)}
            className="input-editorial p-2.5 text-xs font-medium"
          >
            <option value="">Direct corridor (no intermediate stop)</option>
            {locations
              .filter((loc) => loc.id !== originId && loc.id !== destinationId)
              .map((loc) => (
                <option key={loc.id} value={loc.id}>
                  Via {loc.name}
                </option>
              ))}
          </select>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label
              htmlFor="pub-date"
              className="block text-xs font-semibold text-[#111312] mb-1 flex items-center gap-1"
            >
              <Calendar className="h-3.5 w-3.5 text-[#14533C]" />
              Date *
            </label>
            <input
              id="pub-date"
              type="date"
              min={defaultDT.date}
              value={departureDate}
              onChange={(e) => setDepartureDate(e.target.value)}
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>
          <div>
            <label
              htmlFor="pub-time"
              className="block text-xs font-semibold text-[#111312] mb-1 flex items-center gap-1"
            >
              <Clock className="h-3.5 w-3.5 text-[#14533C]" />
              Time *
            </label>
            <input
              id="pub-time"
              type="time"
              value={departureTime}
              onChange={(e) => setDepartureTime(e.target.value)}
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="pub-seats"
            className="block text-xs font-semibold text-[#111312] mb-1 flex items-center gap-1.5"
          >
            <Users className="h-3.5 w-3.5 text-[#14533C]" />
            Seats Offered (max {selectedVehicle?.passenger_seat_capacity ?? 1})
          </label>
          <input
            id="pub-seats"
            type="number"
            min={1}
            max={selectedVehicle?.passenger_seat_capacity ?? 1}
            value={seatCapacity}
            onChange={(e) => setSeatCapacity(Number(e.target.value) || 1)}
            className="input-editorial p-2.5 text-xs font-medium"
          />
        </div>

        <div>
          <label
            htmlFor="pub-luggage"
            className="block text-xs font-semibold text-[#111312] mb-1"
          >
            Luggage Allowance Units (max {selectedVehicle?.luggage_capacity ?? 0})
          </label>
          <input
            id="pub-luggage"
            type="number"
            min={0}
            max={selectedVehicle?.luggage_capacity ?? 0}
            value={luggageUnits}
            onChange={(e) => setLuggageUnits(Number(e.target.value) || 0)}
            className="input-editorial p-2.5 text-xs font-medium"
          />
        </div>
      </div>

      <label
        className={`flex items-center gap-2 text-xs font-medium ${
          selectedVehicle?.wheelchair_accessible
            ? "text-[#111312] cursor-pointer"
            : "text-[#6E7571] cursor-not-allowed"
        }`}
      >
        <input
          type="checkbox"
          disabled={!selectedVehicle?.wheelchair_accessible}
          checked={accessibilityAvailable}
          onChange={(e) => setAccessibilityAvailable(e.target.checked)}
          className="h-4 w-4 rounded accent-[#14533C]"
        />
        <Accessibility className="h-4 w-4 text-[#14533C]" />
        {selectedVehicle?.wheelchair_accessible
          ? "Enable wheelchair accessibility for passengers on this trip"
          : "Selected vehicle does not support wheelchair accessibility"}
      </label>

      <div>
        <label
          htmlFor="pub-notes"
          className="block text-xs font-semibold text-[#111312] mb-1"
        >
          Corridor Notes (Optional)
        </label>
        <input
          id="pub-notes"
          type="text"
          maxLength={255}
          value={driverNotes}
          onChange={(e) => setDriverNotes(e.target.value)}
          placeholder="Via Sea Link & Western Express Highway"
          className="input-editorial p-2.5 text-xs"
        />
      </div>

      {/* Pre-Publish Corridor Stop Order & Optional Map Preview */}
      {originId === destinationId ? (
        <div
          role="status"
          className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13]"
        >
          Origin and destination hubs must be distinct to preview corridor stops and distance.
        </div>
      ) : previewStops.length >= 2 && preview ? (
        <div className="surface-subtle p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-[#111312] flex items-center gap-1.5">
              <Navigation className="h-3.5 w-3.5 text-[#14533C]" />
              Planned Stop Sequence ({previewStops.length} hubs &middot;{" "}
              {preview.legCount} leg{preview.legCount === 1 ? "" : "s"})
            </p>
            <span className="text-xs font-semibold text-[#14533C] bg-[#ECF3F0] px-2.5 py-0.5 rounded-full border border-[#14533C]/25">
              {preview.distanceKm} km &middot; ~{preview.estimatedDurationMin} min
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {previewStops.map((st, idx) => (
              <React.Fragment key={`${st.sequence_order}-${st.location_id}`}>
                <span
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border font-medium ${
                    st.stop_role === "waypoint"
                      ? "bg-[#ECF3F0] border-[#14533C]/25 text-[#14533C]"
                      : "bg-white border-[#E2E4E0] text-[#111312]"
                  }`}
                >
                  <span className="h-4 w-4 rounded-full bg-[#14533C] text-white text-[10px] font-semibold flex items-center justify-center">
                    {st.sequence_order}
                  </span>
                  <span>{st.location_name.split("(")[0].trim()}</span>
                  <span className="text-[11px] text-[#6E7571] capitalize">
                    ({st.stop_role})
                  </span>
                </span>
                {idx < previewStops.length - 1 && (
                  <ArrowRight className="h-3.5 w-3.5 text-[#6E7571]" />
                )}
              </React.Fragment>
            ))}
          </div>

          {renderRouteMap &&
            renderRouteMap({
              stops: previewStops,
              distanceKm: preview.distanceKm,
              durationMin: preview.estimatedDurationMin,
            })}
        </div>
      ) : null}

      {validationErrors.length > 0 && (
        <div
          role="alert"
          className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13] space-y-1"
        >
          {validationErrors.map((err) => (
            <p key={err} className="font-medium">
              {err}
            </p>
          ))}
        </div>
      )}

      {apiError && (
        <div
          role="alert"
          className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-3 text-xs font-medium text-[#B42318] flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{apiError}</span>
        </div>
      )}

      {successMsg && (
        <div
          role="status"
          className="rounded-lg bg-[#ECF3F0] border border-[#14533C]/25 p-3 text-xs font-medium text-[#14533C] flex items-center gap-2"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

      <button
        type="submit"
        disabled={isPublishing}
        className="w-full btn-primary py-3 text-sm flex items-center justify-center gap-2 disabled:opacity-60"
      >
        {isPublishing ? "Publishing Ride..." : "Publish Shared Ride"}
        <ArrowRight className="h-4 w-4" />
      </button>
    </form>
  );
};
