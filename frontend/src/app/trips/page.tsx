"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Header } from "@/components/Header";
import { AuthGuard } from "@/components/AuthGuard";
import { CancelBookingModal } from "@/components/CancelBookingModal";
import { StatusPill } from "@/components/StatusPill";
import { api, ApiError } from "@/services/api";
import { NormalizedBookingDetail } from "@/types";
import {
  BookingLifecycleGroup,
  classifyBookingLifecycleGroup,
  formatLocalDateTime,
  projectBookingForSafeDisplay,
} from "@/utils/normalizedUtils";
import {
  CalendarCheck,
  Clock,
  MapPin,
  Car,
  User,
  XCircle,
  CheckCircle2,
  AlertCircle,
  Eye,
  ArrowRight,
  RefreshCw,
  ExternalLink,
} from "lucide-react";

type BookingTabKey = BookingLifecycleGroup | "all";

const TAB_CONFIG: Array<{ key: BookingTabKey; label: string }> = [
  { key: "confirmed", label: "Confirmed" },
  { key: "active", label: "Active" },
  { key: "completed", label: "Completed" },
  { key: "cancelled", label: "Cancelled" },
  { key: "all", label: "All" },
];

function MyBookingsContent() {
  const searchParams = useSearchParams();
  const highlightedBookingId = searchParams.get("booking_id");

  const [bookings, setBookings] = useState<NormalizedBookingDetail[]>([]);
  const [activeTab, setActiveTab] = useState<BookingTabKey>(() =>
    highlightedBookingId ? "all" : "confirmed"
  );
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  const [cancelTarget, setCancelTarget] =
    useState<NormalizedBookingDetail | null>(null);
  const [isCancelling, setIsCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);

  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const cancelInFlightRef = useRef(false);

  const refreshBookings = useCallback(async () => {
    setRefreshing(true);
    setActionError(null);
    try {
      const list = await api.listNormalizedBookings({ limit: 50 });
      setBookings(list);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to load your bookings from the server.";
      setActionError(msg);
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .listNormalizedBookings({ limit: 50 })
      .then((list) => {
        if (!active) return;
        setBookings(list);
        setActionError(null);
      })
      .catch((err) => {
        if (!active) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "Failed to load your bookings.";
        setActionError(msg);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleConfirmCancel = async (bookingId: string, reason: string) => {
    if (cancelInFlightRef.current) return;
    cancelInFlightRef.current = true;
    setIsCancelling(true);
    setCancelError(null);
    setActionError(null);
    setActionNotice(null);

    try {
      const cancelled = await api.cancelNormalizedBooking(bookingId, { reason });
      setCancelTarget(null);
      setActionNotice(
        `Booking ${cancelled.id} cancelled and ${cancelled.seats_allocated} seat(s) released back to trip inventory.`
      );

      // Refresh authoritative bookings, parent shared trip, and match offers
      const [freshBookings] = await Promise.all([
        api.listNormalizedBookings({ limit: 50 }).catch(() => null),
        api.getNormalizedSharedTrip(cancelled.trip_id).catch(() => null),
        api.listNormalizedMatchOffers({ include_expired: true }).catch(() => []),
      ]);
      if (freshBookings) {
        setBookings(freshBookings);
      } else {
        setBookings((prev) =>
          prev.map((b) => (b.id === cancelled.id ? cancelled : b))
        );
      }
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to cancel booking. Refresh and verify booking status.";
      setCancelError(msg);
      if (err instanceof ApiError && err.status === 409) {
        await refreshBookings();
      }
    } finally {
      cancelInFlightRef.current = false;
      setIsCancelling(false);
    }
  };

  const tabCounts = useMemo(() => {
    const counts: Record<BookingTabKey, number> = {
      confirmed: 0,
      active: 0,
      completed: 0,
      cancelled: 0,
      all: bookings.length,
    };
    for (const booking of bookings) {
      const group = classifyBookingLifecycleGroup(booking);
      counts[group] += 1;
    }
    return counts;
  }, [bookings]);

  const filteredBookings = useMemo(() => {
    if (activeTab === "all") return bookings;
    return bookings.filter(
      (b) => classifyBookingLifecycleGroup(b) === activeTab
    );
  }, [bookings, activeTab]);

  return (
    <div className="max-w-6xl mx-auto space-y-6 text-[#111312]">
      <Header
        title="My Bookings"
        subtitle="Manage your confirmed shared rides, inspect trip seats and stops, or cancel eligible bookings."
        actionButton={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void refreshBookings()}
              disabled={refreshing || loading}
              className="btn-secondary px-3.5 py-2 text-xs"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${
                  refreshing || loading ? "animate-spin" : ""
                }`}
              />
              Refresh
            </button>
            <Link href="/matches" className="btn-primary px-4 py-2 text-xs">
              <Car className="h-4 w-4" />
              Find Shared Rides
            </Link>
          </div>
        }
      />

      {highlightedBookingId && (
        <div className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-3.5 text-xs flex flex-wrap items-center justify-between gap-2">
          <span className="font-semibold text-[#14533C]">
            Viewing booking reference{" "}
            <strong className="font-mono">{highlightedBookingId}</strong>
          </span>
          <Link
            href={`/bookings/${encodeURIComponent(highlightedBookingId)}`}
            className="btn-primary px-3 py-1.5 text-xs"
          >
            Open Full Booking Details
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      {actionNotice && (
        <div
          role="status"
          className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-4 text-[#14533C] flex items-center justify-between text-xs"
        >
          <div className="flex items-center gap-2 font-semibold">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{actionNotice}</span>
          </div>
          <button
            type="button"
            onClick={() => setActionNotice(null)}
            className="font-semibold hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] p-4 text-[#B42318] flex flex-wrap items-center justify-between gap-2 text-xs"
        >
          <div className="flex items-center gap-2 font-semibold">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{actionError}</span>
          </div>
          <button
            type="button"
            onClick={() => void refreshBookings()}
            className="font-semibold underline"
          >
            Retry
          </button>
        </div>
      )}

      {/* Lifecycle Tabs */}
      <div
        role="tablist"
        aria-label="Booking lifecycle status filter"
        className="flex flex-wrap items-center gap-2 border-b border-[#E2E4E0] pb-3"
      >
        {TAB_CONFIG.map((tab) => {
          const isSelected = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={isSelected}
              onClick={() => setActiveTab(tab.key)}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold transition-colors ${
                isSelected
                  ? "bg-[#14533C] text-white"
                  : "bg-white text-[#4B524E] border border-[#E2E4E0] hover:bg-[#EFEFED] hover:text-[#111312]"
              }`}
            >
              <span>{tab.label}</span>
              <span
                className={`px-1.5 py-0.5 rounded text-[11px] ${
                  isSelected
                    ? "bg-white/20 text-white"
                    : "bg-[#F7F7F5] text-[#4B524E]"
                }`}
              >
                {tabCounts[tab.key]}
              </span>
            </button>
          );
        })}
      </div>

      {/* Content */}
      {loading ? (
        <div className="grid grid-cols-1 gap-4">
          {[1, 2].map((s) => (
            <div
              key={s}
              className="h-44 rounded-xl bg-white border border-[#E2E4E0] animate-pulse"
            />
          ))}
        </div>
      ) : filteredBookings.length > 0 ? (
        <div className="grid grid-cols-1 gap-4">
          {filteredBookings.map((booking) => {
            const safe = projectBookingForSafeDisplay(booking);
            const isHighlighted = highlightedBookingId === safe.id;

            return (
              <article
                key={safe.id}
                className={`surface-card p-5 sm:p-6 space-y-4 transition-colors ${
                  isHighlighted
                    ? "border-[#14533C] ring-1 ring-[#14533C]/30"
                    : "hover:border-[#C7CBC4]"
                }`}
              >
                {/* Header */}
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#E2E4E0]">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[#111312] bg-[#F7F7F5] px-2.5 py-0.5 rounded-md border border-[#E2E4E0]">
                      {safe.id}
                    </span>
                    <span className="text-xs text-[#4B524E] font-medium inline-flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5 text-[#14533C]" />
                      {formatLocalDateTime(safe.scheduledDepartureAt)}
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <StatusPill status={safe.status} prefix="Booking" />
                    <StatusPill status={safe.tripStatus} prefix="Trip" />
                  </div>
                </div>

                {/* Route & Driver/Vehicle Summary */}
                <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
                  <div className="md:col-span-7 space-y-1.5">
                    <div className="flex items-start gap-2.5">
                      <MapPin className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
                      <div>
                        <span className="text-[11px] text-[#6E7571] font-medium block">
                          Corridor Route
                        </span>
                        <p className="text-base font-bold text-[#111312]">
                          {safe.originName} &rarr; {safe.destinationName}
                        </p>
                      </div>
                    </div>

                    <p className="text-xs text-[#4B524E] pl-6">
                      Reserved: <strong>{safe.seatsAllocated}</strong> seat(s)
                      &middot; Trip occupancy:{" "}
                      <strong>
                        {safe.seatsBooked}/{safe.seatCapacity}
                      </strong>{" "}
                      ({safe.availableSeats} open) &middot;{" "}
                      {safe.totalDistanceKm.toFixed(1)} km
                    </p>
                  </div>

                  <div className="md:col-span-5 rounded-lg bg-[#F7F7F5] p-3.5 border border-[#E2E4E0] flex items-center gap-2.5 text-xs">
                    <User className="h-4 w-4 text-[#14533C] shrink-0" />
                    <div>
                      <p className="font-bold text-[#111312]">
                        {safe.driverSummary?.displayName || "Assigned Driver"}
                        {safe.driverSummary
                          ? ` · Rating ${safe.driverSummary.rating.toFixed(1)}`
                          : ""}
                      </p>
                      <p className="text-[11px] text-[#4B524E]">
                        {safe.vehicleSummary
                          ? `${safe.vehicleSummary.makeModel} · ${safe.vehicleSummary.category}`
                          : "Verified Fleet Vehicle"}
                      </p>
                    </div>
                  </div>
                </div>

                {safe.cancellationReason && (
                  <div className="text-xs bg-[#FEF3F2] text-[#B42318] p-3 rounded-lg border border-[#F6C8C4]">
                    <span className="font-bold">Cancellation Reason:</span>{" "}
                    {safe.cancellationReason}
                    {safe.cancelledAt &&
                      ` (${formatLocalDateTime(safe.cancelledAt)})`}
                  </div>
                )}

                {/* Footer Fare & Actions */}
                <div className="pt-3 border-t border-[#E2E4E0] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="flex flex-wrap items-baseline gap-2">
                    <span className="text-xl font-bold text-[#111312]">
                      &#8377;{safe.pooledFareInr}
                    </span>
                    <span className="text-xs text-[#6E7571] line-through">
                      &#8377;{safe.soloFareInr}
                    </span>
                    <span className="text-xs font-semibold text-[#14533C] bg-[#ECF3F0] px-2.5 py-0.5 rounded-md">
                      Saved &#8377;{safe.savingsAmountInr} (
                      {safe.savingsPct.toFixed(0)}%)
                    </span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      href={`/bookings/${encodeURIComponent(safe.id)}`}
                      className="btn-secondary px-3.5 py-2 text-xs"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      Booking Details
                    </Link>

                    <Link
                      href={`/shared-trips/${encodeURIComponent(safe.tripId)}`}
                      className="btn-secondary px-3.5 py-2 text-xs"
                    >
                      Shared Trip
                      <ExternalLink className="h-3.5 w-3.5 text-[#14533C]" />
                    </Link>

                    {safe.canCancel && (
                      <button
                        type="button"
                        onClick={() => {
                          setCancelError(null);
                          setCancelTarget(booking);
                        }}
                        disabled={
                          isCancelling && cancelTarget?.id === safe.id
                        }
                        className="px-3.5 py-2 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] hover:bg-[#FDE4E1] border border-[#F6C8C4] flex items-center gap-1.5 disabled:opacity-60"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Cancel Booking
                      </button>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="surface-card p-10 text-center max-w-lg mx-auto space-y-4">
          <CalendarCheck className="h-8 w-8 text-[#14533C] mx-auto" />
          <h3 className="text-base font-bold text-[#111312]">
            {activeTab === "all"
              ? "No bookings recorded yet"
              : `No ${activeTab} bookings`}
          </h3>
          <p className="text-xs text-[#4B524E]">
            {activeTab === "confirmed" || activeTab === "all"
              ? "Create a ride request and accept a match offer on Find Shared Rides to confirm your seat."
              : `You have no bookings currently classified as ${activeTab}.`}
          </p>
          <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
            <Link href="/matches" className="btn-primary px-4 py-2.5 text-xs">
              Find Shared Rides
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link href="/book" className="btn-secondary px-4 py-2.5 text-xs">
              New Ride Request
            </Link>
          </div>
        </div>
      )}

      <CancelBookingModal
        booking={cancelTarget}
        isOpen={Boolean(cancelTarget)}
        onClose={() => {
          if (!isCancelling) {
            setCancelTarget(null);
            setCancelError(null);
          }
        }}
        onConfirmCancel={(id, reason) => void handleConfirmCancel(id, reason)}
        onRefreshState={() => {
          setCancelTarget(null);
          setCancelError(null);
          void refreshBookings();
        }}
        isCancelling={isCancelling}
        errorMessage={cancelError}
      />
    </div>
  );
}

export default function MyTripsPage() {
  return (
    <AuthGuard
      title="Sign In to View Your Bookings"
      description="Your reservations, shared trip rosters, and cancellation controls are strictly scoped to your verified account."
    >
      <Suspense
        fallback={
          <div className="p-10 text-center text-xs text-[#48594E]">
            Loading bookings...
          </div>
        }
      >
        <MyBookingsContent />
      </Suspense>
    </AuthGuard>
  );
}
