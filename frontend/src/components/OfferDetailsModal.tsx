"use client";

import React, { useEffect } from "react";
import { NormalizedMatchOffer } from "@/types";
import { SchematicRouteMap } from "./SchematicRouteMap";
import { CopyButton } from "./CopyButton";
import {
  formatLocalDateTime,
  isOfferEligibleToAccept,
  mapStopPreviewToMapPoint,
  projectOfferForSafeDisplay,
} from "@/utils/normalizedUtils";
import {
  X,
  Car,
  Clock,
  CheckCircle2,
  XCircle,
  Accessibility,
  Info,
  ArrowRight,
} from "lucide-react";

interface OfferDetailsModalProps {
  offer: NormalizedMatchOffer | null;
  isOpen: boolean;
  onClose: () => void;
  onInvalidate: (offerId: string) => void;
  onAcceptRequest: (offer: NormalizedMatchOffer) => void;
  onViewBookings?: () => void;
  isInvalidating?: boolean;
  isAccepting?: boolean;
}

export const OfferDetailsModal: React.FC<OfferDetailsModalProps> = ({
  offer,
  isOpen,
  onClose,
  onInvalidate,
  onAcceptRequest,
  onViewBookings,
  isInvalidating = false,
  isAccepting = false,
}) => {
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen || !offer) return null;

  const safe = projectOfferForSafeDisplay(offer);
  const canAcceptOrDismiss = isOfferEligibleToAccept(offer);
  const mapStops = offer.stops_preview.map((stop, idx, arr) =>
    mapStopPreviewToMapPoint(stop, idx, arr.length)
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 overflow-y-auto"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="offer-details-title"
        className="w-full max-w-3xl rounded-xl bg-white border border-[#E2E4E0] p-5 sm:p-7 shadow-lg space-y-5 my-8 text-[#111312]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-[#E2E4E0] pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-1">
              <span className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#F7F7F5] text-[#111312] border border-[#E2E4E0]">
                {safe.offerType === "shared_trip"
                  ? "Active Shared Trip"
                  : "Peer Ride Pool"}
              </span>
              <span className="text-[11px] font-semibold capitalize px-2.5 py-0.5 rounded-md bg-[#F7F7F5] text-[#111312] border border-[#E2E4E0]">
                {safe.effectiveStatus}
              </span>
              <span className="text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#14533C] text-white">
                {safe.matchScore}% Match
              </span>
            </div>

            <h2
              id="offer-details-title"
              className="text-lg font-bold text-[#111312]"
            >
              {safe.corridorSummary}
            </h2>
            <div className="flex flex-wrap items-center gap-2 mt-0.5">
              <p className="text-xs text-[#6E7571] font-mono">
                Offer ID: {offer.id} &middot; Request ID: {offer.requester_request_id}
              </p>
              <CopyButton
                value={offer.id}
                label="Copy Offer ID"
                ariaLabel="Copy offer ID"
              />
            </div>
          </div>

          <button
            type="button"
            aria-label="Close offer details"
            onClick={onClose}
            className="p-2 rounded-lg bg-[#F7F7F5] text-[#4B524E] hover:text-[#111312]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Key metrics & Fare breakdown */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
          <div className="p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
            <span className="text-[11px] text-[#6E7571] block">Solo Baseline</span>
            <span className="text-sm font-bold text-[#111312]">
              &#8377;{safe.soloFareInr}
            </span>
          </div>
          <div className="p-3 rounded-lg bg-[#ECF3F0] border border-[#B7D2C6]">
            <span className="text-[11px] text-[#14533C] font-semibold block">
              Pooled Estimate
            </span>
            <span className="text-base font-bold text-[#14533C]">
              &#8377;{safe.pooledFareInr}
            </span>
          </div>
          <div className="p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
            <span className="text-[11px] text-[#6E7571] block">Estimated Savings</span>
            <span className="text-sm font-bold text-[#14533C]">
              &#8377;{safe.savingsInr}
            </span>
          </div>
          <div className="p-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
            <span className="text-[11px] text-[#6E7571] block">
              Detour &amp; Overlap
            </span>
            <span className="text-xs font-bold text-[#111312]">
              +{safe.detourKm.toFixed(1)} km &middot; {safe.overlapPct.toFixed(0)}%
            </span>
          </div>
        </div>

        {/* Route Map */}
        {mapStops.length >= 2 ? (
          <SchematicRouteMap
            stops={mapStops}
            distanceKm={safe.distanceKm}
            durationMin={safe.durationMin}
            compact
          />
        ) : (
          <div className="surface-subtle p-5 text-center text-xs text-[#6E7571]">
            Corridor map preview is unavailable because fewer than 2 valid stop
            coordinates were provided for this offer.
          </div>
        )}

        {/* Stops Sequence & Vehicle/Expiry Metadata */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="surface-subtle p-4 space-y-2">
            <h3 className="text-xs font-semibold text-[#111312]">
              Public Corridor Stop Sequence
            </h3>
            <ul className="space-y-1.5 text-xs">
              {offer.stops_preview.map((stop) => (
                <li
                  key={`${stop.sequence_order}-${stop.location_name}`}
                  className="flex items-center justify-between gap-2 bg-white rounded-lg px-3 py-2 border border-[#E2E4E0]"
                >
                  <div>
                    <span className="font-semibold text-[#111312]">
                      {stop.sequence_order}. {stop.location_name}
                    </span>
                    <span className="block text-[11px] text-[#6E7571] capitalize">
                      {stop.stop_type}
                      {stop.estimated_time ? ` · ${stop.estimated_time}` : ""}
                    </span>
                  </div>
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#ECF3F0] text-[#14533C]">
                    {stop.is_requester
                      ? "You"
                      : stop.stop_type === "waypoint"
                      ? "Driver Hub"
                      : "Co-rider"}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <div className="surface-subtle p-4 space-y-3 text-xs">
            <h3 className="text-xs font-semibold text-[#111312]">
              Offer Lifecycle &amp; Vehicle Info
            </h3>

            <div className="space-y-1.5">
              <div className="flex items-start gap-2 text-[#111312]">
                <Car className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
                {safe.vehicleSummary ? (
                  <div>
                    <p className="font-semibold">
                      {safe.vehicleSummary.make_model} (
                      {safe.vehicleSummary.category})
                    </p>
                    <p className="text-xs text-[#6E7571]">
                      Capacity: {safe.vehicleSummary.passenger_seat_capacity}{" "}
                      passenger seats
                    </p>
                    {safe.vehicleSummary.wheelchair_accessible && (
                      <p className="text-xs font-medium text-[#14533C] flex items-center gap-1 mt-0.5">
                        <Accessibility className="h-3 w-3" />
                        Wheelchair accessible
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="text-[#6E7571] font-medium">
                    Vehicle assignment pending driver allocation.
                  </p>
                )}
              </div>

              <div className="flex items-center gap-2 pt-2 border-t border-[#E2E4E0]">
                <Clock className="h-4 w-4 text-[#14533C] shrink-0" />
                <div>
                  <p className="font-semibold text-[#111312]">{safe.expiryLabel}</p>
                  <p className="text-xs text-[#6E7571]">
                    Expires at {formatLocalDateTime(offer.expires_at)}
                  </p>
                </div>
              </div>
            </div>

            <div className="rounded-lg bg-white border border-[#E2E4E0] p-2.5 flex items-start gap-2 text-xs text-[#4B524E]">
              <Info className="h-3.5 w-3.5 text-[#14533C] shrink-0 mt-0.5" />
              <span>
                Co-rider emails, phone numbers, and vehicle license plates remain
                redacted across all stages for passenger privacy.
              </span>
            </div>
          </div>
        </div>

        {/* Footer actions */}
        <div className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-[#E2E4E0]">
          <div className="text-xs text-[#5B6F62]">
            {canAcceptOrDismiss
              ? "Seat availability and offer expiration are verified atomically on confirmation."
              : safe.effectiveStatus === "accepted"
              ? "This match offer has already produced a confirmed booking."
              : `Offer is ${safe.effectiveStatus} and can no longer be accepted.`}
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              className="btn-secondary px-4 py-2 text-xs"
            >
              Close
            </button>

            {canAcceptOrDismiss && (
              <>
                <button
                  type="button"
                  onClick={() => onInvalidate(offer.id)}
                  disabled={isInvalidating || isAccepting}
                  className="px-4 py-2 rounded-lg border border-[#F6C8C4] bg-[#FEF3F2] text-[#B42318] hover:bg-[#FDE4E1] text-xs font-semibold flex items-center gap-1.5 disabled:opacity-60"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  {isInvalidating ? "Dismissing..." : "Dismiss Offer"}
                </button>

                <button
                  type="button"
                  onClick={() => onAcceptRequest(offer)}
                  disabled={isAccepting || isInvalidating}
                  className="btn-primary px-5 py-2 text-xs"
                >
                  {isAccepting ? "Accepting..." : "Accept Ride"}
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </>
            )}

            {safe.effectiveStatus === "accepted" && onViewBookings && (
              <button
                type="button"
                onClick={onViewBookings}
                className="btn-primary px-4 py-2 text-xs"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                View My Bookings
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
