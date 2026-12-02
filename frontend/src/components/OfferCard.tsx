"use client";

import React from "react";
import { NormalizedMatchOffer } from "@/types";
import { CopyButton } from "./CopyButton";
import {
  isOfferEligibleToAccept,
  projectOfferForSafeDisplay,
} from "@/utils/normalizedUtils";
import {
  MapPin,
  Clock,
  Route,
  Car,
  Eye,
  XCircle,
  CheckCircle2,
  ArrowRight,
  Accessibility,
} from "lucide-react";

interface OfferCardProps {
  offer: NormalizedMatchOffer;
  onInspect: (offerId: string) => void;
  onInvalidate: (offerId: string) => void;
  onAcceptRequest: (offer: NormalizedMatchOffer) => void;
  onViewBookings?: () => void;
  isInspecting?: boolean;
  isInvalidating?: boolean;
  isAccepting?: boolean;
}

const OFFER_STATUS_STYLES: Record<string, string> = {
  pending: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  accepted: "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/40",
  rejected: "bg-[#EFEFED] text-[#4B524E] border-[#E2E4E0]",
  expired: "bg-[#FDF6EC] text-[#9A5B13] border-[#F0D6B3]",
  cancelled: "bg-[#FEF3F2] text-[#B42318] border-[#F6C8C4]",
};

export const OfferCard: React.FC<OfferCardProps> = ({
  offer,
  onInspect,
  onInvalidate,
  onAcceptRequest,
  onViewBookings,
  isInspecting = false,
  isInvalidating = false,
  isAccepting = false,
}) => {
  const safe = projectOfferForSafeDisplay(offer);
  const canAcceptOrDismiss = isOfferEligibleToAccept(offer);
  const statusBadgeClass =
    OFFER_STATUS_STYLES[safe.effectiveStatus] ||
    "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0]";

  return (
    <article className="surface-card p-5 sm:p-6 flex flex-col justify-between gap-4 text-[#111312]">
      {/* Header row: Offer type, status, match score & expiry */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#F7F7F5] text-[#111312] border border-[#E2E4E0]">
              {safe.offerType === "shared_trip"
                ? "Active Shared Trip"
                : "Peer Ride Pool"}
            </span>
            <span
              className={`text-[11px] font-semibold capitalize px-2.5 py-0.5 rounded-md border ${statusBadgeClass}`}
            >
              {safe.effectiveStatus}
            </span>
            <CopyButton
              value={offer.id}
              label="Copy ID"
              ariaLabel="Copy match offer ID"
            />
          </div>

          <div className="text-right">
            <span className="inline-block text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#14533C] text-white">
              {safe.matchScore}% Match
            </span>
            <p className="text-[11px] font-medium text-[#6E7571] mt-1">
              {safe.expiryLabel}
            </p>
          </div>
        </div>

        {/* Corridor summary */}
        <div>
          <h3 className="text-base font-bold text-[#111312]">
            {safe.corridorSummary}
          </h3>
          <p className="text-xs text-[#4B524E] mt-0.5">
            {safe.overlapPct.toFixed(0)}% corridor overlap &middot; +
            {safe.detourKm.toFixed(1)} km detour &middot;{" "}
            {safe.stopsCount} stop{safe.stopsCount === 1 ? "" : "s"}
          </p>
        </div>

        {/* Key metrics grid */}
        <div className="grid grid-cols-3 gap-2 text-center">
          <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5">
            <span className="text-[11px] text-[#6E7571] block">Pooled Est.</span>
            <span className="text-sm font-bold text-[#111312]">
              &#8377;{safe.pooledFareInr}
            </span>
          </div>
          <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5">
            <span className="text-[11px] text-[#6E7571] block">You Save</span>
            <span className="text-sm font-bold text-[#14533C]">
              &#8377;{safe.savingsInr}
            </span>
          </div>
          <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5">
            <span className="text-[11px] text-[#6E7571] block">Trip Est.</span>
            <span className="text-xs font-semibold text-[#111312] inline-flex items-center gap-1 mt-0.5">
              <Route className="h-3 w-3 text-[#14533C]" />
              {safe.distanceKm.toFixed(1)} km &middot; {safe.durationMin}m
            </span>
          </div>
        </div>

        {/* Public vehicle summary (no plate or private driver data) */}
        <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] px-3 py-2 text-xs flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[#111312] font-medium">
            <Car className="h-3.5 w-3.5 text-[#14533C] shrink-0" />
            {safe.vehicleSummary ? (
              <span>
                {safe.vehicleSummary.make_model} ({safe.vehicleSummary.category},{" "}
                {safe.vehicleSummary.passenger_seat_capacity} seats)
              </span>
            ) : (
              <span className="text-[#6E7571]">
                Vehicle assignment pending driver allocation
              </span>
            )}
          </div>
          {safe.vehicleSummary?.wheelchair_accessible && (
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#14533C] shrink-0">
              <Accessibility className="h-3 w-3" />
              Accessible
            </span>
          )}
        </div>

        {/* Compact stop itinerary preview (privacy-safe) */}
        {offer.stops_preview.length > 0 && (
          <div className="space-y-1.5 pt-1">
            <p className="text-xs font-semibold text-[#111312] flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5 text-[#14533C]" />
              Route Stops Preview
            </p>
            <ul className="space-y-1">
              {offer.stops_preview.slice(0, 4).map((stop) => (
                <li
                  key={`${stop.sequence_order}-${stop.location_name}`}
                  className="text-xs text-[#4B524E] flex items-center justify-between gap-2 bg-[#F7F7F5] rounded-md px-2.5 py-1 border border-[#E2E4E0]"
                >
                  <span className="truncate font-medium">
                    {stop.sequence_order}. {stop.location_name} (
                    {stop.stop_type})
                  </span>
                  <span className="shrink-0 text-[11px] font-semibold px-1.5 py-0.5 rounded bg-white border border-[#E2E4E0] text-[#111312]">
                    {stop.is_requester ? "You" : "Co-rider"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Footer actions */}
      <div className="pt-3 border-t border-[#E2E4E0] space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => onInspect(offer.id)}
            disabled={isInspecting}
            className="btn-secondary px-3 py-2 text-xs"
          >
            <Eye className="h-3.5 w-3.5" />
            {isInspecting ? "Loading..." : "Inspect"}
          </button>

          {canAcceptOrDismiss ? (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => onInvalidate(offer.id)}
                disabled={isInvalidating || isAccepting}
                className="px-3 py-2 rounded-lg border border-[#F6C8C4] bg-[#FEF3F2] text-[#B42318] hover:bg-[#FDE4E1] text-xs font-semibold flex items-center gap-1.5 disabled:opacity-60"
              >
                <XCircle className="h-3.5 w-3.5" />
                {isInvalidating ? "Dismissing..." : "Dismiss"}
              </button>

              <button
                type="button"
                onClick={() => onAcceptRequest(offer)}
                disabled={isAccepting || isInvalidating}
                className="btn-primary px-4 py-2 text-xs"
              >
                {isAccepting ? "Accepting..." : "Accept Ride"}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : safe.effectiveStatus === "accepted" ? (
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#14533C] bg-[#ECF3F0] border border-[#B7D2C6] px-2.5 py-1 rounded-md">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Booking Confirmed
              </span>
              {onViewBookings && (
                <button
                  type="button"
                  onClick={onViewBookings}
                  className="btn-primary px-3 py-1.5 text-xs"
                >
                  My Bookings
                </button>
              )}
            </div>
          ) : (
            <span className="inline-flex items-center gap-1 text-xs font-medium text-[#6E7571]">
              <Clock className="h-3.5 w-3.5" />
              Offer {safe.effectiveStatus}
            </span>
          )}
        </div>
      </div>
    </article>
  );
};
