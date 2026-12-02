import {
  Location,
  MatchCandidate,
  ConfirmedTrip,
  TripRequestFormInput,
  AnalyticsSummary,
  UserProfile,
  AuthResponse,
  SendCodeResponse,
  SmtpStatus,
  SmsStatus,
  PhoneSendCodeResponse,
  PhoneVerifyCodePayload,
  NormalizedRideRequestCreate,
  NormalizedRideRequest,
  NormalizedRideRequestStatus,
  MatchOfferRunRequest,
  MatchOfferRunResponse,
  NormalizedMatchOffer,
  NormalizedMatchOfferStatus,
  MatchOfferInvalidateRequest,
  NormalizedBookingDetail,
  NormalizedBookingStatus,
  BookingCancelRequest,
  SharedTripDetail,
  DriverProfileCreate,
  DriverProfileUpdate,
  DriverPrivateProfile,
  VehicleCreate,
  VehicleUpdate,
  VehicleOwner,
  DriverReviewActionRequest,
  VehicleReviewActionRequest,
  AdminDriverReviewItem,
  AdminVehicleReviewItem,
  DriverTripPublishCreate,
  DriverTripUpdate,
  DriverTripCancelRequest,
  DriverTripDetail,
  AdminPlatformAnalytics,
  AdminTripDetail,
  PaginatedAdminTrips,
  AdminTripCancelRequest,
  AdminUserItem,
  PaginatedAdminUsers,
  AdminUserSuspendRequest,
  AdminUserReactivateRequest,
  PaginatedAdminBookings,
  PaginatedAdminMatchOffers,
  AdminVehicleStatusRequest,
  UserNotification,
  PaginatedNotifications,
  UnreadNotificationCount,
  MarkAllNotificationsReadResponse,
  NotificationDeleteResponse,
  TripTrackingState,
  LocationUpdatePayload,
  AdminTrackingHealth,
  TripSafetyIncident,
  TripSafetyReportPayload,
  DemoJourneyActionKey,
  DemoJourneyState,
  DemoDriversShowcaseResponse,
} from "@/types";
import {
  buildTripTrackingWebSocketUrl,
  formatApiErrorMessage,
} from "@/utils/normalizedUtils";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000/api/v1";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return localStorage.getItem("rovana_token") || sessionStorage.getItem("rovana_token");
  } catch {
    return null;
  }
}

function notifySessionExpired() {
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem("rovana_token");
    localStorage.removeItem("rovana_user");
    sessionStorage.removeItem("rovana_token");
    sessionStorage.removeItem("rovana_user");
    window.dispatchEvent(new CustomEvent("rovana:auth-expired"));
  } catch {
    // ignore storage errors
  }
}

// Helper for fetch with automatic Bearer token injection and 401 session handling
async function apiFetch<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${endpoint}`;
  const token = getStoredToken();

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options?.headers as Record<string, string> | undefined),
  };

  if (token && !headers["Authorization"]) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(url, {
    ...options,
    headers,
  });

  if (!res.ok) {
    const errorBody = await res.json().catch(() => ({}));
    const detail = formatApiErrorMessage(errorBody.detail, res.status);

    // If session token is expired/invalid on a non-login endpoint, clear local auth state
    if (
      res.status === 401 &&
      !endpoint.startsWith("/auth/verify-code") &&
      !endpoint.startsWith("/auth/send-code") &&
      !endpoint.startsWith("/auth/resend-code") &&
      !endpoint.startsWith("/auth/phone/")
    ) {
      notifySessionExpired();
    }

    throw new ApiError(detail, res.status);
  }

  const data = (await res.json()) as T;
  const method = (options?.method || "GET").toUpperCase();
  if (method !== "GET" && !endpoint.startsWith("/notifications")) {
    emitNotificationsRefresh();
  }
  return data;
}

export const api = {
  async getLocations(): Promise<Location[]> {
    try {
      return await apiFetch<Location[]>("/locations");
    } catch {
      // Local fallback only for static geographic location directory
      return [
        { id: "csmt", name: "Chhatrapati Shivaji Maharaj Terminus (CSMT)", category: "Station", lat: 18.9401, lng: 72.8347, address: "Fort, South Mumbai", popular: true },
        { id: "dadar", name: "Dadar Central & Western Junction", category: "Station", lat: 19.0178, lng: 72.8478, address: "Dadar East/West Interchange", popular: true },
        { id: "bkc", name: "Bandra Kurla Complex (BKC)", category: "Business", lat: 19.0657, lng: 72.8687, address: "BKC Financial Hub, Bandra East", popular: true },
        { id: "bandra_stn", name: "Bandra Railway Station (Terminus)", category: "Station", lat: 19.0544, lng: 72.8402, address: "Bandra West/East", popular: true },
        { id: "airport_t2", name: "Chhatrapati Shivaji Maharaj Intl Airport (T2)", category: "Airport", lat: 19.0974, lng: 72.8744, address: "Sahar, Andheri East", popular: true },
        { id: "lower_parel", name: "Lower Parel (One World Center)", category: "Business", lat: 18.9953, lng: 72.8298, address: "Senapati Bapat Marg", popular: true },
        { id: "powai", name: "Powai (Hiranandani Gardens & IIT)", category: "Business", lat: 19.1176, lng: 72.9060, address: "Central Ave, Powai", popular: true },
        { id: "andheri_stn", name: "Andheri Railway Station & Metro", category: "Station", lat: 19.1197, lng: 72.8464, address: "Andheri West/East", popular: true },
        { id: "vashi_navi_mumbai", name: "Vashi Station & Commercial Hub", category: "Station", lat: 19.0645, lng: 72.9984, address: "Sector 30A, Vashi", popular: true }
      ];
    }
  },

  async createTripRequest(payload: TripRequestFormInput): Promise<{ id: string; status: string }> {
    return await apiFetch<{ id: string; status: string }>("/trips/requests", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async runMatching(payload: { request_id?: string; custom_request?: TripRequestFormInput }): Promise<MatchCandidate[]> {
    return await apiFetch<MatchCandidate[]>("/matches/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async getMatches(): Promise<MatchCandidate[]> {
    return await apiFetch<MatchCandidate[]>("/matches");
  },

  async getMatchById(matchId: string): Promise<MatchCandidate> {
    return await apiFetch<MatchCandidate>(`/matches/${matchId}`);
  },

  async acceptMatch(matchId: string): Promise<ConfirmedTrip> {
    return await apiFetch<ConfirmedTrip>(`/matches/${matchId}/accept`, {
      method: "POST",
    });
  },

  async rejectMatch(matchId: string): Promise<{ status: string; message: string; remaining_alternatives_count: number }> {
    return await apiFetch<{ status: string; message: string; remaining_alternatives_count: number }>(`/matches/${matchId}/reject`, {
      method: "POST",
    });
  },

  async getTrips(statusFilter?: string): Promise<ConfirmedTrip[]> {
    const query = statusFilter ? `?status_filter=${statusFilter}` : "";
    return await apiFetch<ConfirmedTrip[]>(`/trips${query}`);
  },

  async getTripById(tripId: string): Promise<ConfirmedTrip> {
    return await apiFetch<ConfirmedTrip>(`/trips/${tripId}`);
  },

  async cancelTrip(tripId: string, reason?: string): Promise<ConfirmedTrip> {
    return await apiFetch<ConfirmedTrip>(`/trips/${tripId}/cancel`, {
      method: "POST",
      body: JSON.stringify({ reason: reason || "User initiated cancellation" }),
    });
  },

  async getAnalyticsSummary(): Promise<AnalyticsSummary> {
    return await apiFetch<AnalyticsSummary>("/analytics/summary");
  },

  async runSimulationReset(): Promise<{
    status: string;
    simulation_seed: number;
    execution_time_ms: number;
    total_requests_processed: number;
    matches_generated: number;
    match_success_rate: string;
    total_savings_generated_inr: string;
    message: string;
  }> {
    return await apiFetch("/analytics/demo/reset", {
      method: "POST",
    });
  },

  /* ================= AUTHENTICATION & EMAIL VERIFICATION ================= */
  async sendAuthCode(email: string, verificationType: "signup" | "login" = "signup"): Promise<SendCodeResponse> {
    return await apiFetch<SendCodeResponse>("/auth/send-code", {
      method: "POST",
      body: JSON.stringify({
        email: email.trim().toLowerCase(),
        verification_type: verificationType,
      }),
    });
  },

  async resendAuthCode(email: string, verificationType: "signup" | "login" = "signup"): Promise<SendCodeResponse> {
    return await apiFetch<SendCodeResponse>("/auth/resend-code", {
      method: "POST",
      body: JSON.stringify({
        email: email.trim().toLowerCase(),
        verification_type: verificationType,
      }),
    });
  },

  async verifyAuthCode(email: string, code: string, fullName?: string): Promise<AuthResponse> {
    return await apiFetch<AuthResponse>("/auth/verify-code", {
      method: "POST",
      body: JSON.stringify({
        email: email.trim().toLowerCase(),
        code: code.trim(),
        full_name: fullName?.trim() || "Rovana Traveler",
      }),
    });
  },

  async getCurrentUser(): Promise<{ authenticated: boolean; user?: UserProfile }> {
    return await apiFetch<{ authenticated: boolean; user?: UserProfile }>("/auth/me");
  },

  async getSmtpStatus(): Promise<SmtpStatus> {
    return await apiFetch<SmtpStatus>("/auth/smtp-status");
  },

  async getSmsStatus(): Promise<SmsStatus> {
    return await apiFetch<SmsStatus>("/auth/sms-status");
  },

  async sendPhoneAuthCode(
    countryCode: string,
    phoneNumber: string,
    verificationType: "signup" | "login" = "signup"
  ): Promise<PhoneSendCodeResponse> {
    return await apiFetch<PhoneSendCodeResponse>("/auth/phone/send-code", {
      method: "POST",
      body: JSON.stringify({
        country_code: countryCode.trim(),
        phone_number: phoneNumber.trim(),
        verification_type: verificationType,
      }),
    });
  },

  async resendPhoneAuthCode(
    countryCode: string,
    phoneNumber: string,
    verificationType: "signup" | "login" = "signup"
  ): Promise<PhoneSendCodeResponse> {
    return await apiFetch<PhoneSendCodeResponse>("/auth/phone/resend-code", {
      method: "POST",
      body: JSON.stringify({
        country_code: countryCode.trim(),
        phone_number: phoneNumber.trim(),
        verification_type: verificationType,
      }),
    });
  },

  async verifyPhoneAuthCode(
    payload: PhoneVerifyCodePayload
  ): Promise<AuthResponse> {
    return await apiFetch<AuthResponse>("/auth/phone/verify-code", {
      method: "POST",
      body: JSON.stringify({
        country_code: payload.country_code.trim(),
        phone_number: payload.phone_number.trim(),
        code: payload.code.trim(),
        full_name: payload.full_name?.trim() || undefined,
        email: payload.email?.trim() ? payload.email.trim().toLowerCase() : undefined,
        verification_type: payload.verification_type,
      }),
    });
  },

  /* ================= NORMALIZED PHASE 3A RIDE REQUESTS & MATCH OFFERS ================= */
  async createNormalizedRideRequest(
    payload: NormalizedRideRequestCreate
  ): Promise<NormalizedRideRequest> {
    return await apiFetch<NormalizedRideRequest>("/ride-requests", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async listNormalizedRideRequests(params?: {
    status?: NormalizedRideRequestStatus | string;
    limit?: number;
    offset?: number;
  }): Promise<NormalizedRideRequest[]> {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<NormalizedRideRequest[]>(
      `/ride-requests${qs ? `?${qs}` : ""}`
    );
  },

  async getNormalizedRideRequest(
    requestId: string
  ): Promise<NormalizedRideRequest> {
    return await apiFetch<NormalizedRideRequest>(
      `/ride-requests/${encodeURIComponent(requestId)}`
    );
  },

  async runNormalizedMatching(
    payload: MatchOfferRunRequest
  ): Promise<MatchOfferRunResponse> {
    return await apiFetch<MatchOfferRunResponse>("/match-offers/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async listNormalizedMatchOffers(params?: {
    request_id?: string;
    status?: NormalizedMatchOfferStatus | string;
    include_expired?: boolean;
    limit?: number;
    offset?: number;
  }): Promise<NormalizedMatchOffer[]> {
    const search = new URLSearchParams();
    if (params?.request_id) search.set("request_id", params.request_id);
    if (params?.status) search.set("status", params.status);
    if (typeof params?.include_expired === "boolean") {
      search.set("include_expired", String(params.include_expired));
    }
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<NormalizedMatchOffer[]>(
      `/match-offers${qs ? `?${qs}` : ""}`
    );
  },

  async getNormalizedMatchOffer(
    offerId: string
  ): Promise<NormalizedMatchOffer> {
    return await apiFetch<NormalizedMatchOffer>(
      `/match-offers/${encodeURIComponent(offerId)}`
    );
  },

  async invalidateNormalizedMatchOffer(
    offerId: string,
    payload?: MatchOfferInvalidateRequest
  ): Promise<NormalizedMatchOffer> {
    return await apiFetch<NormalizedMatchOffer>(
      `/match-offers/${encodeURIComponent(offerId)}/invalidate`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    );
  },

  /* ================= NORMALIZED PHASE 3B BOOKINGS & SHARED TRIPS ================= */
  async acceptNormalizedMatchOffer(
    offerId: string
  ): Promise<NormalizedBookingDetail> {
    return await apiFetch<NormalizedBookingDetail>(
      `/match-offers/${encodeURIComponent(offerId)}/accept`,
      {
        method: "POST",
      }
    );
  },

  async listNormalizedBookings(params?: {
    status?: NormalizedBookingStatus | string;
    limit?: number;
    offset?: number;
  }): Promise<NormalizedBookingDetail[]> {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<NormalizedBookingDetail[]>(
      `/bookings${qs ? `?${qs}` : ""}`
    );
  },

  async getNormalizedBooking(
    bookingId: string
  ): Promise<NormalizedBookingDetail> {
    return await apiFetch<NormalizedBookingDetail>(
      `/bookings/${encodeURIComponent(bookingId)}`
    );
  },

  async cancelNormalizedBooking(
    bookingId: string,
    payload?: BookingCancelRequest
  ): Promise<NormalizedBookingDetail> {
    return await apiFetch<NormalizedBookingDetail>(
      `/bookings/${encodeURIComponent(bookingId)}/cancel`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    );
  },

  async getNormalizedSharedTrip(tripId: string): Promise<SharedTripDetail> {
    return await apiFetch<SharedTripDetail>(
      `/shared-trips/${encodeURIComponent(tripId)}`
    );
  },

  /* ================= NORMALIZED PHASE 3C DRIVER, VEHICLE & PUBLISHING ================= */
  async createDriverProfile(
    payload: DriverProfileCreate
  ): Promise<DriverPrivateProfile> {
    return await apiFetch<DriverPrivateProfile>("/drivers", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async getMyDriverProfile(): Promise<DriverPrivateProfile> {
    return await apiFetch<DriverPrivateProfile>("/drivers/me");
  },

  async updateMyDriverProfile(
    payload: DriverProfileUpdate
  ): Promise<DriverPrivateProfile> {
    return await apiFetch<DriverPrivateProfile>("/drivers/me", {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  async registerVehicle(payload: VehicleCreate): Promise<VehicleOwner> {
    return await apiFetch<VehicleOwner>("/vehicles", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async listMyVehicles(): Promise<VehicleOwner[]> {
    return await apiFetch<VehicleOwner[]>("/vehicles");
  },

  async getMyVehicle(vehicleId: string): Promise<VehicleOwner> {
    return await apiFetch<VehicleOwner>(
      `/vehicles/${encodeURIComponent(vehicleId)}`
    );
  },

  async updateMyVehicle(
    vehicleId: string,
    payload: VehicleUpdate
  ): Promise<VehicleOwner> {
    return await apiFetch<VehicleOwner>(
      `/vehicles/${encodeURIComponent(vehicleId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    );
  },

  async adminListDrivers(
    verificationStatusOrOptions?:
      | string
      | {
          verification_status?: string;
          approval_state?: string;
          q?: string;
        }
  ): Promise<AdminDriverReviewItem[]> {
    const search = new URLSearchParams();
    if (typeof verificationStatusOrOptions === "string") {
      if (verificationStatusOrOptions) {
        search.set("verification_status", verificationStatusOrOptions);
      }
    } else if (verificationStatusOrOptions) {
      if (verificationStatusOrOptions.verification_status) {
        search.set(
          "verification_status",
          verificationStatusOrOptions.verification_status
        );
      }
      if (verificationStatusOrOptions.approval_state) {
        search.set(
          "approval_state",
          verificationStatusOrOptions.approval_state
        );
      }
      if (verificationStatusOrOptions.q) {
        search.set("q", verificationStatusOrOptions.q);
      }
    }
    const qs = search.toString();
    return await apiFetch<AdminDriverReviewItem[]>(
      `/admin/fleet/drivers${qs ? `?${qs}` : ""}`
    );
  },

  async adminGetDriverDetail(
    driverId: string
  ): Promise<AdminDriverReviewItem> {
    return await apiFetch<AdminDriverReviewItem>(
      `/admin/fleet/drivers/${encodeURIComponent(driverId)}`
    );
  },

  async adminReviewDriver(
    driverId: string,
    payload: DriverReviewActionRequest
  ): Promise<AdminDriverReviewItem> {
    return await apiFetch<AdminDriverReviewItem>(
      `/admin/fleet/drivers/${encodeURIComponent(driverId)}/review`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async adminListVehicles(
    verificationStatusOrOptions?:
      | string
      | {
          verification_status?: string;
          vehicle_status?: string;
          q?: string;
        }
  ): Promise<AdminVehicleReviewItem[]> {
    const search = new URLSearchParams();
    if (typeof verificationStatusOrOptions === "string") {
      if (verificationStatusOrOptions) {
        search.set("verification_status", verificationStatusOrOptions);
      }
    } else if (verificationStatusOrOptions) {
      if (verificationStatusOrOptions.verification_status) {
        search.set(
          "verification_status",
          verificationStatusOrOptions.verification_status
        );
      }
      if (verificationStatusOrOptions.vehicle_status) {
        search.set(
          "vehicle_status",
          verificationStatusOrOptions.vehicle_status
        );
      }
      if (verificationStatusOrOptions.q) {
        search.set("q", verificationStatusOrOptions.q);
      }
    }
    const qs = search.toString();
    return await apiFetch<AdminVehicleReviewItem[]>(
      `/admin/fleet/vehicles${qs ? `?${qs}` : ""}`
    );
  },

  async adminGetVehicleDetail(
    vehicleId: string
  ): Promise<AdminVehicleReviewItem> {
    return await apiFetch<AdminVehicleReviewItem>(
      `/admin/fleet/vehicles/${encodeURIComponent(vehicleId)}`
    );
  },

  async adminReviewVehicle(
    vehicleId: string,
    payload: VehicleReviewActionRequest
  ): Promise<AdminVehicleReviewItem> {
    return await apiFetch<AdminVehicleReviewItem>(
      `/admin/fleet/vehicles/${encodeURIComponent(vehicleId)}/review`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async adminUpdateVehicleStatus(
    vehicleId: string,
    payload: AdminVehicleStatusRequest
  ): Promise<AdminVehicleReviewItem> {
    return await apiFetch<AdminVehicleReviewItem>(
      `/admin/fleet/vehicles/${encodeURIComponent(vehicleId)}/status`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async publishDriverTrip(
    payload: DriverTripPublishCreate
  ): Promise<DriverTripDetail> {
    return await apiFetch<DriverTripDetail>("/driver-trips", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async listDriverTrips(params?: {
    status?: string;
    limit?: number;
    offset?: number;
  }): Promise<DriverTripDetail[]> {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<DriverTripDetail[]>(
      `/driver-trips${qs ? `?${qs}` : ""}`
    );
  },

  async getDriverTrip(tripId: string): Promise<DriverTripDetail> {
    return await apiFetch<DriverTripDetail>(
      `/driver-trips/${encodeURIComponent(tripId)}`
    );
  },

  async updateDriverTrip(
    tripId: string,
    payload: DriverTripUpdate
  ): Promise<DriverTripDetail> {
    return await apiFetch<DriverTripDetail>(
      `/driver-trips/${encodeURIComponent(tripId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    );
  },

  async cancelDriverTrip(
    tripId: string,
    payload?: DriverTripCancelRequest
  ): Promise<DriverTripDetail> {
    return await apiFetch<DriverTripDetail>(
      `/driver-trips/${encodeURIComponent(tripId)}/cancel`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    );
  },

  async startDriverTrip(tripId: string): Promise<DriverTripDetail> {
    return await apiFetch<DriverTripDetail>(
      `/driver-trips/${encodeURIComponent(tripId)}/start`,
      { method: "POST" }
    );
  },

  async completeDriverTrip(tripId: string): Promise<DriverTripDetail> {
    return await apiFetch<DriverTripDetail>(
      `/driver-trips/${encodeURIComponent(tripId)}/complete`,
      { method: "POST" }
    );
  },

  /* ================= PHASE 4A ADMIN OPERATIONS & PLATFORM OVERSIGHT ================= */
  async adminGetPlatformAnalytics(): Promise<AdminPlatformAnalytics> {
    return await apiFetch<AdminPlatformAnalytics>("/admin/analytics");
  },

  async adminListTrips(params?: {
    status?: string;
    departure_date?: string;
    q?: string;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedAdminTrips> {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (params?.departure_date) search.set("departure_date", params.departure_date);
    if (params?.q) search.set("q", params.q);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<PaginatedAdminTrips>(`/admin/trips${qs ? `?${qs}` : ""}`);
  },

  async adminGetTripDetail(tripId: string): Promise<AdminTripDetail> {
    return await apiFetch<AdminTripDetail>(
      `/admin/trips/${encodeURIComponent(tripId)}`
    );
  },

  async adminCancelTrip(
    tripId: string,
    payload: AdminTripCancelRequest
  ): Promise<AdminTripDetail> {
    return await apiFetch<AdminTripDetail>(
      `/admin/trips/${encodeURIComponent(tripId)}/cancel`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async adminListUsers(params?: {
    role?: string;
    is_active?: boolean;
    q?: string;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedAdminUsers> {
    const search = new URLSearchParams();
    if (params?.role) search.set("role", params.role);
    if (typeof params?.is_active === "boolean") {
      search.set("is_active", String(params.is_active));
    }
    if (params?.q) search.set("q", params.q);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<PaginatedAdminUsers>(`/admin/users${qs ? `?${qs}` : ""}`);
  },

  async adminSuspendUser(
    userId: string,
    payload: AdminUserSuspendRequest
  ): Promise<AdminUserItem> {
    return await apiFetch<AdminUserItem>(
      `/admin/users/${encodeURIComponent(userId)}/suspend`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async adminReactivateUser(
    userId: string,
    payload?: AdminUserReactivateRequest
  ): Promise<AdminUserItem> {
    return await apiFetch<AdminUserItem>(
      `/admin/users/${encodeURIComponent(userId)}/reactivate`,
      {
        method: "POST",
        body: JSON.stringify(payload ?? {}),
      }
    );
  },

  async adminListBookings(params?: {
    status?: string;
    trip_id?: string;
    q?: string;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedAdminBookings> {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (params?.trip_id) search.set("trip_id", params.trip_id);
    if (params?.q) search.set("q", params.q);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<PaginatedAdminBookings>(
      `/admin/bookings${qs ? `?${qs}` : ""}`
    );
  },

  async adminListMatchOffers(params?: {
    status?: string;
    include_expired?: boolean;
    q?: string;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedAdminMatchOffers> {
    const search = new URLSearchParams();
    if (params?.status) search.set("status", params.status);
    if (typeof params?.include_expired === "boolean") {
      search.set("include_expired", String(params.include_expired));
    }
    if (params?.q) search.set("q", params.q);
    if (typeof params?.limit === "number") search.set("limit", String(params.limit));
    if (typeof params?.offset === "number") search.set("offset", String(params.offset));
    const qs = search.toString();
    return await apiFetch<PaginatedAdminMatchOffers>(
      `/admin/match-offers${qs ? `?${qs}` : ""}`
    );
  },

  async adminGetTrackingHealth(): Promise<AdminTrackingHealth> {
    return await apiFetch<AdminTrackingHealth>("/admin/tracking/health");
  },

  // ==========================================
  // Phase 4B: Persistent Notifications API
  // ==========================================

  async listNotifications(params?: {
    is_read?: boolean;
    category?: string;
    include_archived?: boolean;
    limit?: number;
    offset?: number;
  }): Promise<PaginatedNotifications> {
    const query = new URLSearchParams();
    if (typeof params?.is_read === "boolean") {
      query.set("is_read", String(params.is_read));
    }
    if (params?.category) {
      query.set("category", params.category);
    }
    if (typeof params?.include_archived === "boolean") {
      query.set("include_archived", String(params.include_archived));
    }
    if (typeof params?.limit === "number") {
      query.set("limit", String(params.limit));
    }
    if (typeof params?.offset === "number") {
      query.set("offset", String(params.offset));
    }
    const qs = query.toString();
    return await apiFetch<PaginatedNotifications>(
      `/notifications${qs ? `?${qs}` : ""}`
    );
  },

  async getUnreadNotificationCount(): Promise<UnreadNotificationCount> {
    return await apiFetch<UnreadNotificationCount>("/notifications/unread-count");
  },

  async markNotificationRead(notificationId: string): Promise<UserNotification> {
    return await apiFetch<UserNotification>(
      `/notifications/${encodeURIComponent(notificationId)}/read`,
      { method: "POST" }
    );
  },

  async markAllNotificationsRead(): Promise<MarkAllNotificationsReadResponse> {
    return await apiFetch<MarkAllNotificationsReadResponse>(
      "/notifications/read-all",
      { method: "POST" }
    );
  },

  async deleteNotification(
    notificationId: string
  ): Promise<NotificationDeleteResponse> {
    return await apiFetch<NotificationDeleteResponse>(
      `/notifications/${encodeURIComponent(notificationId)}`,
      { method: "DELETE" }
    );
  },

  // ==========================================
  // Phase 5A: Live GPS Tracking API
  // ==========================================

  async getTripTracking(tripId: string): Promise<TripTrackingState> {
    return await apiFetch<TripTrackingState>(
      `/trips/${encodeURIComponent(tripId)}/tracking`
    );
  },

  async startTripTracking(tripId: string): Promise<TripTrackingState> {
    return await apiFetch<TripTrackingState>(
      `/trips/${encodeURIComponent(tripId)}/tracking/start`,
      { method: "POST" }
    );
  },

  async pauseTripTracking(tripId: string): Promise<TripTrackingState> {
    return await apiFetch<TripTrackingState>(
      `/trips/${encodeURIComponent(tripId)}/tracking/pause`,
      { method: "POST" }
    );
  },

  async stopTripTracking(
    tripId: string,
    reason?: string
  ): Promise<TripTrackingState> {
    return await apiFetch<TripTrackingState>(
      `/trips/${encodeURIComponent(tripId)}/tracking/stop`,
      {
        method: "POST",
        body: JSON.stringify(reason ? { reason } : {}),
      }
    );
  },

  async sendTripLocationUpdate(
    tripId: string,
    payload: LocationUpdatePayload
  ): Promise<TripTrackingState> {
    return await apiFetch<TripTrackingState>(
      `/trips/${encodeURIComponent(tripId)}/tracking/location`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async logoutSession(explicitToken?: string): Promise<void> {
    const hdrs = explicitToken
      ? { Authorization: `Bearer ${explicitToken}` }
      : undefined;
    await apiFetch<{ success: boolean }>("/auth/logout", {
      method: "POST",
      headers: hdrs,
    });
  },

  async reportTripEmergency(
    tripId: string,
    payload: TripSafetyReportPayload
  ): Promise<TripSafetyIncident> {
    return await apiFetch<TripSafetyIncident>(
      `/shared-trips/${encodeURIComponent(tripId)}/emergency`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    );
  },

  async getDemoJourneyState(sessionId?: string): Promise<DemoJourneyState> {
    const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
    return await apiFetch<DemoJourneyState>(`/demo-journey/state${query}`);
  },

  async runDemoJourneyAction(payload: {
    session_id?: string;
    action: DemoJourneyActionKey;
    safety_note?: string;
  }): Promise<DemoJourneyState> {
    return await apiFetch<DemoJourneyState>("/demo-journey/action", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  async getDemoDrivers(params?: {
    search?: string;
    availability?: string;
    category?: string;
  }): Promise<DemoDriversShowcaseResponse> {
    const qs = new URLSearchParams();
    if (params?.search) qs.set("search", params.search);
    if (params?.availability) qs.set("availability", params.availability);
    if (params?.category) qs.set("category", params.category);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return await apiFetch<DemoDriversShowcaseResponse>(`/demo-journey/drivers${suffix}`);
  },
};

export function getStoredAuthToken(): string | null {
  return getStoredToken();
}

export function getTrackingWebSocketUrl(tripId: string): string {
  return buildTripTrackingWebSocketUrl(API_BASE_URL, tripId);
}

export function emitNotificationsRefresh(): void {
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new CustomEvent("rovana:notifications-refresh"));
  }
}
