"use client";

import React, {
  useState,
  useEffect,
  useCallback,
  useMemo,
  useRef,
  Suspense,
} from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { Header } from "@/components/Header";
import { OfferCard } from "@/components/OfferCard";
import { OfferDetailsModal } from "@/components/OfferDetailsModal";
import { AcceptOfferConfirmModal } from "@/components/AcceptOfferConfirmModal";
import { AuthGuard } from "@/components/AuthGuard";
import { api, ApiError } from "@/services/api";
import {
  MatchOfferRunResponse,
  NormalizedBookingDetail,
  NormalizedMatchOffer,
  NormalizedRideRequest,
} from "@/types";
import {
  formatLocalDateTime,
  getEffectiveOfferStatus,
  isRequestEligibleForMatching,
} from "@/utils/normalizedUtils";
import {
  Sparkles,
  RefreshCw,
  Play,
  AlertCircle,
  CheckCircle2,
  ArrowUpDown,
  Filter,
  PlusCircle,
  Info,
} from "lucide-react";

function MatchesContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlRequestId = searchParams.get("request_id");

  // User's persisted requests & active selection
  const [requests, setRequests] = useState<NormalizedRideRequest[]>([]);
  const [selectedRequestId, setSelectedRequestId] = useState<string>(
    urlRequestId || ""
  );
  const [urlTargetRequest, setUrlTargetRequest] =
    useState<NormalizedRideRequest | null>(null);
  const [requestsLoading, setRequestsLoading] = useState(true);

  // Persisted match offers & interaction states
  const [offers, setOffers] = useState<NormalizedMatchOffer[]>([]);
  const [offersLoading, setOffersLoading] = useState(true);
  const [includeExpired, setIncludeExpired] = useState(false);

  const [isRunningMatch, setIsRunningMatch] = useState(false);
  const [lastRunSummary, setLastRunSummary] =
    useState<MatchOfferRunResponse | null>(null);

  const [selectedOffer, setSelectedOffer] =
    useState<NormalizedMatchOffer | null>(null);
  const [inspectingOfferId, setInspectingOfferId] = useState<string | null>(
    null
  );
  const [invalidatingOfferId, setInvalidatingOfferId] = useState<string | null>(
    null
  );
  const [offerToAccept, setOfferToAccept] =
    useState<NormalizedMatchOffer | null>(null);
  const [isAcceptingOffer, setIsAcceptingOffer] = useState(false);
  const [acceptError, setAcceptError] = useState<string | null>(null);
  const [confirmedBooking, setConfirmedBooking] =
    useState<NormalizedBookingDetail | null>(null);

  // Banners & client-side filter/sort controls
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [sortBy, setSortBy] = useState<
    "score" | "fare" | "savings" | "detour"
  >("score");

  const runInFlightRef = useRef(false);
  const acceptInFlightRef = useRef(false);
  const autoTriggeredRequestRef = useRef<string | null>(null);
  const includeExpiredRef = useRef(includeExpired);

  const selectedRequest = useMemo(() => {
    if (!selectedRequestId) return null;
    return (
      requests.find((r) => r.id === selectedRequestId) ??
      (urlTargetRequest?.id === selectedRequestId ? urlTargetRequest : null)
    );
  }, [requests, selectedRequestId, urlTargetRequest]);

  // Fetch persisted match offers strictly belonging to the authenticated user
  const fetchPersistedOffers = useCallback(
    async (reqIdFilter?: string, includeExpiredFlag: boolean = includeExpiredRef.current) => {
      setOffersLoading(true);
      try {
        const rows = await api.listNormalizedMatchOffers({
          request_id: reqIdFilter || undefined,
          include_expired: includeExpiredFlag,
          limit: 50,
        });
        setOffers(rows);
        return rows;
      } catch (err) {
        const msg =
          err instanceof ApiError
            ? err.message
            : "Unable to retrieve persisted match offers.";
        setErrorBanner(msg);
        return [];
      } finally {
        setOffersLoading(false);
      }
    },
    []
  );

  // Load user's requests & persisted offers on mount / URL request_id change
  useEffect(() => {
    let active = true;

    async function initialize() {
      try {
        const list = await api.listNormalizedRideRequests({ limit: 50 });
        if (!active) return;
        setRequests(list);

        const targetId =
          urlRequestId ||
          list.find((r) => r.status === "active")?.id ||
          list[0]?.id ||
          "";
        setSelectedRequestId(targetId);

        let activeTarget: NormalizedRideRequest | null = null;
        if (urlRequestId) {
          activeTarget = await api.getNormalizedRideRequest(urlRequestId);
          if (!active) return;
          setUrlTargetRequest(activeTarget);
        } else {
          activeTarget = list.find((r) => r.id === targetId) ?? null;
          setUrlTargetRequest(null);
        }

        let persisted = await api.listNormalizedMatchOffers({
          request_id: targetId || undefined,
          include_expired: includeExpiredRef.current,
          limit: 50,
        });
        if (!active) return;

        if (
          urlRequestId &&
          activeTarget &&
          activeTarget.id === urlRequestId &&
          isRequestEligibleForMatching(activeTarget) &&
          persisted.length === 0 &&
          autoTriggeredRequestRef.current !== urlRequestId &&
          !runInFlightRef.current
        ) {
          autoTriggeredRequestRef.current = urlRequestId;
          runInFlightRef.current = true;
          try {
            const runResult = await api.runNormalizedMatching({
              request_id: urlRequestId,
              max_results: 10,
            });
            if (!active) return;
            setLastRunSummary(runResult);
            setSuccessBanner(
              runResult.offers_count > 0
                ? `Database matching complete: ${runResult.offers_count} persisted offer${
                    runResult.offers_count === 1 ? "" : "s"
                  } available.`
                : "Database matching complete: no compatible riders or shared trips met all constraints yet."
            );
            persisted = await api.listNormalizedMatchOffers({
              request_id: urlRequestId,
              include_expired: includeExpiredRef.current,
              limit: 50,
            });
          } finally {
            runInFlightRef.current = false;
          }
        }

        if (active) {
          setOffers(persisted);
          setErrorBanner(null);
        }
      } catch (err) {
        if (!active) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "Unable to load your ride requests or persisted offers.";
        setErrorBanner(msg);
        if (urlRequestId) setUrlTargetRequest(null);
      } finally {
        if (active) {
          setRequestsLoading(false);
          setOffersLoading(false);
        }
      }
    }

    void initialize();
    return () => {
      active = false;
    };
  }, [urlRequestId]);

  const handleRunMatching = useCallback(
    async (overrideRequestId?: string) => {
      const reqId = overrideRequestId || selectedRequestId;
      if (!reqId || runInFlightRef.current) return;

      runInFlightRef.current = true;
      setIsRunningMatch(true);
      setErrorBanner(null);
      setSuccessBanner(null);

      try {
        const runResult = await api.runNormalizedMatching({
          request_id: reqId,
          max_results: 10,
        });
        setLastRunSummary(runResult);
        setSuccessBanner(
          runResult.offers_count > 0
            ? `Database matching complete: ${runResult.offers_count} persisted offer${
                runResult.offers_count === 1 ? "" : "s"
              } available.`
            : "Database matching complete: no compatible riders or shared trips met all constraints yet."
        );
        await fetchPersistedOffers(reqId);
      } catch (err) {
        const msg =
          err instanceof ApiError
            ? err.message
            : "Database matching could not be executed for this request.";
        setErrorBanner(msg);
      } finally {
        runInFlightRef.current = false;
        setIsRunningMatch(false);
      }
    },
    [selectedRequestId, fetchPersistedOffers]
  );

  const handleInspectOffer = async (offerId: string) => {
    setInspectingOfferId(offerId);
    setErrorBanner(null);
    try {
      const fresh = await api.getNormalizedMatchOffer(offerId);
      setSelectedOffer(fresh);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to load match offer details.";
      setErrorBanner(msg);
    } finally {
      setInspectingOfferId(null);
    }
  };

  const handleInvalidateOffer = async (offerId: string) => {
    if (invalidatingOfferId) return;
    setInvalidatingOfferId(offerId);
    setErrorBanner(null);
    setSuccessBanner(null);

    try {
      const updated = await api.invalidateNormalizedMatchOffer(offerId, {
        reason: "Dismissed by commuter from matches view",
      });
      setOffers((prev) =>
        includeExpired
          ? prev.map((item) => (item.id === updated.id ? updated : item))
          : prev.filter((item) => item.id !== updated.id)
      );
      if (selectedOffer?.id === updated.id) {
        setSelectedOffer(updated);
      }
      setSuccessBanner("Match offer dismissed successfully.");
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Could not dismiss match offer.";
      setErrorBanner(msg);
    } finally {
      setInvalidatingOfferId(null);
    }
  };

  const handleRequestAccept = (offer: NormalizedMatchOffer) => {
    setSelectedOffer(null);
    setAcceptError(null);
    setOfferToAccept(offer);
  };

  const handleConfirmAccept = async (offerId: string) => {
    if (acceptInFlightRef.current) return;
    acceptInFlightRef.current = true;
    setIsAcceptingOffer(true);
    setAcceptError(null);
    setErrorBanner(null);

    try {
      const booking = await api.acceptNormalizedMatchOffer(offerId);
      setConfirmedBooking(booking);
      setOfferToAccept(null);
      setSuccessBanner(
        `Ride accepted! Booking ${booking.id} confirmed for ${booking.seats_allocated} seat(s).`
      );

      // Refresh offers, requests, and user bookings authoritatively from backend
      const [freshRequests] = await Promise.all([
        api.listNormalizedRideRequests({ limit: 50 }).catch(() => null),
        fetchPersistedOffers(selectedRequestId || undefined),
        api.listNormalizedBookings({ limit: 50 }).catch(() => []),
      ]);
      if (freshRequests) {
        setRequests(freshRequests);
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to complete offer acceptance. Please refresh matches and try again.";
      setAcceptError(msg);
      if (err instanceof ApiError && (err.status === 400 || err.status === 409)) {
        await fetchPersistedOffers(selectedRequestId || undefined);
      }
    } finally {
      acceptInFlightRef.current = false;
      setIsAcceptingOffer(false);
    }
  };

  const visibleOffers = useMemo(() => {
    const filtered = offers.filter((offer) => {
      if (statusFilter === "all") return true;
      return getEffectiveOfferStatus(offer) === statusFilter;
    });

    return [...filtered].sort((a, b) => {
      if (sortBy === "score") return b.match_score - a.match_score;
      if (sortBy === "fare")
        return a.estimated_pooled_fare_inr - b.estimated_pooled_fare_inr;
      if (sortBy === "savings")
        return b.estimated_savings_inr - a.estimated_savings_inr;
      return a.detour_km - b.detour_km;
    });
  }, [offers, statusFilter, sortBy]);

  const canRunSelected = isRequestEligibleForMatching(selectedRequest);

  return (
    <div className="max-w-6xl mx-auto space-y-6 text-[#111312]">
      <Header
        title="Corridor Match Offers"
        subtitle="Real database matching across active ride requests and shared trips. Persisted offers expire automatically if stale."
        actionButton={
          <button
            type="button"
            onClick={() => router.push("/book")}
            className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
          >
            <PlusCircle className="h-3.5 w-3.5" />
            New Ride Request
          </button>
        }
      />

      {/* Booking Confirmed Success Panel */}
      {confirmedBooking && (
        <div
          role="status"
          className="rounded-xl bg-[#ECF3F0] border border-[#14533C]/25 p-4 sm:p-5 flex flex-col md:flex-row md:items-center justify-between gap-4"
        >
          <div className="space-y-1">
            <p className="text-sm font-semibold text-[#111312] flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#14533C]" />
              Booking Confirmed ({confirmedBooking.status.toUpperCase()})
            </p>
            <p className="text-xs text-[#4B524E]">
              Booking <span className="font-mono font-semibold">{confirmedBooking.id}</span>{" "}
              &middot; {confirmedBooking.trip.origin_name || "Origin"} &rarr;{" "}
              {confirmedBooking.trip.destination_name || "Destination"} &middot;{" "}
              {confirmedBooking.seats_allocated} seat(s) &middot; Pooled Fare &#8377;
              {confirmedBooking.pooled_fare_inr}
            </p>
            <p className="text-xs text-[#6E7571]">
              Driver: {confirmedBooking.trip.driver.display_name} &middot;{" "}
              Vehicle: {confirmedBooking.trip.vehicle.make_model} (
              {confirmedBooking.trip.vehicle.category})
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() =>
                router.push(`/bookings/${encodeURIComponent(confirmedBooking.id)}`)
              }
              className="btn-primary px-4 py-2 text-xs"
            >
              View Booking Details
            </button>
            <button
              type="button"
              onClick={() =>
                router.push(
                  `/shared-trips/${encodeURIComponent(confirmedBooking.trip_id)}`
                )
              }
              className="btn-secondary px-3.5 py-2 text-xs"
            >
              Shared Trip View
            </button>
            <button
              type="button"
              onClick={() =>
                router.push(
                  `/trips?booking_id=${encodeURIComponent(confirmedBooking.id)}`
                )
              }
              className="btn-secondary px-3 py-2 text-xs"
            >
              My Bookings
            </button>
          </div>
        </div>
      )}

      {/* Feedback banners */}
      {successBanner && (
        <div
          role="status"
          className="rounded-xl bg-[#ECF3F0] border border-[#14533C]/25 p-3.5 text-xs font-medium text-[#14533C] flex items-center gap-2"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successBanner}</span>
        </div>
      )}

      {errorBanner && (
        <div
          role="alert"
          className="rounded-xl bg-[#FEF3F2] border border-[#B42318]/25 p-3.5 text-xs font-medium text-[#B42318] flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorBanner}</span>
        </div>
      )}

      {/* Request Selection & Match Execution Control Panel */}
      <section className="surface-card p-5 sm:p-6 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
          <div className="flex-1 space-y-1.5">
            <label
              htmlFor="request-selector"
              className="block text-xs font-semibold text-[#111312]"
            >
              Target Ride Request
            </label>
            <select
              id="request-selector"
              value={selectedRequestId}
              onChange={(e) => {
                const nextId = e.target.value;
                setSelectedRequestId(nextId);
                setLastRunSummary(null);
                void fetchPersistedOffers(nextId || undefined);
              }}
              disabled={requestsLoading}
              className="input-editorial p-2.5 text-xs sm:text-sm font-medium"
            >
              <option value="">All My Ride Requests (Persisted Offers)</option>
              {requests.map((req) => (
                <option key={req.id} value={req.id}>
                  [{req.status.toUpperCase()}]{" "}
                  {req.pickup_location?.name || req.pickup_location_id} &rarr;{" "}
                  {req.drop_location?.name || req.drop_location_id} (
                  {formatLocalDateTime(req.departure_at)})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => void handleRunMatching()}
              disabled={!canRunSelected || isRunningMatch || requestsLoading}
              className="btn-primary px-4 py-2.5 text-xs flex items-center gap-1.5 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {isRunningMatch
                ? "Running Database Match..."
                : "Run Database Matching"}
            </button>

            <button
              type="button"
              onClick={() =>
                void fetchPersistedOffers(selectedRequestId || undefined)
              }
              disabled={offersLoading}
              className="btn-secondary px-3.5 py-2.5 text-xs flex items-center gap-1.5"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${offersLoading ? "animate-spin" : ""}`}
              />
              Refresh
            </button>
          </div>
        </div>

        {/* Non-active request explanation */}
        {selectedRequest && !canRunSelected && (
          <div className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13] flex items-center gap-2">
            <Info className="h-4 w-4 text-[#9A5B13] shrink-0" />
            <span>
              Selected request is currently <strong>{selectedRequest.status}</strong>.
              Matching can only be run on <strong>active</strong> requests. You can
              still inspect previously persisted offers or create a new request on{" "}
              <button
                type="button"
                onClick={() => router.push("/book")}
                className="underline font-semibold"
              >
                Book a Ride
              </button>
              .
            </span>
          </div>
        )}

        {lastRunSummary && (
          <div className="text-xs font-medium text-[#4B524E] flex flex-wrap items-center gap-3 pt-1">
            <span>
              Last matching run: <strong>{lastRunSummary.offers_count}</strong>{" "}
              offer(s) returned
            </span>
            <span>&middot;</span>
            <span>
              <strong>{lastRunSummary.expired_stale_count}</strong> stale pending
              offer(s) expired
            </span>
          </div>
        )}

        {/* Filters & sorting bar */}
        <div className="pt-3 border-t border-[#E2E4E0] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#4B524E] mr-1">
              <Filter className="h-3.5 w-3.5" />
              Status:
            </span>
            {["all", "pending", "accepted", "expired", "rejected", "cancelled"].map(
              (st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setStatusFilter(st)}
                  aria-pressed={statusFilter === st}
                  className={`px-2.5 py-1 rounded-lg text-xs font-semibold capitalize border transition-colors ${
                    statusFilter === st
                      ? "bg-[#14533C] text-white border-[#14533C]"
                      : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
                  }`}
                >
                  {st}
                </button>
              )
            )}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-1.5 text-xs font-medium text-[#111312] cursor-pointer">
              <input
                type="checkbox"
                checked={includeExpired}
                onChange={(e) => {
                  const checked = e.target.checked;
                  includeExpiredRef.current = checked;
                  setIncludeExpired(checked);
                  void fetchPersistedOffers(
                    selectedRequestId || undefined,
                    checked
                  );
                }}
                className="h-3.5 w-3.5 rounded accent-[#14533C]"
              />
              Include expired &amp; dismissed
            </label>

            <label className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#111312]">
              <ArrowUpDown className="h-3.5 w-3.5 text-[#14533C]" />
              <select
                aria-label="Sort match offers"
                value={sortBy}
                onChange={(e) =>
                  setSortBy(
                    e.target.value as "score" | "fare" | "savings" | "detour"
                  )
                }
                className="rounded-lg border border-[#E2E4E0] px-2.5 py-1 text-xs font-medium bg-[#F7F7F5] text-[#111312]"
              >
                <option value="score">Highest Match Score</option>
                <option value="fare">Lowest Pooled Fare</option>
                <option value="savings">Highest Savings</option>
                <option value="detour">Shortest Detour</option>
              </select>
            </label>
          </div>
        </div>
      </section>

      {/* Offers Grid / Loading / Empty State */}
      {requestsLoading || offersLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {[1, 2].map((skeleton) => (
            <div
              key={skeleton}
              className="h-64 rounded-xl bg-[#EFEFED] border border-[#E2E4E0] animate-pulse"
            />
          ))}
        </div>
      ) : requests.length === 0 ? (
        <div className="surface-card p-8 sm:p-10 text-center space-y-3">
          <Sparkles className="h-8 w-8 text-[#14533C] mx-auto" />
          <h2 className="text-base font-semibold text-[#111312]">
            No normalized ride requests yet
          </h2>
          <p className="text-xs text-[#6E7571] max-w-md mx-auto">
            Create your first normalized ride request with pickup, drop-off, and
            departure constraints to discover real database match offers.
          </p>
          <button
            type="button"
            onClick={() => router.push("/book")}
            className="btn-primary px-5 py-2.5 text-xs inline-flex items-center gap-1.5"
          >
            <PlusCircle className="h-4 w-4" />
            Create Ride Request
          </button>
        </div>
      ) : visibleOffers.length === 0 ? (
        <div className="surface-card p-8 sm:p-10 text-center space-y-3">
          <Sparkles className="h-8 w-8 text-[#14533C] mx-auto" />
          <h2 className="text-base font-semibold text-[#111312]">
            No persisted match offers found
          </h2>
          <p className="text-xs text-[#6E7571] max-w-lg mx-auto">
            No database offers currently match your selected filters. Try running
            database matching on an active request, widening your time/detour
            parameters, or enabling expired &amp; dismissed history.
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
            {canRunSelected && (
              <button
                type="button"
                onClick={() => void handleRunMatching()}
                disabled={isRunningMatch}
                className="btn-primary px-4 py-2 text-xs flex items-center gap-1.5"
              >
                <Play className="h-3.5 w-3.5" />
                {isRunningMatch ? "Running..." : "Run Database Matching"}
              </button>
            )}
            <button
              type="button"
              onClick={() => router.push("/book")}
              className="btn-secondary px-4 py-2 text-xs"
            >
              Adjust Parameters on /book
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {visibleOffers.map((offer) => (
            <OfferCard
              key={offer.id}
              offer={offer}
              onInspect={handleInspectOffer}
              onInvalidate={handleInvalidateOffer}
              onAcceptRequest={handleRequestAccept}
              onViewBookings={() => router.push("/trips")}
              isInspecting={inspectingOfferId === offer.id}
              isInvalidating={invalidatingOfferId === offer.id}
              isAccepting={
                isAcceptingOffer && offerToAccept?.id === offer.id
              }
            />
          ))}
        </div>
      )}

      {/* Privacy-Safe Offer Details Modal */}
      <OfferDetailsModal
        offer={selectedOffer}
        isOpen={Boolean(selectedOffer)}
        onClose={() => setSelectedOffer(null)}
        onInvalidate={handleInvalidateOffer}
        onAcceptRequest={handleRequestAccept}
        onViewBookings={() => {
          setSelectedOffer(null);
          router.push("/trips");
        }}
        isInvalidating={Boolean(
          selectedOffer && invalidatingOfferId === selectedOffer.id
        )}
        isAccepting={Boolean(
          isAcceptingOffer && selectedOffer && offerToAccept?.id === selectedOffer.id
        )}
      />

      {/* Offer Acceptance Confirmation Dialog */}
      <AcceptOfferConfirmModal
        offer={offerToAccept}
        isOpen={Boolean(offerToAccept)}
        onClose={() => {
          if (!isAcceptingOffer) {
            setOfferToAccept(null);
            setAcceptError(null);
          }
        }}
        onConfirmAccept={(offerId) => void handleConfirmAccept(offerId)}
        onRefreshOffers={() => {
          setOfferToAccept(null);
          setAcceptError(null);
          void fetchPersistedOffers(selectedRequestId || undefined);
        }}
        isAccepting={isAcceptingOffer}
        errorMessage={acceptError}
      />
    </div>
  );
}

export default function MatchesPage() {
  return (
    <AuthGuard
      title="Sign In to Find Shared Rides"
      description="Authenticate your account to run corridor matching and inspect persisted database offers."
    >
      <Suspense
        fallback={
          <div className="p-10 text-center text-xs text-[#48594E]">
            Loading corridor match offers...
          </div>
        }
      >
        <MatchesContent />
      </Suspense>
    </AuthGuard>
  );
}
