export interface Location {
  id: string;
  name: string;
  category: string;
  lat: number;
  lng: number;
  address: string;
  popular?: boolean;
}

export type StopVisualRole =
  | "origin"
  | "destination"
  | "waypoint"
  | "pickup"
  | "dropoff";

export interface StopPoint {
  sequence_order: number;
  type: "pickup" | "dropoff";
  stop_role?: StopVisualRole;
  passenger_id: string;
  passenger_name: string;
  location_id: string;
  location_name: string;
  lat: number;
  lng: number;
  estimated_time: string;
  is_user: boolean;
}

export interface PassengerFareBreakdown {
  passenger_id: string;
  passenger_name: string;
  solo_distance_km: number;
  solo_duration_min: number;
  solo_fare: number;
  pooled_fare: number;
  savings_amount: number;
  savings_percentage: number;
  detour_km: number;
  allocation_ratio: number;
}

export interface TripFareSummary {
  cab_category: string;
  total_pooled_distance_km: number;
  total_pooled_duration_min: number;
  total_pooled_fare: number;
  total_solo_sum: number;
  total_group_savings: number;
  average_savings_pct: number;
  allocation_reconciled: boolean;
  fare_model_description: string;
  passenger_breakdowns: PassengerFareBreakdown[];
  currency_symbol: string;
  disclaimer: string;
}

export interface MatchCandidate {
  match_id: string;
  cab_category: string;
  vehicle_model: string;
  vehicle_plate: string;
  vehicle_image?: string;
  fuel_type: string;
  driver_name: string;
  driver_rating: number;
  driver_trips: number;
  driver_avatar: string;
  total_capacity: number;
  filled_seats: number;
  available_seats: number;
  route_overlap_percentage: number;
  detour_km: number;
  detour_minutes: number;
  user_solo_fare: number;
  user_pooled_fare: number;
  user_savings_amount: number;
  user_savings_pct: number;
  total_pooled_fare: number;
  total_journey_duration_min: number;
  estimated_pickup_time: string;
  estimated_dropoff_time: string;
  waiting_time_minutes: number;
  stops: StopPoint[];
  co_passengers: Array<{
    id?: string;
    name: string;
    pickup_name?: string;
    drop_name?: string;
    luggage?: string;
    passengers?: number;
  }>;
  compatibility_reasons: string[];
  match_score: number;
  badge_label?: string | null;
  fare_summary: TripFareSummary;
}

export interface ConfirmedTrip {
  id: string;
  request_id: string;
  match_id: string;
  status: "upcoming" | "completed" | "cancelled";
  cab_category: string;
  vehicle_model: string;
  vehicle_plate: string;
  driver_name: string;
  driver_avatar?: string;
  driver_rating: number;
  pickup_name: string;
  drop_name: string;
  pickup_time: string;
  dropoff_time: string;
  duration_min: number;
  distance_km: number;
  user_solo_fare: number;
  user_pooled_fare: number;
  user_savings_amount: number;
  user_savings_pct: number;
  total_pooled_fare: number;
  passengers_count: number;
  stops_json?: StopPoint[];
  co_passengers_json?: Array<{
    name: string;
    pickup_name?: string;
    drop_name?: string;
  }>;
  cancellation_reason?: string;
  created_at: string;
}

export interface TripRequestFormInput {
  pickup_location_id: string;
  drop_location_id: string;
  pickup_time: string;
  time_window_mins: number;
  passengers: number;
  max_detour_km: number;
  luggage: string;
  accessibility_needed: boolean;
}

export interface AnalyticsSummary {
  is_simulated_data: boolean;
  total_requests: number;
  matched_groups_formed: number;
  match_success_rate_pct: number;
  total_passenger_savings_inr: number;
  average_fare_reduction_pct: number;
  average_detour_km: number;
  average_waiting_time_mins: number;
  total_vehicle_distance_reduced_km: number;
  algorithm_execution_time_ms: number;
  baseline_vs_pooled_emissions_kg_co2: {
    solo_baseline_kg: number;
    pooled_optimized_kg: number;
    reduction_pct: number;
  };
  requests_by_time_window: Array<{ time_slot: string; requests: number; matched: number }>;
  success_rate_by_group_size: Array<{ group_size: string; match_rate: number; avg_savings: string }>;
  savings_distribution: Array<{ corridor: string; solo_fare: number; pooled_share: number; savings: number }>;
  comparison_metrics: Array<{ metric: string; baseline_solo: number | string; pooled_rovana: number | string; improvement: string }>;
}

export interface UserProfile {
  id: string;
  email?: string | null;
  full_name: string;
  phone?: string | null;
  phone_verified?: boolean;
  role?: "commuter" | "driver" | "admin";
  is_verified: boolean;
  is_active?: boolean;
}

export interface AuthResponse {
  success: boolean;
  token: string;
  user: UserProfile;
  message: string;
}

export interface SendCodeResponse {
  success: boolean;
  email: string;
  masked_email?: string;
  verification_type: "signup" | "login";
  is_smtp_sent: boolean;
  delivery_mode?: string;
  dev_otp_code?: string;
  message: string;
  expires_in_minutes: number;
}

export interface SmtpStatus {
  is_configured: boolean;
  delivery_mode?: string;
  missing_fields?: string[];
}

export interface SmsStatus {
  is_configured: boolean;
  enabled?: boolean;
  provider: string;
  delivery_mode: "sms" | "unconfigured" | "disabled" | string;
  missing_fields?: string[];
}

export interface PhoneSendCodeResponse {
  success: boolean;
  phone: string;
  masked_phone?: string;
  verification_type: "signup" | "login";
  is_sms_sent: boolean;
  delivery_mode?: string;
  dev_otp_code?: string;
  provider?: string;
  message: string;
  expires_in_minutes: number;
}

export interface PhoneVerifyCodePayload {
  country_code: string;
  phone_number: string;
  code: string;
  full_name?: string;
  email?: string;
  verification_type: "signup" | "login";
}

/* ================= NORMALIZED PHASE 2C / 3A INTERFACES ================= */

export type NormalizedLuggageTier = "none" | "small" | "cabin" | "large";

export type NormalizedRideRequestStatus =
  | "active"
  | "matched"
  | "cancelled"
  | "expired";

export type NormalizedMatchOfferStatus =
  | "pending"
  | "accepted"
  | "rejected"
  | "expired"
  | "cancelled";

export type NormalizedOfferType = "peer_request" | "shared_trip";

export interface LocationSummary {
  id: string;
  code?: string | null;
  name: string;
  category: string;
  latitude: number;
  longitude: number;
  address?: string | null;
  city: string;
}

export interface NormalizedRideRequestCreate {
  pickup_location_id: string;
  drop_location_id: string;
  departure_at: string; // ISO-8601 UTC datetime
  time_window_mins: number;
  seat_count: number;
  max_detour_km: number;
  luggage_tier: NormalizedLuggageTier;
  accessibility_needed: boolean;
}

export interface NormalizedRideRequest {
  id: string;
  pickup_location_id: string;
  drop_location_id: string;
  pickup_location?: LocationSummary | null;
  drop_location?: LocationSummary | null;
  departure_at: string;
  time_window_mins: number;
  seat_count: number;
  max_detour_km: number;
  luggage_tier: NormalizedLuggageTier | string;
  accessibility_needed: boolean;
  status: NormalizedRideRequestStatus | string;
  created_at: string;
  updated_at: string;
}

export interface MatchOfferRunRequest {
  request_id: string;
  max_results?: number;
}

export interface PublicStopPreview {
  sequence_order: number;
  stop_type: "pickup" | "dropoff" | "waypoint" | string;
  location_name: string;
  latitude: number;
  longitude: number;
  estimated_time?: string | null;
  is_requester: boolean;
}

export interface PublicVehicleSummary {
  category: string;
  make_model: string;
  wheelchair_accessible: boolean;
  passenger_seat_capacity: number;
}

export interface NormalizedMatchOffer {
  id: string;
  requester_request_id: string;
  offer_type: NormalizedOfferType | string;
  status: NormalizedMatchOfferStatus | string;
  match_score: number;
  overlap_pct: number;
  detour_km: number;
  estimated_pooled_distance_km: number;
  estimated_pooled_duration_min: number;
  estimated_solo_fare_inr: number;
  estimated_pooled_fare_inr: number;
  estimated_savings_inr: number;
  estimated_total_fare_inr: number;
  corridor_summary?: string | null;
  vehicle_summary?: PublicVehicleSummary | null;
  stops_preview: PublicStopPreview[];
  expires_at: string;
  accepted_at?: string | null;
  rejected_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface MatchOfferRunResponse {
  request_id: string;
  offers_count: number;
  expired_stale_count: number;
  offers: NormalizedMatchOffer[];
}

export interface MatchOfferInvalidateRequest {
  reason?: string;
}

/* ================= NORMALIZED PHASE 2D / 3B BOOKING & SHARED TRIP INTERFACES ================= */

export type NormalizedBookingStatus =
  | "pending"
  | "confirmed"
  | "boarded"
  | "completed"
  | "cancelled";

export type NormalizedTripStatus =
  | "scheduled"
  | "upcoming"
  | "in_progress"
  | "completed"
  | "cancelled";

export type NormalizedStopStatus =
  | "pending"
  | "arrived"
  | "completed"
  | "cancelled";

export interface TripVehiclePublic {
  category: string;
  make_model: string;
  color?: string | null;
  fuel_type: string;
  passenger_seat_capacity: number;
  luggage_capacity: number;
  wheelchair_accessible: boolean;
}

export interface TripDriverPublic {
  display_name: string;
  rating: number;
  total_trips: number;
}

export interface TripStopPublic {
  id: string;
  sequence_order: number;
  stop_type: "pickup" | "dropoff" | "waypoint" | string;
  location_name: string;
  latitude: number;
  longitude: number;
  estimated_arrival_at?: string | null;
  actual_arrival_at?: string | null;
  status: NormalizedStopStatus | string;
  is_own_stop: boolean;
}

export interface SharedTripSummary {
  id: string;
  status: NormalizedTripStatus | string;
  scheduled_departure_at: string;
  estimated_arrival_at?: string | null;
  seat_capacity: number;
  seats_booked: number;
  available_seats: number;
  total_distance_km: number;
  total_duration_min: number;
  total_pooled_fare_inr: number;
  origin_name?: string | null;
  destination_name?: string | null;
  vehicle: TripVehiclePublic;
  driver: TripDriverPublic;
}

export interface SharedTripParticipantSummary {
  label: string;
  seats_allocated: number;
  status: NormalizedBookingStatus | string;
  pickup_name?: string | null;
  drop_name?: string | null;
  is_self: boolean;
}

export interface NormalizedBookingDetail {
  id: string;
  trip_id: string;
  ride_request_id?: string | null;
  match_offer_id?: string | null;
  status: NormalizedBookingStatus | string;
  seats_allocated: number;
  solo_fare_inr: number;
  pooled_fare_inr: number;
  savings_amount_inr: number;
  savings_pct: number;
  cancellation_reason?: string | null;
  cancelled_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
  trip: SharedTripSummary;
  stops: TripStopPublic[];
}

export interface BookingCancelRequest {
  reason?: string;
}

export interface SharedTripDetail {
  id: string;
  status: NormalizedTripStatus | string;
  scheduled_departure_at: string;
  estimated_arrival_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  seat_capacity: number;
  seats_booked: number;
  available_seats: number;
  total_distance_km: number;
  total_duration_min: number;
  total_pooled_fare_inr: number;
  origin_name?: string | null;
  destination_name?: string | null;
  vehicle: TripVehiclePublic;
  driver: TripDriverPublic;
  stops: TripStopPublic[];
  passengers: SharedTripParticipantSummary[];
}

/* ================= NORMALIZED PHASE 3C DRIVER, VEHICLE & PUBLISHING INTERFACES ================= */

export type DriverApprovalState =
  | "pending"
  | "approved"
  | "rejected"
  | "suspended"
  | "inactive";

export type VehicleCategory = "Mini" | "Sedan" | "SUV" | "EV";
export type VehicleStatus = "active" | "maintenance" | "inactive" | "retired";
export type VehicleVerificationStatus = "pending" | "verified" | "rejected";

export interface FleetApprovalLog {
  id: string;
  entity_type: "driver" | "vehicle" | string;
  entity_id: string;
  action: string;
  previous_status?: string | null;
  new_status: string;
  reason?: string | null;
  created_at: string;
}

export interface DriverProfileCreate {
  license_number: string;
  license_expiry?: string | null;
  experience_years: number;
  home_city: string;
  bio?: string | null;
}

export interface DriverProfileUpdate {
  license_number?: string;
  license_expiry?: string | null;
  experience_years?: number;
  home_city?: string;
  bio?: string | null;
  status?: "active" | "inactive" | "offline";
  resubmit_for_review?: boolean;
}

export interface DriverPrivateProfile {
  id: string;
  license_number: string;
  license_expiry?: string | null;
  experience_years: number;
  home_city: string;
  bio?: string | null;
  status: string;
  verification_status: string;
  approval_state: DriverApprovalState | string;
  verified_at?: string | null;
  review_notes?: string | null;
  reviewed_at?: string | null;
  rating: number;
  total_trips: number;
  can_publish_rides: boolean;
  vehicles_count: number;
  verified_vehicles_count: number;
  created_at: string;
  updated_at: string;
  approval_logs: FleetApprovalLog[];
}

export interface VehicleCreate {
  category: VehicleCategory;
  make_model: string;
  plate_number: string;
  color?: string | null;
  fuel_type: string;
  total_seat_capacity: number;
  passenger_seat_capacity: number;
  luggage_capacity: number;
  wheelchair_accessible: boolean;
}

export interface VehicleUpdate {
  category?: VehicleCategory;
  make_model?: string;
  plate_number?: string;
  color?: string | null;
  fuel_type?: string;
  total_seat_capacity?: number;
  passenger_seat_capacity?: number;
  luggage_capacity?: number;
  wheelchair_accessible?: boolean;
  status?: VehicleStatus;
}

export interface VehicleOwner {
  id: string;
  driver_id: string;
  category: VehicleCategory | string;
  make_model: string;
  plate_number: string;
  color?: string | null;
  fuel_type: string;
  total_seat_capacity: number;
  passenger_seat_capacity: number;
  luggage_capacity: number;
  wheelchair_accessible: boolean;
  status: VehicleStatus | string;
  verification_status: VehicleVerificationStatus | string;
  is_eligible_for_trips: boolean;
  verified_at?: string | null;
  review_notes?: string | null;
  reviewed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export type DriverReviewDecision = "approve" | "reject" | "suspend" | "reactivate";

export interface DriverReviewActionRequest {
  decision: DriverReviewDecision;
  reason?: string | null;
}

export interface VehicleReviewActionRequest {
  decision: "approve" | "reject";
  reason?: string | null;
}

export interface AdminFleetVehicleBrief {
  id: string;
  category: string;
  make_model: string;
  plate_number: string;
  status: string;
  verification_status: string;
  passenger_seat_capacity: number;
}

export interface AdminDriverReviewItem {
  id: string;
  driver_display_name: string;
  home_city: string;
  experience_years: number;
  license_number: string;
  license_expiry?: string | null;
  status: string;
  verification_status: string;
  approval_state: DriverApprovalState | string;
  verified_at?: string | null;
  review_notes?: string | null;
  reviewed_at?: string | null;
  rating: number;
  total_trips: number;
  vehicles_count: number;
  vehicles?: AdminFleetVehicleBrief[];
  created_at: string;
  approval_logs: FleetApprovalLog[];
}

export interface AdminVehicleReviewItem {
  id: string;
  driver_id: string;
  driver_display_name: string;
  driver_approval_state: DriverApprovalState | string;
  category: string;
  make_model: string;
  plate_number: string;
  color?: string | null;
  fuel_type: string;
  total_seat_capacity: number;
  passenger_seat_capacity: number;
  luggage_capacity: number;
  wheelchair_accessible: boolean;
  status: string;
  verification_status: string;
  review_notes?: string | null;
  reviewed_at?: string | null;
  created_at: string;
  approval_logs: FleetApprovalLog[];
}

export interface DriverTripPublishCreate {
  vehicle_id: string;
  origin_location_id: string;
  destination_location_id: string;
  waypoint_location_ids: string[];
  scheduled_departure_at: string;
  seat_capacity: number;
  luggage_capacity_units?: number | null;
  accessibility_available?: boolean | null;
  driver_notes?: string | null;
}

export interface DriverTripUpdate {
  scheduled_departure_at?: string;
  seat_capacity?: number;
  luggage_capacity_units?: number;
  accessibility_available?: boolean;
  driver_notes?: string | null;
  origin_location_id?: string;
  destination_location_id?: string;
  waypoint_location_ids?: string[];
}

export interface DriverTripCancelRequest {
  reason?: string;
}

export interface DriverTripDetail {
  id: string;
  vehicle_id: string;
  status: NormalizedTripStatus | string;
  origin_location_id?: string | null;
  destination_location_id?: string | null;
  origin_name?: string | null;
  destination_name?: string | null;
  scheduled_departure_at: string;
  estimated_arrival_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  seat_capacity: number;
  seats_booked: number;
  available_seats: number;
  luggage_capacity_units?: number | null;
  accessibility_available?: boolean | null;
  driver_notes?: string | null;
  total_distance_km: number;
  total_duration_min: number;
  total_pooled_fare_inr: number;
  vehicle: TripVehiclePublic;
  stops: TripStopPublic[];
  passengers: SharedTripParticipantSummary[];
  created_at: string;
  updated_at: string;
}

/* ================= PHASE 4A ADMIN OPERATIONS INTERFACES ================= */

export interface StatusCountItem {
  status: string;
  count: number;
}

export interface AdminPlatformAnalytics {
  total_users: number;
  total_passenger_accounts: number;
  total_driver_accounts: number;
  total_admin_accounts: number;
  active_users: number;
  suspended_users: number;
  total_driver_profiles: number;
  approved_drivers: number;
  pending_driver_approvals: number;
  rejected_drivers: number;
  suspended_drivers: number;
  rejected_or_suspended_drivers: number;
  total_vehicles: number;
  approved_vehicles: number;
  pending_vehicle_verifications: number;
  rejected_vehicles: number;
  active_vehicles: number;
  total_published_trips: number;
  upcoming_trips: number;
  active_trips: number;
  completed_trips: number;
  cancelled_trips: number;
  total_bookings: number;
  confirmed_bookings: number;
  boarded_bookings: number;
  completed_bookings: number;
  cancelled_bookings: number;
  total_ride_requests: number;
  active_ride_requests: number;
  matched_ride_requests: number;
  total_match_offers: number;
  pending_match_offers: number;
  accepted_match_offers: number;
  expired_match_offers: number;
  total_seats_capacity: number;
  total_seats_booked: number;
  occupancy_rate_pct: number;
  total_pooled_fare_inr: number;
  total_passenger_savings_inr: number;
  trips_by_status: StatusCountItem[];
  bookings_by_status: StatusCountItem[];
  generated_at: string;
}

export interface AdminDriverSummaryBrief {
  id: string;
  display_name: string;
  status: string;
  verification_status: string;
  approval_state: string;
  rating: number;
}

export interface AdminVehicleSummaryBrief {
  id: string;
  category: string;
  make_model: string;
  status: string;
  verification_status: string;
  passenger_seat_capacity: number;
  luggage_capacity: number;
  wheelchair_accessible: boolean;
}

export interface AdminBookingsCountsBrief {
  total_count: number;
  active_count: number;
  confirmed_count: number;
  boarded_count: number;
  completed_count: number;
  cancelled_count: number;
}

export interface AdminTripBookingOversightItem {
  id: string;
  passenger_label: string;
  status: string;
  seats_allocated: number;
  solo_fare_inr: number;
  pooled_fare_inr: number;
  savings_amount_inr: number;
  pickup_name?: string | null;
  drop_name?: string | null;
  cancellation_reason?: string | null;
  cancelled_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface AdminTripSummary {
  id: string;
  status: NormalizedTripStatus | string;
  scheduled_departure_at: string;
  estimated_arrival_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  origin_name?: string | null;
  destination_name?: string | null;
  is_driver_published: boolean;
  seat_capacity: number;
  seats_booked: number;
  available_seats: number;
  occupancy_pct: number;
  total_distance_km: number;
  total_duration_min: number;
  total_pooled_fare_inr: number;
  driver_summary: AdminDriverSummaryBrief;
  vehicle_summary: AdminVehicleSummaryBrief;
  bookings_summary: AdminBookingsCountsBrief;
  created_at: string;
  updated_at: string;
}

export interface AdminTripDetail extends AdminTripSummary {
  driver_notes?: string | null;
  stops: TripStopPublic[];
  bookings: AdminTripBookingOversightItem[];
}

export interface PaginatedAdminTrips {
  items: AdminTripSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminTripCancelRequest {
  reason: string;
}

export interface AdminUserDriverSummary {
  id: string;
  status: string;
  verification_status: string;
  approval_state: string;
  rating: number;
  total_trips: number;
  vehicles_count: number;
}

export interface AdminUserItem {
  id: string;
  full_name: string;
  email_masked: string;
  role: "commuter" | "driver" | "admin" | string;
  is_verified: boolean;
  is_active: boolean;
  account_status: "active" | "suspended" | "unverified" | string;
  suspended_at?: string | null;
  suspension_reason?: string | null;
  created_at?: string | null;
  ride_requests_count: number;
  bookings_count: number;
  driver_profile?: AdminUserDriverSummary | null;
}

export interface PaginatedAdminUsers {
  items: AdminUserItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminUserSuspendRequest {
  reason: string;
}

export interface AdminUserReactivateRequest {
  note?: string | null;
}

export interface AdminBookingOversightItem {
  id: string;
  trip_id: string;
  trip_status: string;
  trip_scheduled_departure_at: string;
  origin_name?: string | null;
  destination_name?: string | null;
  passenger_label: string;
  ride_request_id?: string | null;
  match_offer_id?: string | null;
  status: NormalizedBookingStatus | string;
  seats_allocated: number;
  trip_seats_booked: number;
  trip_seat_capacity: number;
  solo_fare_inr: number;
  pooled_fare_inr: number;
  savings_amount_inr: number;
  savings_pct: number;
  pickup_name?: string | null;
  drop_name?: string | null;
  cancellation_reason?: string | null;
  cancelled_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedAdminBookings {
  items: AdminBookingOversightItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminMatchOfferOversightItem {
  id: string;
  requester_request_id: string;
  candidate_request_id?: string | null;
  target_trip_id?: string | null;
  offer_type: string;
  status: string;
  effective_status: string;
  corridor_summary?: string | null;
  requester_label: string;
  match_score: number;
  overlap_pct: number;
  detour_km: number;
  estimated_solo_fare_inr: number;
  estimated_pooled_fare_inr: number;
  expires_at: string;
  accepted_at?: string | null;
  rejected_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedAdminMatchOffers {
  items: AdminMatchOfferOversightItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminVehicleStatusRequest {
  status: VehicleStatus;
  reason: string;
}

// ==========================================
// Phase 4B: Persistent Notification Types
// ==========================================

export type NotificationCategory =
  | "match"
  | "booking"
  | "trip"
  | "driver_fleet"
  | "admin_ops"
  | "account";

export type NotificationEntityType =
  | "match_offer"
  | "booking"
  | "shared_trip"
  | "driver_trip"
  | "driver_profile"
  | "vehicle"
  | "ride_request"
  | "admin_fleet"
  | "account";

export interface UserNotification {
  id: string;
  category: NotificationCategory | string;
  event_key: string;
  title: string;
  message: string;
  related_entity_type?: NotificationEntityType | string | null;
  related_entity_id?: string | null;
  metadata: Record<string, unknown>;
  is_read: boolean;
  read_at?: string | null;
  expires_at?: string | null;
  created_at: string;
}

export interface PaginatedNotifications {
  items: UserNotification[];
  total: number;
  unread_count: number;
  limit: number;
  offset: number;
}

export interface UnreadNotificationCount {
  unread_count: number;
}

export interface MarkAllNotificationsReadResponse {
  marked_count: number;
  unread_count: number;
}

export interface NotificationDeleteResponse {
  deleted: boolean;
  id: string;
  unread_count: number;
}

// ==========================================
// Phase 5A: Live GPS Tracking Types
// ==========================================

export type TrackingSessionStatus =
  | "not_started"
  | "active"
  | "paused"
  | "stopped";

export type TrackingFreshnessStatus =
  | "live"
  | "stale"
  | "awaiting_signal"
  | "paused"
  | "inactive";

export type RouteDeviationStatus =
  | "on_route"
  | "uncertain_signal"
  | "potential_deviation"
  | "deviated"
  | "recovered";

export type RouteSignalQuality = "good" | "fair" | "low";

export interface RouteProgressSnapshot {
  total_distance_km: number;
  distance_travelled_km: number;
  remaining_distance_km: number;
  completion_pct: number;
  eta_minutes?: number | null;
  estimated_arrival_at?: string | null;
  eta_is_live: boolean;
  eta_source: string;
  smoothed_speed_kmh?: number | null;
  is_stationary: boolean;
  signal_quality: RouteSignalQuality;
  deviation_status: RouteDeviationStatus;
  is_deviated: boolean;
  distance_from_route_m: number;
  next_stop_name?: string | null;
  next_stop_distance_km?: number | null;
  next_stop_eta_minutes?: number | null;
  calculated_at?: string | null;
}

export interface LiveLocationPoint {
  latitude: number;
  longitude: number;
  accuracy_m?: number | null;
  heading_deg?: number | null;
  speed_mps?: number | null;
  recorded_at: string;
  received_at: string;
}

export interface TripTrackingState {
  trip_id: string;
  trip_status: string;
  tracking_status: TrackingSessionStatus;
  is_active: boolean;
  freshness_status: TrackingFreshnessStatus;
  is_stale: boolean;
  last_updated_at?: string | null;
  age_seconds?: number | null;
  updates_count: number;
  started_at?: string | null;
  paused_at?: string | null;
  stopped_at?: string | null;
  location?: LiveLocationPoint | null;
  route_progress?: RouteProgressSnapshot | null;
  recent_points_count: number;
  retention_policy: string;
  message?: string | null;
}

export interface LocationUpdatePayload {
  latitude: number;
  longitude: number;
  recorded_at: string;
  accuracy_m?: number | null;
  heading_deg?: number | null;
  speed_mps?: number | null;
}

// ==========================================
// Phase 5B: Real-Time WebSocket Tracking Types
// ==========================================

export type TrackingWebSocketConnectionState =
  | "disconnected"
  | "connecting"
  | "authenticating"
  | "connected"
  | "reconnecting"
  | "revoked"
  | "stopped"
  | "error";

export type TrackingWebSocketEventType =
  | "auth.ok"
  | "tracking.snapshot"
  | "tracking.location"
  | "tracking.state"
  | "tracking.terminated"
  | "route_progress"
  | "eta_updated"
  | "route_deviation"
  | "route_recovered"
  | "pong"
  | "error";

export interface TrackingWebSocketEvent {
  type: Exclude<TrackingWebSocketEventType, "error">;
  trip_id: string;
  trip_status: string;
  tracking_status: TrackingSessionStatus;
  is_active: boolean;
  freshness_status: TrackingFreshnessStatus;
  is_stale: boolean;
  last_updated_at?: string | null;
  age_seconds?: number | null;
  updates_count: number;
  started_at?: string | null;
  paused_at?: string | null;
  stopped_at?: string | null;
  location?: LiveLocationPoint | null;
  route_progress?: RouteProgressSnapshot | null;
  message?: string | null;
  event_seq: number;
}

export interface TrackingWebSocketErrorEvent {
  type: "error";
  code: string;
  detail: string;
}

// ==========================================
// Phase 5D: Operational Tracking Health & Diagnostics
// ==========================================

export type TrackingHealthOverallStatus = "healthy" | "warning" | "degraded";

export interface AdminTrackingReasonCount {
  reason_code: string;
  count: number;
}

export interface AdminTrackingDiagnosticEvent {
  event_name: string;
  category: "lifecycle" | "ingestion" | "websocket" | "cleanup";
  severity: "info" | "warning" | "error";
  reason_code?: string | null;
  trip_ref?: string | null;
  participant_role?: string | null;
  detail_summary: string;
  occurred_at: string;
}

export interface AdminTrackingSessionChannel {
  trip_id: string;
  trip_status: string;
  tracking_status: string;
  freshness_status: string;
  age_seconds?: number | null;
  subscriber_count: number;
  updates_count: number;
}

export interface AdminTrackingHealth {
  overall_status: TrackingHealthOverallStatus;
  generated_at: string;
  freshness_threshold_seconds: number;
  in_progress_trips_count: number;
  active_sessions_count: number;
  paused_sessions_count: number;
  not_started_sessions_count: number;
  stopped_sessions_total: number;
  live_sessions_count: number;
  stale_sessions_count: number;
  awaiting_gps_sessions_count: number;
  total_active_ws_connections: number;
  active_ws_trip_channels: number;
  sessions_with_subscribers_count: number;
  sessions_without_subscribers_count: number;
  recent_gps_rejections_count: number;
  recent_ws_rejections_count: number;
  recent_ws_broadcast_failures_count: number;
  recent_cleanup_failures_count: number;
  gps_rejection_reasons: AdminTrackingReasonCount[];
  ws_rejection_reasons: AdminTrackingReasonCount[];
  active_session_channels: AdminTrackingSessionChannel[];
  recent_events: AdminTrackingDiagnosticEvent[];
  event_buffer_size: number;
  event_buffer_capacity: number;
  single_process_note: string;
}

export type TripSafetyIncidentType =
  | "sos_emergency"
  | "medical"
  | "vehicle_breakdown"
  | "safety_concern"
  | "route_deviation";

export interface TripSafetyReportPayload {
  incident_type: TripSafetyIncidentType;
  severity: "high" | "critical";
  description: string;
  latitude?: number | null;
  longitude?: number | null;
}

export interface TripSafetyIncident {
  id: string;
  trip_id: string;
  reporter_role: string;
  reporter_label: string;
  incident_type: TripSafetyIncidentType | string;
  severity: "high" | "critical" | string;
  description: string;
  latitude?: number | null;
  longitude?: number | null;
  status: "open" | "acknowledged" | "resolved" | string;
  admins_notified_count: number;
  acknowledged_at?: string | null;
  resolution_notes?: string | null;
  resolved_at?: string | null;
  created_at: string;
  notice: string;
}

// ==========================================
// Guided Presentation Demo Mode Types
// ==========================================

export type DemoJourneyStageKey =
  | "search"
  | "discover_match"
  | "match_and_accept"
  | "booking_confirmed"
  | "driver_accepted"
  | "pickup_arrival"
  | "start_trip"
  | "in_trip"
  | "completed";

export type DemoJourneyActionKey =
  | "find_shared_ride"
  | "accept_match"
  | "confirm_booking"
  | "driver_accept"
  | "simulate_arrival"
  | "start_ride"
  | "advance_trip"
  | "complete_ride"
  | "report_demo_safety"
  | "reset";

export interface DemoStageDefinition {
  index: number;
  key: DemoJourneyStageKey;
  title: string;
  short_label: string;
  summary: string;
}

export interface DemoPassengerInfo {
  id: string;
  name: string;
  role: string;
  pickup: string;
  destination: string;
  seats: number;
  luggage: string;
  solo_distance_km: number;
  solo_duration_min: number;
  solo_fare_inr: number;
  pooled_fare_inr: number;
  savings_inr: number;
  savings_pct: number;
  alighted?: boolean;
  is_demo: boolean;
}

export interface DemoDriverInfo {
  id: string;
  display_name: string;
  role_label: string;
  profile_summary: string;
  rating: number;
  rating_label: string;
  total_trips: number;
  license_status: string;
  pickup_bay: string;
  is_demo: boolean;
}

export interface DemoVehicleInfo {
  id: string;
  category: string;
  make_model: string;
  color: string;
  registration_number: string;
  fuel_type: string;
  passenger_seat_capacity: number;
  luggage_capacity: number;
  wheelchair_accessible: boolean;
  car_image: string;
  is_demo: boolean;
}

export interface DemoFareBreakdownRow {
  passenger_id: string;
  passenger_name: string;
  solo_distance_km: number;
  solo_duration_min: number;
  solo_fare: number;
  pooled_fare: number;
  savings_amount: number;
  savings_percentage: number;
  detour_km: number;
  allocation_ratio: number;
}

export interface DemoFareSummary {
  cab_category: string;
  total_pooled_distance_km: number;
  total_pooled_duration_min: number;
  total_pooled_fare: number;
  total_solo_sum: number;
  total_group_savings: number;
  average_savings_pct: number;
  allocation_reconciled: boolean;
  fare_model_description: string;
  passenger_breakdowns: DemoFareBreakdownRow[];
  currency_symbol: string;
  disclaimer: string;
}

export interface DemoBookingState {
  id: string;
  trip_id: string;
  ride_request_id: string;
  match_offer_id: string;
  status: string;
  trip_status: string;
  seats_allocated: number;
  solo_fare_inr: number;
  pooled_fare_inr: number;
  savings_amount_inr: number;
  savings_pct: number;
  origin_name: string;
  destination_name: string;
  scheduled_departure_at: string;
  estimated_arrival_at: string;
  driver: DemoDriverInfo | null;
  vehicle: DemoVehicleInfo | null;
  driver_acceptance_status: string;
  pickup_bay: string;
  stops: StopPoint[];
  co_passengers: {
    passenger_id: string;
    passenger_label: string;
    pickup_name: string;
    drop_name: string;
    seats_allocated: number;
    status: string;
  }[];
  is_demo: boolean;
}

export interface DemoSafetyReportItem {
  id: string;
  incident_type: string;
  severity: string;
  description: string;
  status: string;
  created_at: string;
  notice: string;
}

export interface DemoActivityLogItem {
  timestamp: string;
  stage: string;
  message: string;
}

export interface DemoStopPoint extends StopPoint {
  id: string;
  status: string;
}

export interface DemoJourneyState {
  is_demo: boolean;
  demo_banner: string;
  session_id: string;
  stage_index: number;
  stage_key: DemoJourneyStageKey;
  in_trip_step: number;
  total_stages: number;
  stages: DemoStageDefinition[];
  current_stage: DemoStageDefinition;
  next_recommended_action: {
    action: DemoJourneyActionKey;
    label: string;
  };
  scenario: {
    title: string;
    subtitle: string;
    passenger_a: DemoPassengerInfo;
    passenger_b: DemoPassengerInfo;
    corridor: {
      overlap_pct: number;
      match_score: number;
      detour_km: number;
      bearing_alignment_deg: number;
      total_pooled_distance_km: number;
      total_pooled_duration_min: number;
    };
  };
  driver: DemoDriverInfo;
  vehicle: DemoVehicleInfo;
  driver_acceptance_status: string;
  accepted_by_driver: boolean;
  pickup_confirmed: boolean;
  booking_status: string;
  trip_status: string;
  match_offer: NormalizedMatchOffer | null;
  booking: DemoBookingState | null;
  stops: DemoStopPoint[];
  live_location: LiveLocationPoint | null;
  route_progress: RouteProgressSnapshot | null;
  fare_summary: DemoFareSummary;
  safety_reports: DemoSafetyReportItem[];
  activity_log: DemoActivityLogItem[];
  updated_at: string;
}

export type DemoDriverAvailability = "available" | "on_trip" | "offline";

export interface DemoShowcaseExternal3DEmbed {
  provider: string;
  model_uid: string;
  model_title: string;
  author: string;
  license: string;
  source_url: string;
  embed_url: string;
}

export interface DemoShowcaseVehicle {
  id: string;
  make: string;
  model: string;
  make_model: string;
  year: number;
  color: string;
  paint_hex: string;
  registration_number: string;
  category: "Sedan" | "SUV" | "Hatchback" | string;
  fuel_type: string;
  seating_capacity: number;
  available_passenger_seats: number;
  luggage_capacity: number;
  image_url: string;
  model_3d_url: string;
  external_3d_embed?: DemoShowcaseExternal3DEmbed | null;
  specifications: string[];
  status: string;
  status_label: string;
  is_demo: boolean;
}

export interface DemoShowcaseDriver {
  id: string;
  full_name: string;
  initials: string;
  avatar_url?: string | null;
  rating: number;
  rating_label: string;
  total_trips: number;
  experience_years: number;
  languages: string[];
  availability_status: DemoDriverAvailability | string;
  availability_label: string;
  city: string;
  operating_area: string;
  verification_status: string;
  verification_label: string;
  contact_phone: string;
  contact_email: string;
  bio: string;
  safety_info: string[];
  vehicle: DemoShowcaseVehicle;
  is_demo: boolean;
}

export interface DemoDriversShowcaseResponse {
  is_demo: boolean;
  demo_notice: string;
  total_count: number;
  filtered_count: number;
  drivers: DemoShowcaseDriver[];
}



