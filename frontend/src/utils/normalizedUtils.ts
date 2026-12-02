import type {
  AdminBookingOversightItem,
  AdminTripSummary,
  AdminUserItem,
  DriverTripDetail,
  Location,
  LocationSummary,
  NormalizedBookingDetail,
  NormalizedLuggageTier,
  NormalizedMatchOffer,
  NormalizedMatchOfferStatus,
  NormalizedRideRequest,
  PublicStopPreview,
  RouteDeviationStatus,
  SharedTripDetail,
  StopPoint,
  TripStopPublic,
  TripTrackingState,
  LiveLocationPoint,
  TrackingFreshnessStatus,
  TrackingWebSocketEvent,
  UserNotification,
} from "../types";

export interface LuggageTierOption {
  value: NormalizedLuggageTier;
  label: string;
  description: string;
}

export const LUGGAGE_TIER_OPTIONS: LuggageTierOption[] = [
  { value: "none", label: "No Bags", description: "Light hand carry only" },
  { value: "small", label: "Small Backpack", description: "Compact personal bag" },
  { value: "cabin", label: "Cabin Bag", description: "1 cabin trolley (standard)" },
  { value: "large", label: "Large Suitcase", description: "Full trunk space needed" },
];

export const VALID_LUGGAGE_TIERS: ReadonlySet<string> = new Set([
  "none",
  "small",
  "cabin",
  "large",
]);

interface ValidationErrorItem {
  msg?: unknown;
  loc?: unknown;
}

/**
 * Formats plain string, Pydantic v2 validation array, or fallback detail into a clean error string.
 */
export function formatApiErrorMessage(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail.trim()) {
    return detail.trim();
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const typed = item as ValidationErrorItem;
          const msg = typeof typed.msg === "string" ? typed.msg : "";
          const loc = Array.isArray(typed.loc)
            ? typed.loc
                .filter((part) => part !== "body")
                .map((part) => String(part))
                .join(".")
            : "";
          if (msg && loc) return `${loc}: ${msg}`;
          if (msg) return msg;
        }
        return "";
      })
      .filter(Boolean);
    if (messages.length > 0) {
      return messages.join("; ");
    }
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    const msg = (detail as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) {
      return msg.trim();
    }
  }
  return `HTTP Error ${status}`;
}

/**
 * Great-circle Haversine distance in kilometers.
 */
export function haversineKm(
  lat1: number,
  lng1: number,
  lat2: number,
  lng2: number
): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const R = 6371;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) *
      Math.cos(toRad(lat2)) *
      Math.sin(dLng / 2) *
      Math.sin(dLng / 2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return R * c;
}

export interface CorridorPreviewEstimate {
  distanceKm: number;
  estimatedDurationMin: number;
  estimatedSoloFareInr: number;
  estimatedPooledMinInr: number;
  estimatedPooledMaxInr: number;
}

function extractCoordinates(
  loc?: Location | LocationSummary | null
): { lat: number; lng: number } | null {
  if (!loc) return null;
  if ("lat" in loc && typeof loc.lat === "number" && typeof loc.lng === "number") {
    return { lat: loc.lat, lng: loc.lng };
  }
  if (
    "latitude" in loc &&
    typeof loc.latitude === "number" &&
    typeof loc.longitude === "number"
  ) {
    return { lat: loc.latitude, lng: loc.longitude };
  }
  return null;
}

/**
 * Computes an honest geometric pre-submit corridor preview from real hub coordinates.
 */
export function estimateCorridorPreview(
  pickup?: Location | LocationSummary | null,
  dropoff?: Location | LocationSummary | null
): CorridorPreviewEstimate | null {
  const p = extractCoordinates(pickup);
  const d = extractCoordinates(dropoff);
  if (!p || !d) return null;

  const directKm = haversineKm(p.lat, p.lng, d.lat, d.lng);
  if (!Number.isFinite(directKm) || directKm <= 0.05) {
    return null;
  }

  // Approximate urban road distance multiplier for Mumbai corridors
  const distanceKm = Number(Math.max(1.2, directKm * 1.28).toFixed(1));
  const estimatedDurationMin = Math.max(8, Math.round(distanceKm * 2.5));
  const estimatedSoloFareInr = Math.round(50 + distanceKm * 20);
  const estimatedPooledMinInr = Math.round(estimatedSoloFareInr * 0.56);
  const estimatedPooledMaxInr = Math.round(estimatedSoloFareInr * 0.66);

  return {
    distanceKm,
    estimatedDurationMin,
    estimatedSoloFareInr,
    estimatedPooledMinInr,
    estimatedPooledMaxInr,
  };
}

/**
 * Returns default local YYYY-MM-DD and HH:mm values ~30 minutes in the future.
 */
export function getDefaultDepartureDateAndTime(nowMs: number = Date.now()): {
  date: string;
  time: string;
} {
  const future = new Date(nowMs + 30 * 60 * 1000);
  const roundedMinutes = Math.ceil(future.getMinutes() / 15) * 15;
  future.setMinutes(roundedMinutes, 0, 0);

  const yyyy = future.getFullYear();
  const mm = String(future.getMonth() + 1).padStart(2, "0");
  const dd = String(future.getDate()).padStart(2, "0");
  const hh = String(future.getHours()).padStart(2, "0");
  const min = String(future.getMinutes()).padStart(2, "0");

  return {
    date: `${yyyy}-${mm}-${dd}`,
    time: `${hh}:${min}`,
  };
}

/**
 * Combines local date ("YYYY-MM-DD") and time ("HH:mm") strings into a UTC ISO-8601 timestamp.
 */
export function combineLocalDateAndTimeToUtcIso(
  dateStr: string,
  timeStr: string
): string | null {
  const dateMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr.trim());
  const timeMatch = /^(\d{2}):(\d{2})$/.exec(timeStr.trim());
  if (!dateMatch || !timeMatch) return null;

  const year = Number(dateMatch[1]);
  const month = Number(dateMatch[2]);
  const day = Number(dateMatch[3]);
  const hour = Number(timeMatch[1]);
  const minute = Number(timeMatch[2]);

  if (month < 1 || month > 12 || day < 1 || day > 31 || hour > 23 || minute > 59) {
    return null;
  }

  const localDate = new Date(year, month - 1, day, hour, minute, 0, 0);
  if (
    Number.isNaN(localDate.getTime()) ||
    localDate.getFullYear() !== year ||
    localDate.getMonth() !== month - 1 ||
    localDate.getDate() !== day
  ) {
    return null;
  }

  return localDate.toISOString();
}

export interface RideRequestValidationInput {
  pickupLocationId: string;
  dropLocationId: string;
  departureDate: string;
  departureTime: string;
  timeWindowMins: number;
  seatCount: number;
  maxDetourKm: number;
  luggageTier: string;
  nowMs?: number;
}

export interface RideRequestValidationResult {
  valid: boolean;
  errors: string[];
  departureIso?: string;
}

/**
 * Client-side pre-flight validation mirroring normalized backend ride-request rules.
 */
export function validateRideRequestForm(
  input: RideRequestValidationInput
): RideRequestValidationResult {
  const errors: string[] = [];
  const pickup = input.pickupLocationId.trim();
  const drop = input.dropLocationId.trim();

  if (!pickup) {
    errors.push("Please select a valid pickup hub.");
  }
  if (!drop) {
    errors.push("Please select a valid drop-off hub.");
  }
  if (pickup && drop && pickup.toLowerCase() === drop.toLowerCase()) {
    errors.push("Pickup and drop-off hubs must be different.");
  }

  const departureIso = combineLocalDateAndTimeToUtcIso(
    input.departureDate,
    input.departureTime
  );
  const nowMs = input.nowMs ?? Date.now();
  if (!departureIso) {
    errors.push("Please provide a valid departure date and time.");
  } else {
    const depMs = Date.parse(departureIso);
    // Allow minor clock drift inside backend's 5-minute grace window
    if (depMs < nowMs - 4 * 60 * 1000) {
      errors.push("Departure time cannot be in the past.");
    }
  }

  if (
    !Number.isInteger(input.seatCount) ||
    input.seatCount < 1 ||
    input.seatCount > 6
  ) {
    errors.push("Seat count must be between 1 and 6.");
  }

  if (
    !Number.isInteger(input.timeWindowMins) ||
    input.timeWindowMins < 5 ||
    input.timeWindowMins > 180
  ) {
    errors.push("Time flexibility must be between 5 and 180 minutes.");
  }

  if (
    !Number.isFinite(input.maxDetourKm) ||
    input.maxDetourKm < 0.5 ||
    input.maxDetourKm > 25.0
  ) {
    errors.push("Maximum detour must be between 0.5 km and 25.0 km.");
  }

  if (!VALID_LUGGAGE_TIERS.has(input.luggageTier)) {
    errors.push("Selected luggage tier is invalid.");
  }

  return {
    valid: errors.length === 0,
    errors,
    departureIso: departureIso ?? undefined,
  };
}

/**
 * Converts normalized `PublicStopPreview` items into `StopPoint` items for `SchematicRouteMap`.
 */
export function mapStopPreviewToMapPoint(
  stop: PublicStopPreview,
  index: number,
  total: number
): StopPoint {
  const isWaypoint = stop.stop_type === "waypoint";
  const stopType =
    stop.stop_type === "pickup" || stop.stop_type === "dropoff"
      ? stop.stop_type
      : index === total - 1
      ? "dropoff"
      : "pickup";
  const stopRole = isWaypoint
    ? "waypoint"
    : stop.stop_type === "pickup"
    ? "pickup"
    : stop.stop_type === "dropoff"
    ? "dropoff"
    : index === 0
    ? "origin"
    : index === total - 1
    ? "destination"
    : "waypoint";

  return {
    sequence_order: stop.sequence_order ?? index + 1,
    lat: stop.latitude,
    lng: stop.longitude,
    type: stopType,
    stop_role: stopRole,
    passenger_id: stop.is_requester
      ? "self"
      : isWaypoint
      ? `waypoint-${index + 1}`
      : `corider-${index + 1}`,
    passenger_name: stop.is_requester
      ? "You"
      : isWaypoint
      ? "Driver Route Hub"
      : "Co-rider",
    location_id: `stop-${stop.sequence_order ?? index + 1}`,
    location_name: stop.location_name,
    estimated_time: stop.estimated_time || "Corridor stop",
    is_user: Boolean(stop.is_requester),
  };
}

/**
 * Parses an ISO timestamp safely as UTC when timezone offset metadata was omitted
 * (such as naive UTC datetimes serialized from SQLite).
 */
export function parseUtcTimestampMs(isoString: string): number {
  const trimmed = isoString.trim();
  if (!trimmed) return NaN;
  const hasExplicitTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);
  const normalized =
    !hasExplicitTz && /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(trimmed)
      ? `${trimmed.replace(" ", "T")}Z`
      : trimmed;
  return Date.parse(normalized);
}

/**
 * Checks whether a persisted match offer has expired by status or timestamp.
 */
export function isOfferExpired(
  offer: Pick<NormalizedMatchOffer, "status" | "expires_at">,
  nowMs: number = Date.now()
): boolean {
  if (offer.status === "expired") return true;
  if (offer.status !== "pending") return false;
  const expiresMs = parseUtcTimestampMs(offer.expires_at);
  return Number.isFinite(expiresMs) && expiresMs <= nowMs;
}

/**
 * Returns effective display status accounting for pending offers whose expiry time has elapsed.
 */
export function getEffectiveOfferStatus(
  offer: Pick<NormalizedMatchOffer, "status" | "expires_at">,
  nowMs: number = Date.now()
): NormalizedMatchOfferStatus | string {
  if (isOfferExpired(offer, nowMs)) {
    return "expired";
  }
  return offer.status;
}

/**
 * Formats offer expiration timestamp into a human-friendly countdown string.
 */
export function formatOfferExpiry(
  expiresAtIso: string,
  nowMs: number = Date.now()
): string {
  const expiresMs = parseUtcTimestampMs(expiresAtIso);
  if (!Number.isFinite(expiresMs)) return "Expiry unavailable";

  const diffMs = expiresMs - nowMs;
  if (diffMs <= 0) return "Expired";

  const totalMins = Math.floor(diffMs / 60000);
  if (totalMins < 1) return "Expires in <1m";
  if (totalMins < 60) return `Expires in ${totalMins}m`;

  const hours = Math.floor(totalMins / 60);
  const mins = totalMins % 60;
  if (hours < 24) {
    return mins > 0 ? `Expires in ${hours}h ${mins}m` : `Expires in ${hours}h`;
  }

  const days = Math.floor(hours / 24);
  return `Expires in ${days}d`;
}

/**
 * Formats an ISO timestamp into readable local date and time for UI cards.
 */
export function formatLocalDateTime(isoString: string): string {
  const ms = parseUtcTimestampMs(isoString);
  if (!Number.isFinite(ms)) return isoString;
  return new Date(ms).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * Projects a MatchOffer strictly to public-safe display fields without PII.
 */
export function projectOfferForSafeDisplay(
  offer: NormalizedMatchOffer,
  nowMs: number = Date.now()
) {
  return {
    id: offer.id,
    requesterRequestId: offer.requester_request_id,
    offerType: offer.offer_type,
    effectiveStatus: getEffectiveOfferStatus(offer, nowMs),
    matchScore: offer.match_score,
    overlapPct: offer.overlap_pct,
    detourKm: offer.detour_km,
    distanceKm: offer.estimated_pooled_distance_km,
    durationMin: offer.estimated_pooled_duration_min,
    soloFareInr: offer.estimated_solo_fare_inr,
    pooledFareInr: offer.estimated_pooled_fare_inr,
    savingsInr: offer.estimated_savings_inr,
    totalFareInr: offer.estimated_total_fare_inr,
    corridorSummary: offer.corridor_summary ?? "Shared Mumbai corridor",
    vehicleSummary: offer.vehicle_summary ?? null,
    stopsCount: offer.stops_preview.length,
    expiryLabel: formatOfferExpiry(offer.expires_at, nowMs),
  };
}

/**
 * Checks whether a normalized ride request can execute matching.
 */
export function isRequestEligibleForMatching(
  request: Pick<NormalizedRideRequest, "status"> | null | undefined
): boolean {
  return request?.status === "active";
}

/* ================= PHASE 3B BOOKING & SHARED TRIP HELPERS ================= */

export type BookingLifecycleGroup =
  | "confirmed"
  | "active"
  | "completed"
  | "cancelled";

/**
 * Checks whether a match offer appears eligible for acceptance based on current UI state.
 * The backend always remains authoritative during acceptance.
 */
export function isOfferEligibleToAccept(
  offer: Pick<NormalizedMatchOffer, "status" | "expires_at"> | null | undefined,
  nowMs: number = Date.now()
): boolean {
  if (!offer) return false;
  return getEffectiveOfferStatus(offer, nowMs) === "pending";
}

/**
 * Checks whether a normalized booking is eligible for passenger cancellation.
 * Matches backend rules: booking in ('pending','confirmed') and parent trip in ('scheduled','upcoming').
 */
export function canCancelNormalizedBooking(
  booking:
    | {
        status: string;
        trip?: { status?: string } | null;
      }
    | null
    | undefined
): boolean {
  if (!booking) return false;
  const cancellableBookingStatus =
    booking.status === "pending" || booking.status === "confirmed";
  if (!cancellableBookingStatus) return false;

  const tripStatus = booking.trip?.status;
  return tripStatus === "scheduled" || tripStatus === "upcoming";
}

/**
 * Organizes bookings into primary UX lifecycle tabs.
 */
export function classifyBookingLifecycleGroup(
  booking: Pick<NormalizedBookingDetail, "status" | "trip">
): BookingLifecycleGroup {
  if (booking.status === "cancelled") return "cancelled";
  if (booking.status === "completed") return "completed";
  if (booking.status === "boarded" || booking.trip?.status === "in_progress") {
    return "active";
  }
  return "confirmed";
}

/**
 * Converts a normalized backend `TripStopPublic` into `StopPoint` for `SchematicRouteMap`.
 */
export function mapTripStopToMapPoint(
  stop: TripStopPublic,
  index: number,
  total: number
): StopPoint {
  const isWaypoint = stop.stop_type === "waypoint";
  const stopType =
    stop.stop_type === "pickup" || stop.stop_type === "dropoff"
      ? stop.stop_type
      : index === total - 1
      ? "dropoff"
      : "pickup";
  const stopRole = isWaypoint
    ? index === 0
      ? "origin"
      : index === total - 1
      ? "destination"
      : "waypoint"
    : stopType;

  const etaFormatted = stop.estimated_arrival_at
    ? formatLocalDateTime(stop.estimated_arrival_at)
    : stop.status === "cancelled"
    ? "Cancelled stop"
    : "Scheduled stop";

  return {
    sequence_order: stop.sequence_order ?? index + 1,
    lat: stop.latitude,
    lng: stop.longitude,
    type: stopType,
    stop_role: stopRole,
    passenger_id: stop.is_own_stop
      ? "self"
      : isWaypoint
      ? `waypoint-${index + 1}`
      : `passenger-${index + 1}`,
    passenger_name: stop.is_own_stop
      ? "You"
      : isWaypoint
      ? "Driver Route Hub"
      : "Co-passenger",
    location_id: stop.id || `trip-stop-${stop.sequence_order ?? index + 1}`,
    location_name: stop.location_name,
    estimated_time: etaFormatted,
    is_user: Boolean(stop.is_own_stop),
  };
}

/**
 * Filters out cancelled or invalid-coordinate stops, sorts chronologically,
 * deduplicates overlapping pins, and builds map points.
 */
export function getActiveRouteStopsForMap(stops: TripStopPublic[]): StopPoint[] {
  const active = [...stops]
    .filter((s) => s.status !== "cancelled" && isValidCoordinate(s.latitude, s.longitude))
    .sort((a, b) => a.sequence_order - b.sequence_order);

  return sanitizeRouteStops(
    active.map((stop, idx, arr) => mapTripStopToMapPoint(stop, idx, arr.length))
  );
}

/**
 * Sanitizes and bounds passenger cancellation reasons to match backend `BookingCancelRequest`.
 */
export function formatCancellationReason(reason: string): string {
  const cleaned = reason.trim();
  if (!cleaned) return "Change of travel plans";
  return cleaned.slice(0, 255);
}

/**
 * Strictly projects normalized booking response to public-safe display fields.
 */
export function projectBookingForSafeDisplay(booking: NormalizedBookingDetail) {
  return {
    id: booking.id,
    tripId: booking.trip_id,
    rideRequestId: booking.ride_request_id ?? null,
    matchOfferId: booking.match_offer_id ?? null,
    status: booking.status,
    lifecycleGroup: classifyBookingLifecycleGroup(booking),
    seatsAllocated: booking.seats_allocated,
    soloFareInr: booking.solo_fare_inr,
    pooledFareInr: booking.pooled_fare_inr,
    savingsAmountInr: booking.savings_amount_inr,
    savingsPct: booking.savings_pct,
    cancellationReason: booking.cancellation_reason ?? null,
    cancelledAt: booking.cancelled_at ?? null,
    completedAt: booking.completed_at ?? null,
    canCancel: canCancelNormalizedBooking(booking),
    tripStatus: booking.trip.status,
    scheduledDepartureAt: booking.trip.scheduled_departure_at,
    estimatedArrivalAt: booking.trip.estimated_arrival_at ?? null,
    originName: booking.trip.origin_name ?? "Origin Hub",
    destinationName: booking.trip.destination_name ?? "Destination Hub",
    seatCapacity: booking.trip.seat_capacity,
    seatsBooked: booking.trip.seats_booked,
    availableSeats: booking.trip.available_seats,
    totalDistanceKm: booking.trip.total_distance_km,
    totalDurationMin: booking.trip.total_duration_min,
    totalPooledFareInr: booking.trip.total_pooled_fare_inr,
    vehicleSummary: booking.trip.vehicle
      ? {
          category: booking.trip.vehicle.category,
          makeModel: booking.trip.vehicle.make_model,
          color: booking.trip.vehicle.color ?? null,
          fuelType: booking.trip.vehicle.fuel_type,
          wheelchairAccessible: booking.trip.vehicle.wheelchair_accessible,
        }
      : null,
    driverSummary: booking.trip.driver
      ? {
          displayName: booking.trip.driver.display_name,
          rating: booking.trip.driver.rating,
          totalTrips: booking.trip.driver.total_trips,
        }
      : null,
  };
}

/**
 * Strictly projects normalized shared trip detail response to public-safe display fields.
 */
export function projectSharedTripForSafeDisplay(trip: SharedTripDetail) {
  return {
    id: trip.id,
    status: trip.status,
    scheduledDepartureAt: trip.scheduled_departure_at,
    estimatedArrivalAt: trip.estimated_arrival_at ?? null,
    startedAt: trip.started_at ?? null,
    completedAt: trip.completed_at ?? null,
    cancelledAt: trip.cancelled_at ?? null,
    cancellationReason: trip.cancellation_reason ?? null,
    originName: trip.origin_name ?? "Origin Hub",
    destinationName: trip.destination_name ?? "Destination Hub",
    seatCapacity: trip.seat_capacity,
    seatsBooked: trip.seats_booked,
    availableSeats: trip.available_seats,
    totalDistanceKm: trip.total_distance_km,
    totalDurationMin: trip.total_duration_min,
    totalPooledFareInr: trip.total_pooled_fare_inr,
    vehicle: {
      category: trip.vehicle.category,
      makeModel: trip.vehicle.make_model,
      color: trip.vehicle.color ?? null,
      fuelType: trip.vehicle.fuel_type,
      passengerSeatCapacity: trip.vehicle.passenger_seat_capacity,
      luggageCapacity: trip.vehicle.luggage_capacity,
      wheelchairAccessible: trip.vehicle.wheelchair_accessible,
    },
    driver: {
      displayName: trip.driver.display_name,
      rating: trip.driver.rating,
      totalTrips: trip.driver.total_trips,
    },
    participants: trip.passengers.map((p) => ({
      label: p.label,
      seatsAllocated: p.seats_allocated,
      status: p.status,
      pickupName: p.pickup_name ?? "Pickup Hub",
      dropName: p.drop_name ?? "Drop-off Hub",
      isSelf: Boolean(p.is_self),
    })),
  };
}

/* ================= PHASE 3C DRIVER ONBOARDING, FLEET & TRIP PUBLISHING HELPERS ================= */

const LICENSE_PATTERN = /^[A-Za-z0-9][A-Za-z0-9\-\s/]{3,38}[A-Za-z0-9]$/;
const PLATE_PATTERN = /^[A-Za-z0-9][A-Za-z0-9\-\s]{2,38}[A-Za-z0-9]$/;

export interface DriverProfileFormValidationInput {
  licenseNumber: string;
  licenseExpiryDate?: string;
  experienceYears: number;
  homeCity: string;
  nowMs?: number;
}

export function validateDriverProfileForm(
  input: DriverProfileFormValidationInput
): { valid: boolean; errors: string[]; normalizedLicense: string; expiryIso?: string | null } {
  const errors: string[] = [];
  const normalizedLicense = input.licenseNumber.trim().replace(/\s+/g, " ").toUpperCase();
  if (!LICENSE_PATTERN.test(normalizedLicense)) {
    errors.push("Driver license number must be 5-40 alphanumeric/hyphen characters.");
  }

  let expiryIso: string | null = null;
  if (input.licenseExpiryDate && input.licenseExpiryDate.trim()) {
    const parsed = combineLocalDateAndTimeToUtcIso(input.licenseExpiryDate.trim(), "23:59");
    const nowMs = input.nowMs ?? Date.now();
    if (!parsed || Date.parse(parsed) <= nowMs) {
      errors.push("License expiry date must be in the future.");
    } else {
      expiryIso = parsed;
    }
  }

  if (!Number.isInteger(input.experienceYears) || input.experienceYears < 0 || input.experienceYears > 80) {
    errors.push("Driving experience must be between 0 and 80 years.");
  }
  if (input.homeCity.trim().length < 2) {
    errors.push("Home city must be at least 2 characters.");
  }

  return {
    valid: errors.length === 0,
    errors,
    normalizedLicense,
    expiryIso,
  };
}

export interface VehicleFormValidationInput {
  category: string;
  makeModel: string;
  plateNumber: string;
  fuelType: string;
  totalSeatCapacity: number;
  passengerSeatCapacity: number;
  luggageCapacity: number;
}

export function validateVehicleForm(
  input: VehicleFormValidationInput
): { valid: boolean; errors: string[]; normalizedPlate: string } {
  const errors: string[] = [];
  if (!["Mini", "Sedan", "SUV", "EV"].includes(input.category)) {
    errors.push("Vehicle category must be Mini, Sedan, SUV, or EV.");
  }
  if (input.makeModel.trim().length < 2) {
    errors.push("Make and model must be at least 2 characters.");
  }
  const normalizedPlate = input.plateNumber.trim().replace(/\s+/g, " ").toUpperCase();
  if (!PLATE_PATTERN.test(normalizedPlate)) {
    errors.push("Vehicle plate number must be 4-40 alphanumeric/hyphen characters.");
  }
  if (input.fuelType.trim().length < 2) {
    errors.push("Fuel type must be specified.");
  }
  if (!Number.isInteger(input.totalSeatCapacity) || input.totalSeatCapacity < 2 || input.totalSeatCapacity > 9) {
    errors.push("Total vehicle seat capacity must be between 2 and 9.");
  }
  if (!Number.isInteger(input.passengerSeatCapacity) || input.passengerSeatCapacity < 1 || input.passengerSeatCapacity >= input.totalSeatCapacity) {
    errors.push("Passenger seat capacity must be at least 1 and strictly less than total seats (driver seat excluded).");
  }
  if (!Number.isInteger(input.luggageCapacity) || input.luggageCapacity < 0 || input.luggageCapacity > 10) {
    errors.push("Luggage capacity must be between 0 and 10 units.");
  }

  return {
    valid: errors.length === 0,
    errors,
    normalizedPlate,
  };
}

export interface PublishTripValidationInput {
  vehicleId: string;
  originLocationId: string;
  destinationLocationId: string;
  waypointLocationIds: string[];
  departureDate: string;
  departureTime: string;
  seatCapacity: number;
  maxVehiclePassengerSeats: number;
  luggageCapacityUnits: number;
  maxVehicleLuggage: number;
  accessibilityAvailable: boolean;
  vehicleWheelchairAccessible: boolean;
  nowMs?: number;
}

export function validateDriverPublishTripForm(
  input: PublishTripValidationInput
): { valid: boolean; errors: string[]; departureIso?: string } {
  const errors: string[] = [];
  if (!input.vehicleId.trim()) {
    errors.push("Please select an approved, active vehicle.");
  }
  const orig = input.originLocationId.trim();
  const dest = input.destinationLocationId.trim();
  if (!orig || !dest) {
    errors.push("Origin and destination hubs are required.");
  } else if (orig.toLowerCase() === dest.toLowerCase()) {
    errors.push("Origin and destination hubs must be distinct.");
  }

  const seenWp = new Set<string>();
  for (const rawWp of input.waypointLocationIds) {
    const wp = rawWp.trim();
    if (!wp) continue;
    const low = wp.toLowerCase();
    if (low === orig.toLowerCase() || low === dest.toLowerCase()) {
      errors.push("Waypoints cannot duplicate origin or destination hubs.");
      break;
    }
    if (seenWp.has(low)) {
      errors.push("Intermediate waypoints must be distinct.");
      break;
    }
    seenWp.add(low);
  }

  const departureIso = combineLocalDateAndTimeToUtcIso(
    input.departureDate,
    input.departureTime
  );
  const nowMs = input.nowMs ?? Date.now();
  if (!departureIso || Date.parse(departureIso) < nowMs - 4 * 60 * 1000) {
    errors.push("Scheduled departure time must be in the future.");
  }

  if (
    !Number.isInteger(input.seatCapacity) ||
    input.seatCapacity < 1 ||
    input.seatCapacity > input.maxVehiclePassengerSeats
  ) {
    errors.push(
      `Published passenger seats must be between 1 and vehicle capacity (${input.maxVehiclePassengerSeats}).`
    );
  }

  if (
    !Number.isInteger(input.luggageCapacityUnits) ||
    input.luggageCapacityUnits < 0 ||
    input.luggageCapacityUnits > input.maxVehicleLuggage
  ) {
    errors.push(
      `Luggage allowance must be between 0 and vehicle limit (${input.maxVehicleLuggage}).`
    );
  }

  if (input.accessibilityAvailable && !input.vehicleWheelchairAccessible) {
    errors.push("Wheelchair accessibility cannot be enabled for a non-accessible vehicle.");
  }

  return {
    valid: errors.length === 0,
    errors,
    departureIso: departureIso ?? undefined,
  };
}

export function canDriverEditOrCancelTrip(
  trip: Pick<DriverTripDetail, "status"> | null | undefined
): boolean {
  return trip?.status === "scheduled" || trip?.status === "upcoming";
}

export function canDriverModifyTripRouteOrTime(
  trip: Pick<DriverTripDetail, "status" | "seats_booked"> | null | undefined
): boolean {
  return Boolean(trip && canDriverEditOrCancelTrip(trip) && trip.seats_booked === 0);
}

export function projectDriverTripForSafeDisplay(trip: DriverTripDetail) {
  return {
    id: trip.id,
    vehicleId: trip.vehicle_id,
    status: trip.status,
    originName: trip.origin_name ?? trip.origin_location_id ?? "Origin Hub",
    destinationName:
      trip.destination_name ?? trip.destination_location_id ?? "Destination Hub",
    scheduledDepartureAt: trip.scheduled_departure_at,
    estimatedArrivalAt: trip.estimated_arrival_at ?? null,
    seatCapacity: trip.seat_capacity,
    seatsBooked: trip.seats_booked,
    availableSeats: trip.available_seats,
    luggageCapacityUnits:
      trip.luggage_capacity_units ?? trip.vehicle.luggage_capacity,
    accessibilityAvailable:
      trip.accessibility_available ?? trip.vehicle.wheelchair_accessible,
    driverNotes: trip.driver_notes ?? null,
    totalDistanceKm: trip.total_distance_km,
    totalDurationMin: trip.total_duration_min,
    cancellationReason: trip.cancellation_reason ?? null,
    vehicle: {
      category: trip.vehicle.category,
      makeModel: trip.vehicle.make_model,
      passengerSeatCapacity: trip.vehicle.passenger_seat_capacity,
      wheelchairAccessible: trip.vehicle.wheelchair_accessible,
    },
    participants: trip.passengers.map((p) => ({
      label: p.label,
      seatsAllocated: p.seats_allocated,
      status: p.status,
      pickupName: p.pickup_name ?? "Pickup Hub",
      dropName: p.drop_name ?? "Drop-off Hub",
    })),
  };
}

/* ================= PHASE 4A ADMIN HELPERS & PROJECTIONS ================= */

export function canAdminCancelTrip(
  trip: Pick<AdminTripSummary, "status"> | null | undefined
): boolean {
  return trip?.status === "scheduled" || trip?.status === "upcoming";
}

export function validateAdminReason(
  reason: string
): { valid: boolean; cleaned: string; error: string | null } {
  const cleaned = reason.trim();
  if (cleaned.length < 3) {
    return {
      valid: false,
      cleaned,
      error: "Please enter a clear reason (at least 3 characters).",
    };
  }
  if (cleaned.length > 255) {
    return {
      valid: false,
      cleaned: cleaned.slice(0, 255),
      error: "Reason must not exceed 255 characters.",
    };
  }
  return { valid: true, cleaned, error: null };
}

export function validateAdminSearchInput(
  query: string
): { valid: boolean; cleaned: string; error: string | null } {
  const cleaned = query.trim();
  if (cleaned.length > 80) {
    return {
      valid: false,
      cleaned,
      error: "Search query must not exceed 80 characters.",
    };
  }
  return { valid: true, cleaned, error: null };
}

export function projectAdminUserForSafeDisplay(user: AdminUserItem) {
  return {
    id: user.id,
    fullName: user.full_name,
    emailMasked: user.email_masked,
    role: user.role,
    isVerified: Boolean(user.is_verified),
    isActive: Boolean(user.is_active),
    accountStatus: user.account_status,
    suspendedAt: user.suspended_at ?? null,
    suspensionReason: user.suspension_reason ?? null,
    createdAt: user.created_at ?? null,
    rideRequestsCount: user.ride_requests_count,
    bookingsCount: user.bookings_count,
    driverProfile: user.driver_profile
      ? {
          id: user.driver_profile.id,
          status: user.driver_profile.status,
          verificationStatus: user.driver_profile.verification_status,
          approvalState: user.driver_profile.approval_state,
          rating: user.driver_profile.rating,
          totalTrips: user.driver_profile.total_trips,
          vehiclesCount: user.driver_profile.vehicles_count,
        }
      : null,
  };
}

export function projectAdminTripForSafeDisplay(trip: AdminTripSummary) {
  return {
    id: trip.id,
    status: trip.status,
    scheduledDepartureAt: trip.scheduled_departure_at,
    estimatedArrivalAt: trip.estimated_arrival_at ?? null,
    cancelledAt: trip.cancelled_at ?? null,
    cancellationReason: trip.cancellation_reason ?? null,
    originName: trip.origin_name ?? "Origin Hub",
    destinationName: trip.destination_name ?? "Destination Hub",
    isDriverPublished: Boolean(trip.is_driver_published),
    seatCapacity: trip.seat_capacity,
    seatsBooked: trip.seats_booked,
    availableSeats: trip.available_seats,
    occupancyPct: trip.occupancy_pct,
    totalDistanceKm: trip.total_distance_km,
    totalDurationMin: trip.total_duration_min,
    totalPooledFareInr: trip.total_pooled_fare_inr,
    driverSummary: {
      id: trip.driver_summary.id,
      displayName: trip.driver_summary.display_name,
      approvalState: trip.driver_summary.approval_state,
      verificationStatus: trip.driver_summary.verification_status,
      rating: trip.driver_summary.rating,
    },
    vehicleSummary: {
      id: trip.vehicle_summary.id,
      category: trip.vehicle_summary.category,
      makeModel: trip.vehicle_summary.make_model,
      status: trip.vehicle_summary.status,
      verificationStatus: trip.vehicle_summary.verification_status,
    },
    bookingsSummary: { ...trip.bookings_summary },
  };
}

export function projectAdminBookingForSafeDisplay(
  booking: AdminBookingOversightItem
) {
  return {
    id: booking.id,
    tripId: booking.trip_id,
    tripStatus: booking.trip_status,
    tripDepartureAt: booking.trip_scheduled_departure_at,
    originName: booking.origin_name ?? booking.pickup_name ?? "Pickup Hub",
    destinationName:
      booking.destination_name ?? booking.drop_name ?? "Drop-off Hub",
    passengerLabel: booking.passenger_label,
    status: booking.status,
    seatsAllocated: booking.seats_allocated,
    tripSeatsBooked: booking.trip_seats_booked,
    tripSeatCapacity: booking.trip_seat_capacity,
    soloFareInr: booking.solo_fare_inr,
    pooledFareInr: booking.pooled_fare_inr,
    savingsAmountInr: booking.savings_amount_inr,
    cancellationReason: booking.cancellation_reason ?? null,
  };
}

// ==========================================
// Phase 4B: Persistent Notification Helpers
// ==========================================

const SAFE_NOTIFICATION_ENTITY_ID_RE = /^[A-Za-z0-9_\-:]{1,64}$/;
const NOTIFICATION_TEXT_URL_RE = /\bhttps?:\/\/[^\s"'<>]+/gi;
const NOTIFICATION_EMAIL_RE = /\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g;
const NOTIFICATION_PHONE_RE = /(?:\+91[\s-]?)?[6-9]\d{9}\b/g;
const NOTIFICATION_PLATE_RE = /\b[A-Z]{2}[-\s]?\d{2}[-\s]?[A-Z]{1,3}[-\s]?\d{4}\b/gi;

export function isSafeNotificationEntityId(value?: string | null): value is string {
  return typeof value === "string" && SAFE_NOTIFICATION_ENTITY_ID_RE.test(value.trim());
}

export function sanitizeNotificationDisplayText(value?: string | null, maxLen = 280): string {
  if (typeof value !== "string") return "";
  const cleaned = value
    .replace(NOTIFICATION_TEXT_URL_RE, "[link removed]")
    .replace(NOTIFICATION_EMAIL_RE, "[redacted]")
    .replace(NOTIFICATION_PHONE_RE, "[redacted]")
    .replace(NOTIFICATION_PLATE_RE, "[redacted]")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.length > maxLen ? `${cleaned.slice(0, maxLen - 3)}...` : cleaned;
}

/**
 * Strictly maps notification entity metadata to allowlisted internal Next.js routes.
 * Ignores arbitrary URLs/metadata fields and gates /admin links strictly to admins.
 */
export function resolveNotificationHref(
  notification: Pick<
    UserNotification,
    "related_entity_type" | "related_entity_id" | "event_key" | "category"
  >,
  userRole?: string | null
): string | null {
  const role = typeof userRole === "string" ? userRole.trim().toLowerCase() : "commuter";
  const entityType =
    typeof notification.related_entity_type === "string"
      ? notification.related_entity_type.trim().toLowerCase()
      : "";
  const entityId =
    typeof notification.related_entity_id === "string"
      ? notification.related_entity_id.trim()
      : "";
  const eventKey =
    typeof notification.event_key === "string"
      ? notification.event_key.trim().toLowerCase()
      : "";

  switch (entityType) {
    case "match_offer":
    case "ride_request":
      return "/matches";
    case "booking":
      return isSafeNotificationEntityId(entityId)
        ? `/bookings/${encodeURIComponent(entityId)}`
        : "/trips";
    case "shared_trip":
      return isSafeNotificationEntityId(entityId)
        ? `/shared-trips/${encodeURIComponent(entityId)}`
        : "/trips";
    case "driver_trip":
      return isSafeNotificationEntityId(entityId)
        ? `/driver/trips/${encodeURIComponent(entityId)}`
        : "/driver";
    case "driver_profile":
    case "vehicle":
      if (eventKey.startsWith("admin_")) {
        return role === "admin" ? "/admin" : null;
      }
      return "/driver";
    case "admin_fleet":
      return role === "admin" ? "/admin" : null;
    case "account":
      return role === "admin" ? "/admin" : role === "driver" ? "/driver" : "/";
    default:
      return null;
  }
}

export function getNotificationCategoryLabel(category?: string | null): string {
  switch ((category || "").toLowerCase()) {
    case "match":
      return "Match";
    case "booking":
      return "Booking";
    case "trip":
      return "Trip";
    case "driver_fleet":
      return "Driver & Fleet";
    case "admin_ops":
      return "Admin";
    case "account":
      return "Account";
    default:
      return "Update";
  }
}

export function formatNotificationRelativeTime(isoString?: string | null): string {
  if (!isoString) return "Just now";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "Recently";
  const diffSeconds = Math.floor((Date.now() - parsed.getTime()) / 1000);
  if (diffSeconds < 60) return "Just now";
  const diffMinutes = Math.floor(diffSeconds / 60);
  if (diffMinutes < 60) return `${diffMinutes}m ago`;
  const diffHours = Math.floor(diffMinutes / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 7) return `${diffDays}d ago`;
  return parsed.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export interface SafeNotificationView {
  id: string;
  category: string;
  categoryLabel: string;
  eventKey: string;
  title: string;
  message: string;
  href: string | null;
  isRead: boolean;
  createdAt: string;
  createdAtLabel: string;
}

export function projectNotificationForSafeDisplay(
  notification: UserNotification,
  userRole?: string | null
): SafeNotificationView {
  return {
    id: notification.id,
    category: notification.category,
    categoryLabel: getNotificationCategoryLabel(notification.category),
    eventKey: notification.event_key,
    title: sanitizeNotificationDisplayText(notification.title, 120) || "Notification",
    message: sanitizeNotificationDisplayText(notification.message, 320),
    href: resolveNotificationHref(notification, userRole),
    isRead: Boolean(notification.is_read),
    createdAt: notification.created_at,
    createdAtLabel: formatNotificationRelativeTime(notification.created_at),
  };
}

// ==========================================
// Phase 4C: Map Coordinate Validation, Caching Keys & Corridor Utilities
// ==========================================

/**
 * Validates that latitude and longitude are finite real-world coordinates
 * within [-90, 90] and [-180, 180], excluding Null Island (0, 0).
 */
export function isValidCoordinate(lat: unknown, lng: unknown): boolean {
  if (typeof lat !== "number" || typeof lng !== "number") return false;
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return false;
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return false;
  if (Math.abs(lat) < 1e-7 && Math.abs(lng) < 1e-7) return false;
  return true;
}

/**
 * Filters invalid coordinates, sorts stops chronologically by sequence_order,
 * and deduplicates redundant markers without altering valid stops.
 */
export function sanitizeRouteStops(stops: StopPoint[]): StopPoint[] {
  if (!Array.isArray(stops) || stops.length === 0) return [];

  const valid = stops
    .map((stop, idx) => ({ stop, origIndex: idx }))
    .filter(({ stop }) => Boolean(stop) && isValidCoordinate(stop.lat, stop.lng));

  valid.sort((a, b) => {
    const seqA = Number.isFinite(a.stop.sequence_order)
      ? a.stop.sequence_order
      : a.origIndex + 1;
    const seqB = Number.isFinite(b.stop.sequence_order)
      ? b.stop.sequence_order
      : b.origIndex + 1;
    if (seqA !== seqB) return seqA - seqB;
    return a.origIndex - b.origIndex;
  });

  const deduped: StopPoint[] = [];
  const seenKeys = new Set<string>();

  for (let i = 0; i < valid.length; i += 1) {
    const s = valid[i].stop;
    const coordKey = `${s.lat.toFixed(5)},${s.lng.toFixed(5)}`;
    const exactKey = `${s.sequence_order}:${coordKey}:${s.type}:${s.passenger_id || ""}`;
    if (seenKeys.has(exactKey)) continue;

    const prev = deduped[deduped.length - 1];
    if (
      prev &&
      prev.lat.toFixed(5) === s.lat.toFixed(5) &&
      prev.lng.toFixed(5) === s.lng.toFixed(5) &&
      prev.type === s.type &&
      prev.passenger_id === s.passenger_id
    ) {
      continue;
    }

    seenKeys.add(exactKey);
    deduped.push({
      ...s,
      sequence_order: Number.isFinite(s.sequence_order) ? s.sequence_order : i + 1,
    });
  }

  return deduped;
}

/**
 * Builds a stable OSRM coordinate signature key rounded to 5 decimal places.
 */
export function buildOsrmRouteCacheKey(
  stops: Array<Pick<StopPoint, "lat" | "lng">>
): string {
  const valid = stops.filter((s) => isValidCoordinate(s.lat, s.lng));
  if (valid.length < 2) return "";
  return valid
    .map((s) => `${s.lng.toFixed(5)},${s.lat.toFixed(5)}`)
    .join(";");
}

/**
 * Constructs an honest straight-segment fallback corridor directly connecting real
 * stop coordinates (zero synthetic curved detours).
 */
export function buildDirectCorridorPath(
  stops: Array<Pick<StopPoint, "lat" | "lng">>
): [number, number][] {
  const valid = stops.filter((s) => isValidCoordinate(s.lat, s.lng));
  if (valid.length === 0) return [];
  if (valid.length === 1) return [[valid[0].lat, valid[0].lng]];

  const points: [number, number][] = [];
  const segmentSteps = 8;
  for (let i = 0; i < valid.length - 1; i += 1) {
    const a = valid[i];
    const b = valid[i + 1];
    const startStep = i === 0 ? 0 : 1;
    for (let step = startStep; step <= segmentSteps; step += 1) {
      const t = step / segmentSteps;
      points.push([a.lat + (b.lat - a.lat) * t, a.lng + (b.lng - a.lng) * t]);
    }
  }
  return points;
}

/**
 * Computes multi-leg Haversine road corridor estimate across ordered hubs
 * (e.g., Origin -> Waypoint -> Destination) without inventing intermediate coordinates.
 */
export function computeMultiLegCorridorPreview(
  hubs: Array<Location | LocationSummary | null | undefined>
): { distanceKm: number; estimatedDurationMin: number; legCount: number } | null {
  const validCoords = hubs
    .map((h) => extractCoordinates(h))
    .filter((c): c is { lat: number; lng: number } =>
      Boolean(c && isValidCoordinate(c.lat, c.lng))
    );

  if (validCoords.length < 2) return null;

  let totalDirectKm = 0;
  let legs = 0;
  for (let i = 0; i < validCoords.length - 1; i += 1) {
    const a = validCoords[i];
    const b = validCoords[i + 1];
    const legKm = haversineKm(a.lat, a.lng, b.lat, b.lng);
    if (Number.isFinite(legKm) && legKm > 0.05) {
      totalDirectKm += legKm;
      legs += 1;
    }
  }

  if (legs === 0) return null;
  const distanceKm = Number(Math.max(1.2, totalDirectKm * 1.28).toFixed(1));
  const estimatedDurationMin = Math.max(8, Math.round(distanceKm * 2.5));
  return { distanceKm, estimatedDurationMin, legCount: legs };
}

/**
 * Builds honest pre-publish corridor stops for driver ride publishing preview.
 */
export function buildDriverPreviewStops(
  origin?: Location | null,
  destination?: Location | null,
  waypoint?: Location | null,
  departureLabel = "Departure"
): StopPoint[] {
  if (
    !origin ||
    !destination ||
    origin.id === destination.id ||
    !isValidCoordinate(origin.lat, origin.lng) ||
    !isValidCoordinate(destination.lat, destination.lng)
  ) {
    return [];
  }

  const hasValidWaypoint =
    Boolean(waypoint) &&
    waypoint!.id !== origin.id &&
    waypoint!.id !== destination.id &&
    isValidCoordinate(waypoint!.lat, waypoint!.lng);

  const stops: StopPoint[] = [
    {
      sequence_order: 1,
      type: "pickup",
      stop_role: "origin",
      passenger_id: "driver-origin",
      passenger_name: "Driver Origin Hub",
      location_id: origin.id,
      location_name: origin.name,
      lat: origin.lat,
      lng: origin.lng,
      estimated_time: departureLabel,
      is_user: true,
    },
  ];

  if (hasValidWaypoint && waypoint) {
    const leg1 = estimateCorridorPreview(origin, waypoint);
    stops.push({
      sequence_order: 2,
      type: "pickup",
      stop_role: "waypoint",
      passenger_id: "driver-waypoint",
      passenger_name: "Driver Route Hub",
      location_id: waypoint.id,
      location_name: waypoint.name,
      lat: waypoint.lat,
      lng: waypoint.lng,
      estimated_time: leg1 ? `+${leg1.estimatedDurationMin} min est.` : "Corridor hub",
      is_user: false,
    });
  }

  const totalPreview = computeMultiLegCorridorPreview(
    hasValidWaypoint ? [origin, waypoint, destination] : [origin, destination]
  );

  stops.push({
    sequence_order: stops.length + 1,
    type: "dropoff",
    stop_role: "destination",
    passenger_id: "driver-destination",
    passenger_name: "Driver Destination Hub",
    location_id: destination.id,
    location_name: destination.name,
    lat: destination.lat,
    lng: destination.lng,
    estimated_time: totalPreview
      ? `~${totalPreview.estimatedDurationMin} min est.`
      : "Destination",
    is_user: true,
  });

  return stops;
}

export interface PassengerRouteEndpointsSummary {
  pickupName: string | null;
  pickupTimeLabel: string | null;
  dropoffName: string | null;
  dropoffTimeLabel: string | null;
  activeWaypointCount: number;
  coPassengerStopsCount: number;
}

/**
 * Summarizes the passenger's own boarding/alighting stops and active corridor hubs
 * from persisted trip stops without leaking co-passenger PII.
 */
export function summarizePassengerRouteEndpoints(
  stops: TripStopPublic[]
): PassengerRouteEndpointsSummary {
  const active = [...stops]
    .filter((s) => s.status !== "cancelled")
    .sort((a, b) => a.sequence_order - b.sequence_order);

  const ownPickup = active.find((s) => s.is_own_stop && s.stop_type === "pickup");
  const ownDropoff = [...active]
    .reverse()
    .find((s) => s.is_own_stop && s.stop_type === "dropoff");

  return {
    pickupName: ownPickup?.location_name ?? null,
    pickupTimeLabel: ownPickup?.estimated_arrival_at
      ? formatLocalDateTime(ownPickup.estimated_arrival_at)
      : null,
    dropoffName: ownDropoff?.location_name ?? null,
    dropoffTimeLabel: ownDropoff?.estimated_arrival_at
      ? formatLocalDateTime(ownDropoff.estimated_arrival_at)
      : null,
    activeWaypointCount: active.filter((s) => s.stop_type === "waypoint").length,
    coPassengerStopsCount: active.filter(
      (s) => !s.is_own_stop && s.stop_type !== "waypoint"
    ).length,
  };
}

// ==========================================
// Phase 5A: Live GPS Tracking Helpers
// ==========================================

/**
 * Permits live GPS polling strictly while the trip is in progress, tracking is not stopped,
 * and the browser tab is visible.
 */
export function isTrackingPollingPermitted(
  tripStatus?: string | null,
  trackingStatus?: string | null,
  isPageVisible = true
): boolean {
  if (!isPageVisible) return false;
  if (tripStatus !== "in_progress") return false;
  if (trackingStatus === "stopped") return false;
  return true;
}

/**
 * Formats browser GeolocationPositionError codes into concise user guidance.
 */
export function formatBrowserGeolocationError(
  errorCode?: number | null,
  fallbackMessage?: string | null
): string {
  switch (errorCode) {
    case 1:
      return "Location permission was denied. Allow browser location access and retry when ready.";
    case 2:
      return "GPS signal is currently unavailable from your device. Check location services and retry.";
    case 3:
      return "Location request timed out before a GPS fix was obtained. Please retry.";
    default:
      return (
        (fallbackMessage && fallbackMessage.trim()) ||
        "Unable to read device GPS location right now."
      );
  }
}

/**
 * Extracts validated live driver coordinates strictly when tracking is active/paused
 * on an active trip; never invents fallback coordinates.
 */
export function sanitizeLiveLocationForMap(
  tracking?: TripTrackingState | null
): LiveLocationPoint | null {
  if (!tracking || tracking.trip_status !== "in_progress") return null;
  if (tracking.tracking_status !== "active" && tracking.tracking_status !== "paused") {
    return null;
  }
  const loc = tracking.location;
  if (!loc) return null;
  if (!isValidCoordinate(loc.latitude, loc.longitude)) return null;
  return loc;
}

// ==========================================
// Phase 5B: Real-Time WebSocket & Resilience Helpers
// ==========================================

export const TRACKING_FRESHNESS_STALE_SECONDS = 45;
export const TRACKING_WS_MAX_RECONNECT_ATTEMPTS = 5;

/**
 * Builds the trip-scoped WebSocket endpoint URL from API_BASE_URL without embedding
 * credentials or tokens in query parameters.
 */
export function buildTripTrackingWebSocketUrl(
  apiBaseUrl: string,
  tripId: string
): string {
  const cleanBase = apiBaseUrl.trim().replace(/\/+$/, "");
  let wsBase: string;
  if (cleanBase.startsWith("/") && typeof window !== "undefined") {
    const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
    wsBase = `${wsProto}//${window.location.host}${cleanBase}`;
  } else {
    wsBase = cleanBase
      .replace(/^https:\/\//i, "wss://")
      .replace(/^http:\/\//i, "ws://");
  }
  return `${wsBase}/trips/${encodeURIComponent(tripId)}/tracking/ws`;
}

/**
 * Permits live tracking WebSocket subscription strictly for active, non-stopped,
 * in-progress trips when tab visibility and auth session allow it.
 */
export function isTrackingWebSocketPermitted(
  tripStatus?: string | null,
  trackingStatus?: string | null,
  canAccess = true,
  isPageVisible = true,
  hasAuthToken = true
): boolean {
  if (!canAccess || !hasAuthToken) return false;
  return isTrackingPollingPermitted(tripStatus, trackingStatus, isPageVisible);
}

/**
 * Stops automatic reconnection cleanly on terminal trip/tracking states or auth revocation.
 */
export function shouldRetryTrackingWebSocket(
  closeCode: number,
  attempt: number,
  maxAttempts: number = TRACKING_WS_MAX_RECONNECT_ATTEMPTS,
  tripStatus?: string | null,
  trackingStatus?: string | null,
  isOnline = true
): boolean {
  if (!isOnline) return false;
  if (tripStatus !== "in_progress") return false;
  if (trackingStatus === "stopped") return false;
  if (attempt >= maxAttempts) return false;

  // 1000: clean termination; 4401/4403/4404/4409/4429: auth, authorization, state, or rate limit
  if (
    closeCode === 1000 ||
    closeCode === 4401 ||
    closeCode === 4403 ||
    closeCode === 4404 ||
    closeCode === 4409 ||
    closeCode === 4429
  ) {
    return false;
  }
  return true;
}

/**
 * Bounded exponential backoff with capped jitter to prevent reconnect storms.
 */
export function computeTrackingReconnectDelayMs(
  attempt: number,
  jitterMs = 0
): number {
  const safeAttempt = Math.max(0, Math.floor(attempt));
  const baseDelay = Math.min(30000, 1500 * Math.pow(2, safeAttempt));
  const boundedJitter = Number.isFinite(jitterMs)
    ? Math.max(0, Math.min(1000, Math.round(jitterMs)))
    : 0;
  return baseDelay + boundedJitter;
}

/**
 * Re-evaluates coordinate freshness against current clock so a quiet GPS stream (> 45s old)
 * never remains labelled as live on the client between WebSocket messages.
 */
export function computeEffectiveTrackingFreshness(
  tracking?: TripTrackingState | null,
  nowMs: number = Date.now()
): {
  freshness_status: TrackingFreshnessStatus;
  is_stale: boolean;
  age_seconds: number | null;
} {
  if (!tracking || tracking.trip_status !== "in_progress") {
    return { freshness_status: "inactive", is_stale: true, age_seconds: null };
  }
  if (
    tracking.tracking_status === "stopped" ||
    tracking.tracking_status === "not_started"
  ) {
    return { freshness_status: "inactive", is_stale: true, age_seconds: null };
  }
  if (tracking.tracking_status === "paused") {
    const recMs = tracking.location?.recorded_at
      ? parseUtcTimestampMs(tracking.location.recorded_at)
      : NaN;
    const age = Number.isFinite(recMs)
      ? Math.max(0, Math.floor((nowMs - recMs) / 1000))
      : tracking.age_seconds ?? null;
    return { freshness_status: "paused", is_stale: true, age_seconds: age };
  }
  const loc = tracking.location;
  if (!loc || !isValidCoordinate(loc.latitude, loc.longitude)) {
    return {
      freshness_status: "awaiting_signal",
      is_stale: true,
      age_seconds: null,
    };
  }
  const recordedMs = parseUtcTimestampMs(loc.recorded_at);
  if (!Number.isFinite(recordedMs)) {
    return {
      freshness_status: tracking.freshness_status || "stale",
      is_stale: true,
      age_seconds: tracking.age_seconds ?? null,
    };
  }
  const ageSeconds = Math.max(0, Math.floor((nowMs - recordedMs) / 1000));
  if (tracking.is_stale || tracking.freshness_status === "stale") {
    return {
      freshness_status: "stale",
      is_stale: true,
      age_seconds:
        typeof tracking.age_seconds === "number"
          ? Math.max(tracking.age_seconds, ageSeconds)
          : ageSeconds,
    };
  }
  if (ageSeconds > TRACKING_FRESHNESS_STALE_SECONDS) {
    return { freshness_status: "stale", is_stale: true, age_seconds: ageSeconds };
  }
  return { freshness_status: "live", is_stale: false, age_seconds: ageSeconds };
}

/**
 * Merges a server-verified WebSocket event projection into client `TripTrackingState`.
 */
export function mergeWebSocketEventIntoTrackingState(
  prev: TripTrackingState | null,
  evt: TrackingWebSocketEvent
): TripTrackingState {
  const isActiveOrPaused =
    evt.trip_status === "in_progress" &&
    (evt.tracking_status === "active" || evt.tracking_status === "paused");

  const safeLocation =
    evt.location &&
    isActiveOrPaused &&
    isValidCoordinate(evt.location.latitude, evt.location.longitude)
      ? evt.location
      : null;

  const safeRouteProgress =
    evt.type === "tracking.terminated" || !isActiveOrPaused
      ? null
      : evt.route_progress ?? prev?.route_progress ?? null;

  return {
    trip_id: evt.trip_id,
    trip_status: evt.trip_status,
    tracking_status: evt.tracking_status,
    is_active: evt.is_active,
    freshness_status: evt.freshness_status,
    is_stale: evt.is_stale,
    last_updated_at: evt.last_updated_at ?? null,
    age_seconds: evt.age_seconds ?? null,
    updates_count: evt.updates_count,
    started_at: evt.started_at ?? prev?.started_at ?? null,
    paused_at: evt.paused_at ?? null,
    stopped_at: evt.stopped_at ?? null,
    location: safeLocation,
    route_progress: safeRouteProgress,
    recent_points_count: prev?.recent_points_count ?? 0,
    retention_policy:
      prev?.retention_policy ??
      "Bounded buffer of max 20 points / 60 mins while active; purged on trip completion or cancellation.",
    message: evt.message ?? prev?.message ?? null,
  };
}

// ==========================================
// Phase 6E: Live Route Progress & ETA Helpers
// ==========================================

export interface DerivedRouteProgressDisplay {
  completionPct: number;
  distanceTravelledKm: number;
  remainingDistanceKm: number;
  totalDistanceKm: number;
  showLiveEta: boolean;
  etaMinutes: number | null;
  etaLabel: string;
  arrivalTimeLabel: string | null;
  deviationStatus: RouteDeviationStatus;
  deviationLabel: string;
  deviationTone: "emerald" | "amber" | "red" | "sky" | "slate";
  isDeviated: boolean;
  distanceFromRouteM: number;
  nextStopName: string | null;
  nextStopDistanceKm: number | null;
  nextStopEtaLabel: string | null;
}

/**
 * Safely derives passenger/driver display telemetry from `TripTrackingState.route_progress`,
 * suppressing live ETA numbers whenever signal freshness is stale or tracking is paused.
 */
export function deriveEffectiveRouteProgressDisplay(
  tracking?: TripTrackingState | null,
  effectiveFreshness?: {
    freshness_status: TrackingFreshnessStatus;
    is_stale: boolean;
  } | null
): DerivedRouteProgressDisplay | null {
  if (
    !tracking ||
    tracking.trip_status !== "in_progress" ||
    tracking.tracking_status === "stopped" ||
    tracking.tracking_status === "not_started"
  ) {
    return null;
  }
  const rp = tracking.route_progress;
  if (!rp) return null;

  const isStaleOrPaused =
    Boolean(effectiveFreshness?.is_stale) ||
    tracking.is_stale ||
    tracking.tracking_status === "paused" ||
    !rp.eta_is_live;

  const completionPct = Math.max(0, Math.min(100, Number(rp.completion_pct || 0)));
  const etaMinutes = !isStaleOrPaused && typeof rp.eta_minutes === "number" ? rp.eta_minutes : null;

  let etaLabel = "ETA paused (stale signal)";
  if (tracking.tracking_status === "paused") {
    etaLabel = "ETA paused";
  } else if (etaMinutes !== null) {
    etaLabel = etaMinutes <= 0 ? "Arriving now" : `~${etaMinutes} min`;
  }

  const arrivalTimeLabel =
    !isStaleOrPaused && rp.estimated_arrival_at
      ? formatLocalDateTime(rp.estimated_arrival_at)
      : null;

  let deviationLabel = "On Planned Route";
  let deviationTone: DerivedRouteProgressDisplay["deviationTone"] = "emerald";
  if (rp.deviation_status === "deviated" || rp.is_deviated) {
    deviationLabel = `Off Route (${Math.round(rp.distance_from_route_m)}m)`;
    deviationTone = "red";
  } else if (rp.deviation_status === "recovered") {
    deviationLabel = "Back On Route";
    deviationTone = "emerald";
  } else if (rp.deviation_status === "potential_deviation") {
    deviationLabel = "Checking Corridor";
    deviationTone = "amber";
  } else if (rp.deviation_status === "uncertain_signal") {
    deviationLabel = "Low GPS Accuracy";
    deviationTone = "sky";
  }

  return {
    completionPct,
    distanceTravelledKm: Number(rp.distance_travelled_km || 0),
    remainingDistanceKm: Number(rp.remaining_distance_km || 0),
    totalDistanceKm: Number(rp.total_distance_km || 0),
    showLiveEta: !isStaleOrPaused && etaMinutes !== null,
    etaMinutes,
    etaLabel,
    arrivalTimeLabel,
    deviationStatus: rp.deviation_status,
    deviationLabel,
    deviationTone,
    isDeviated: Boolean(rp.is_deviated || rp.deviation_status === "deviated"),
    distanceFromRouteM: Number(rp.distance_from_route_m || 0),
    nextStopName: rp.next_stop_name ?? null,
    nextStopDistanceKm:
      typeof rp.next_stop_distance_km === "number" ? rp.next_stop_distance_km : null,
    nextStopEtaLabel:
      !isStaleOrPaused && typeof rp.next_stop_eta_minutes === "number"
        ? rp.next_stop_eta_minutes <= 0
          ? "Arriving"
          : `~${rp.next_stop_eta_minutes} min`
        : null,
  };
}

// ==========================================
// Phase 5D: Error Classification & Admin Health Helpers
// ==========================================

export type TrackingErrorCategory =
  | "auth_failure"
  | "authorization_failure"
  | "gps_permission_failure"
  | "gps_timeout"
  | "invalid_coordinates"
  | "invalid_accuracy"
  | "invalid_speed"
  | "invalid_heading"
  | "invalid_timestamp"
  | "gps_jump_rejected"
  | "duplicate_update"
  | "rate_limited"
  | "lifecycle_rejected"
  | "websocket_failure"
  | "network_failure"
  | "cleanup_failure"
  | "server_failure";

export function classifyTrackingError(input: {
  status?: number | null;
  code?: string | null;
  message?: string | null;
  geoErrorCode?: number | null;
}): {
  category: TrackingErrorCategory;
  label: string;
  userMessage: string;
  retryable: boolean;
} {
  if (input.geoErrorCode === 1) {
    return {
      category: "gps_permission_failure",
      label: "GPS Permission Denied",
      userMessage: formatBrowserGeolocationError(1),
      retryable: true,
    };
  }
  if (input.geoErrorCode === 3) {
    return {
      category: "gps_timeout",
      label: "GPS Timeout",
      userMessage: formatBrowserGeolocationError(3),
      retryable: true,
    };
  }

  const msg = (input.message || "").toLowerCase();
  const code = (input.code || "").toLowerCase();
  const status = input.status ?? null;

  if (status === 401 || code === "token_expired" || code === "unauthorized") {
    return {
      category: "auth_failure",
      label: "Authentication Required",
      userMessage: "Your session has expired. Please sign in again to continue.",
      retryable: false,
    };
  }
  if (status === 403 || code === "access_revoked" || code === "forbidden") {
    return {
      category: "authorization_failure",
      label: "Access Restricted",
      userMessage: "Live tracking access is restricted for this account or booking.",
      retryable: false,
    };
  }
  if (status === 429 || code === "rate_limited") {
    return {
      category: "rate_limited",
      label: "Rate Limited",
      userMessage: "Location updates are throttled briefly; sending will resume automatically.",
      retryable: true,
    };
  }
  if (msg.includes("accuracy_m")) {
    return {
      category: "invalid_accuracy",
      label: "Invalid GPS Accuracy",
      userMessage: "Device GPS accuracy reading was rejected by validation bounds.",
      retryable: true,
    };
  }
  if (msg.includes("speed_mps")) {
    return {
      category: "invalid_speed",
      label: "Invalid Speed Telemetry",
      userMessage: "Reported speed telemetry exceeded allowed safety bounds.",
      retryable: true,
    };
  }
  if (msg.includes("heading_deg")) {
    return {
      category: "invalid_heading",
      label: "Invalid Heading Telemetry",
      userMessage: "Reported compass heading must fall within 0 to 360 degrees.",
      retryable: true,
    };
  }
  if (msg.includes("jump")) {
    return {
      category: "gps_jump_rejected",
      label: "Implausible GPS Jump",
      userMessage: "Sudden coordinate jump was ignored to protect route accuracy.",
      retryable: true,
    };
  }
  if (msg.includes("duplicate")) {
    return {
      category: "duplicate_update",
      label: "Duplicate GPS Fix",
      userMessage: "Duplicate GPS timestamp was skipped.",
      retryable: true,
    };
  }
  if (msg.includes("timestamp") || msg.includes("out-of-order") || msg.includes("stale")) {
    return {
      category: "invalid_timestamp",
      label: "Invalid GPS Timestamp",
      userMessage: "GPS fix timestamp was too old, out of order, or ahead of server time.",
      retryable: true,
    };
  }
  if (msg.includes("latitude") || msg.includes("longitude") || msg.includes("null island")) {
    return {
      category: "invalid_coordinates",
      label: "Invalid GPS Coordinates",
      userMessage: "Device returned invalid geographic coordinates.",
      retryable: true,
    };
  }
  if (status === 409 || code === "invalid_tracking_state" || code === "tracking_stopped") {
    return {
      category: "lifecycle_rejected",
      label: "Tracking Lifecycle Inactive",
      userMessage: "Tracking action cannot run in the current trip or session state.",
      retryable: false,
    };
  }
  if (code.includes("cleanup")) {
    return {
      category: "cleanup_failure",
      label: "Cleanup Warning",
      userMessage: "Temporary tracking cleanup reported a non-blocking warning.",
      retryable: true,
    };
  }
  if (msg.includes("offline") || msg.includes("network") || msg.includes("failed to fetch")) {
    return {
      category: "network_failure",
      label: "Network Offline",
      userMessage: "Network connectivity unavailable. Reconnecting when back online.",
      retryable: true,
    };
  }
  if (code.startsWith("ws") || msg.includes("websocket")) {
    return {
      category: "websocket_failure",
      label: "WebSocket Disconnected",
      userMessage: "Real-time stream disconnected temporarily.",
      retryable: true,
    };
  }
  return {
    category: "server_failure",
    label: "Server Error",
    userMessage: "Unable to communicate with tracking service right now.",
    retryable: true,
  };
}

export function getTrackingHealthBadgeConfig(
  overallStatus?: string | null,
  hasError = false
): { label: "Healthy" | "Warning" | "Degraded" | "Unavailable"; classes: string } {
  if (hasError || !overallStatus) {
    return {
      label: "Unavailable",
      classes: "bg-slate-100 text-slate-700 border-slate-300",
    };
  }
  if (overallStatus === "degraded") {
    return {
      label: "Degraded",
      classes: "bg-red-100 text-red-800 border-red-300",
    };
  }
  if (overallStatus === "warning") {
    return {
      label: "Warning",
      classes: "bg-amber-100 text-amber-900 border-amber-300",
    };
  }
  return {
    label: "Healthy",
    classes: "bg-emerald-100 text-emerald-800 border-emerald-300",
  };
}

export interface OtpDispatchUiState {
  delivered: boolean;
  isSmtpSent: boolean;
  deliveryMode: string;
  maskedEmail: string;
  title: string;
  badgeText: string;
  message: string;
  errorMessage: string | null;
}

export interface OtpDispatchUiState {
  delivered: boolean;
  isSmtpSent: boolean;
  deliveryMode: string;
  maskedEmail: string;
  devOtpCode?: string | null;
  title: string;
  badgeText: string;
  message: string;
  errorMessage: string | null;
}

/**
 * Resolve verified UI notice strictly from backend OTP delivery response.
 * Never treats unconfigured/failed responses as delivered.
 */
export function resolveOtpDispatchUiState(
  res: {
    success?: boolean;
    is_smtp_sent?: boolean;
    delivery_mode?: string;
    dev_otp_code?: string;
    masked_email?: string;
    message?: string;
  } | null | undefined,
  rawEmail: string
): OtpDispatchUiState {
  const maskedEmail = res?.masked_email || maskEmailAddress(rawEmail);
  const isSmtpSent = res?.is_smtp_sent === true;
  const deliveryMode =
    res?.delivery_mode || (isSmtpSent ? "smtp" : "unconfigured");
  const isDevOptIn =
    deliveryMode === "console_dev" || deliveryMode === "dev_browser";
  const delivered = res?.success === true && (isSmtpSent || isDevOptIn);

  if (!delivered) {
    return {
      delivered: false,
      isSmtpSent: false,
      deliveryMode,
      maskedEmail,
      devOtpCode: null,
      title: "Email Delivery Failed",
      badgeText: "Not Sent",
      message: "",
      errorMessage:
        res?.message ||
        "Email verification delivery could not be completed. Please try again.",
    };
  }

  return {
    delivered: true,
    isSmtpSent,
    deliveryMode,
    maskedEmail,
    devOtpCode:
      deliveryMode === "dev_browser" && res?.dev_otp_code
        ? String(res.dev_otp_code).trim()
        : null,
    title: isSmtpSent
      ? "Email Verification"
      : deliveryMode === "dev_browser"
      ? "Browser OTP Preview"
      : "Local Dev Verification",
    badgeText: isSmtpSent
      ? "OTP Sent to Email"
      : deliveryMode === "dev_browser"
      ? "Local Dev OTP"
      : "Dev Console Opt-In",
    message:
      res?.message ||
      (isSmtpSent
        ? `A 6-digit verification code has been sent to ${maskedEmail}.`
        : deliveryMode === "dev_browser"
        ? `Local preview active: enter the verification code shown below for ${maskedEmail}.`
        : `Local development opt-in active: verification PIN generated for ${maskedEmail}.`),
    errorMessage: null,
  };
}

/**
 * Mask local part of an email address before showing it on verification screens.
 */
export function maskEmailAddress(email: string): string {
  const clean = (email || "").trim().toLowerCase();
  const atIdx = clean.indexOf("@");
  if (atIdx <= 0) return clean;
  const local = clean.slice(0, atIdx);
  const domain = clean.slice(atIdx + 1);
  if (local.length <= 1) return `*@${domain}`;
  if (local.length === 2) return `${local[0]}*@${domain}`;
  return `${local.slice(0, 2)}***${local.slice(-1)}@${domain}`;
}

/**
 * Sanitize `?next=` redirect targets to prevent open redirects (`//evil`, `/\evil`, scheme URLs).
 */
export function sanitizeInternalNextPath(rawNext: string | null | undefined): string {
  if (!rawNext) return "/";
  const trimmed = rawNext.trim();
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.startsWith("/\\") ||
    trimmed.includes("\\") ||
    /[\r\n\0]/.test(trimmed)
  ) {
    return "/";
  }
  try {
    const parsed = new URL(trimmed, "https://rovana.local");
    if (parsed.origin !== "https://rovana.local") {
      return "/";
    }
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return "/";
  }
}

