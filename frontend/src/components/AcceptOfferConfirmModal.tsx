"use client";

import React, { useEffect } from "react";
import { NormalizedMatchOffer } from "@/types";
import { projectOfferForSafeDisplay } from "@/utils/normalizedUtils";
import {
  X,
  CheckCircle2,
  AlertCircle,
  Car,
  Clock,
  MapPin,
  ArrowRight,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";

interface AcceptOfferConfirmModalProps {
  offer: NormalizedMatchOffer | null;
  isOpen: boolean;
  onClose: () => void;
  onConfirmAccept: (offerId: string) => void;
  onRefreshOffers?: () => void;
  isAccepting?: boolean;
  errorMessage?: string | null;
}

export const AcceptOfferConfirmModal: React.FC<
  AcceptOfferConfirmModalProps
> = ({
  offer,
  isOpen,
  onClose,
  onConfirmAccept,
  onRefreshOffers,
  isAccepting = false,
  errorMessage = null,
}) => {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isAccepting) onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isAccepting, onClose]);

  if (!isOpen || !offer) return null;

  const safe = projectOfferForSafeDisplay(offer);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 overflow-y-auto"
      onClick={() => {
        if (!isAccepting) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="accept-offer-confirm-title"
        className="w-full max-w-lg rounded-xl bg-white border border-[#E2E4E0] p-6 shadow-lg space-y-5 text-[#111312]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#E2E4E0] pb-3.5">
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="h-5 w-5 text-[#14533C] shrink-0 mt-0.5" />
            <div>
              <h2
                id="accept-offer-confirm-title"
                className="text-base font-bold text-[#111312]"
              >
                Confirm Shared Ride Booking
              </h2>
              <p className="text-xs text-[#4B524E]">
                Review route, fare estimate, and vehicle availability before
                reserving seat(s).
              </p>
            </div>
          </div>

          <button
            type="button"
            aria-label="Close booking confirmation dialog"
            onClick={onClose}
            disabled={isAccepting}
            className="p-1.5 rounded-lg bg-[#F7F7F5] text-[#4B524E] hover:text-[#111312] disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Summary Card */}
        <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-4 space-y-3 text-xs">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="text-xs font-semibold text-[#14533C] block">
                {safe.offerType === "shared_trip"
                  ? "Join Active Shared Trip"
                  : "Dispatch Peer Ride Pool"}
              </span>
              <p className="text-sm font-bold text-[#111312] mt-0.5">
                {safe.corridorSummary}
              </p>
            </div>
            <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-[#14533C] text-white shrink-0">
              {safe.matchScore}% Match
            </span>
          </div>

          <div className="grid grid-cols-3 gap-2 text-center pt-1">
            <div className="rounded-lg bg-white border border-[#E2E4E0] p-2">
              <span className="text-[11px] text-[#6E7571] block">
                Pooled Fare
              </span>
              <span className="text-sm font-bold text-[#111312]">
                &#8377;{safe.pooledFareInr}
              </span>
            </div>
            <div className="rounded-lg bg-white border border-[#E2E4E0] p-2">
              <span className="text-[11px] text-[#6E7571] block">Savings</span>
              <span className="text-sm font-bold text-[#14533C]">
                &#8377;{safe.savingsInr}
              </span>
            </div>
            <div className="rounded-lg bg-white border border-[#E2E4E0] p-2">
              <span className="text-[11px] text-[#6E7571] block">Trip Est.</span>
              <span className="text-xs font-semibold text-[#111312]">
                {safe.distanceKm.toFixed(1)} km &middot; {safe.durationMin}m
              </span>
            </div>
          </div>

          {/* Stops Preview */}
          {offer.stops_preview.length > 0 && (
            <div className="pt-2 border-t border-[#E2E4E0] space-y-1">
              <p className="text-xs font-semibold text-[#111312] flex items-center gap-1">
                <MapPin className="h-3.5 w-3.5 text-[#14533C]" />
                Planned Corridor Stops
              </p>
              <div className="flex flex-wrap gap-1.5">
                {offer.stops_preview.map((s) => (
                  <span
                    key={`${s.sequence_order}-${s.location_name}`}
                    className="text-[11px] px-2 py-0.5 rounded-md bg-white border border-[#E2E4E0] text-[#111312]"
                  >
                    {s.sequence_order}. {s.location_name}
                    {s.estimated_time ? ` (${s.estimated_time})` : ""}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Vehicle & Expiry */}
          <div className="pt-2 border-t border-[#E2E4E0] space-y-1.5 text-xs text-[#4B524E]">
            <div className="flex items-center gap-1.5">
              <Car className="h-3.5 w-3.5 text-[#14533C] shrink-0" />
              {safe.vehicleSummary ? (
                <span>
                  {safe.vehicleSummary.make_model} (
                  {safe.vehicleSummary.category},{" "}
                  {safe.vehicleSummary.passenger_seat_capacity} seats)
                </span>
              ) : (
                <span>
                  Verified fleet vehicle &amp; driver assigned on confirmation
                  (when fleet availability passes server check).
                </span>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-[#14533C] shrink-0" />
              <span>Offer status: {safe.expiryLabel}</span>
            </div>
          </div>
        </div>

        {/* Authoritative lock notice */}
        <div className="flex items-start gap-2 rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-3 text-xs text-[#111312]">
          <ShieldCheck className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
          <span>
            Seat capacity, offer validity, and vehicle eligibility are
            re-verified atomically by the backend during confirmation. No
            payment is charged in this prototype.
          </span>
        </div>

        {/* Error feedback (expired, 409 conflict, missing fleet, etc.) */}
        {errorMessage && (
          <div
            role="alert"
            className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] p-3 text-xs text-[#B42318] space-y-2"
          >
            <div className="flex items-start gap-2 font-semibold">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
            {onRefreshOffers && (
              <button
                type="button"
                onClick={onRefreshOffers}
                className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-md bg-white border border-[#F6C8C4] text-[#B42318] hover:bg-[#FDE4E1]"
              >
                <RefreshCw className="h-3 w-3" />
                Refresh Match Offers
              </button>
            )}
          </div>
        )}

        {/* Footer actions */}
        <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-[#E2E4E0]">
          <button
            type="button"
            onClick={onClose}
            disabled={isAccepting}
            className="btn-secondary px-4 py-2 text-xs"
          >
            Back
          </button>

          <button
            type="button"
            onClick={() => onConfirmAccept(offer.id)}
            disabled={isAccepting}
            className="btn-primary px-5 py-2.5 text-xs"
          >
            {isAccepting ? "Reserving Seat..." : "Confirm & Accept Ride"}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
