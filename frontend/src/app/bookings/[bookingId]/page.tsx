"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AuthGuard } from "@/components/AuthGuard";
import { Header } from "@/components/Header";
import { BookingDetailView } from "@/components/BookingDetailView";
import { CancelBookingModal } from "@/components/CancelBookingModal";
import { api, ApiError } from "@/services/api";
import { NormalizedBookingDetail } from "@/types";
import {
  ArrowLeft,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
} from "lucide-react";

function BookingDetailContent() {
  const params = useParams<{ bookingId: string }>();
  const bookingId =
    typeof params?.bookingId === "string"
      ? decodeURIComponent(params.bookingId)
      : "";

  const [booking, setBooking] = useState<NormalizedBookingDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [cancelTarget, setCancelTarget] =
    useState<NormalizedBookingDetail | null>(null);
  const [isCancelling, setIsCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);

  const cancelInFlightRef = useRef(false);

  const refreshBookingFromServer = useCallback(async () => {
    if (!bookingId) return;
    setRefreshing(true);
    setErrorMessage(null);
    try {
      const fresh = await api.getNormalizedBooking(bookingId);
      setBooking(fresh);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Unable to load this booking from the server.";
      setErrorMessage(msg);
      if (err instanceof ApiError && (err.status === 403 || err.status === 404)) {
        setBooking(null);
      }
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }, [bookingId]);

  useEffect(() => {
    let active = true;
    if (!bookingId) return;
    api
      .getNormalizedBooking(bookingId)
      .then((fresh) => {
        if (!active) return;
        setBooking(fresh);
        setErrorMessage(null);
      })
      .catch((err) => {
        if (!active) return;
        const msg =
          err instanceof ApiError
            ? err.message
            : "Unable to retrieve this booking.";
        setErrorMessage(msg);
        setBooking(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [bookingId]);

  const handleConfirmCancel = async (id: string, reason: string) => {
    if (cancelInFlightRef.current) return;
    cancelInFlightRef.current = true;
    setIsCancelling(true);
    setCancelError(null);
    setSuccessBanner(null);

    try {
      const cancelled = await api.cancelNormalizedBooking(id, { reason });
      setBooking(cancelled);
      setCancelTarget(null);
      setSuccessBanner(
        `Booking ${cancelled.id} cancelled and ${cancelled.seats_allocated} reserved seat(s) released.`
      );
      // Authoritatively refresh shared trip and match offers after cancellation
      await Promise.all([
        api.getNormalizedBooking(id).then(setBooking).catch(() => null),
        api.getNormalizedSharedTrip(cancelled.trip_id).catch(() => null),
        api.listNormalizedMatchOffers({ include_expired: true }).catch(() => []),
      ]);
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? err.message
          : "Booking cancellation could not be completed.";
      setCancelError(msg);
      if (err instanceof ApiError && err.status === 409) {
        await refreshBookingFromServer();
      }
    } finally {
      cancelInFlightRef.current = false;
      setIsCancelling(false);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6 text-[#111312]">
      <Header
        title="Booking Details"
        subtitle="Authoritative reservation record, live seat status, privacy-safe vehicle assignment, and corridor stops."
        actionButton={
          <Link href="/trips" className="btn-secondary px-4 py-2 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to My Bookings
          </Link>
        }
      />

      {successBanner && (
        <div
          role="status"
          className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-4 text-xs font-semibold text-[#14533C] flex items-center gap-2"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successBanner}</span>
        </div>
      )}

      {loading ? (
        <div className="surface-card p-10 text-center text-xs text-[#4B524E] animate-pulse">
          Loading authoritative booking details from server...
        </div>
      ) : errorMessage && !booking ? (
        <div
          role="alert"
          className="surface-card border-[#F6C8C4] p-8 text-center space-y-4"
        >
          <AlertCircle className="h-8 w-8 text-[#B42318] mx-auto" />
          <div className="space-y-1">
            <h2 className="text-base font-bold text-[#111312]">
              Booking Unavailable
            </h2>
            <p className="text-xs text-[#B42318] max-w-md mx-auto">
              {errorMessage}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2.5">
            <button
              type="button"
              onClick={() => void refreshBookingFromServer()}
              className="btn-secondary px-4 py-2 text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Retry
            </button>
            <Link href="/trips" className="btn-primary px-4 py-2 text-xs">
              Return to My Bookings
            </Link>
          </div>
        </div>
      ) : booking ? (
        <BookingDetailView
          booking={booking}
          onRefresh={() => void refreshBookingFromServer()}
          onRequestCancel={(b) => {
            setCancelError(null);
            setCancelTarget(b);
          }}
          isRefreshing={refreshing}
          isCancelling={isCancelling}
        />
      ) : null}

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
          void refreshBookingFromServer();
        }}
        isCancelling={isCancelling}
        errorMessage={cancelError}
      />
    </div>
  );
}

export default function BookingDetailPage() {
  return (
    <AuthGuard
      title="Sign In to View Booking Details"
      description="Reservations and itinerary stops are accessible only to the verified booking owner."
    >
      <BookingDetailContent />
    </AuthGuard>
  );
}
