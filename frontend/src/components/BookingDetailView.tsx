"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  LiveLocationPoint,
  NormalizedBookingDetail,
  RouteProgressSnapshot,
} from "@/types";
import { SchematicRouteMap } from "./SchematicRouteMap";
import { PassengerLiveTrackingCard } from "./PassengerLiveTrackingCard";
import { StatusPill } from "./StatusPill";
import { CopyButton } from "./CopyButton";
import {
  formatLocalDateTime,
  getActiveRouteStopsForMap,
  projectBookingForSafeDisplay,
  summarizePassengerRouteEndpoints,
} from "@/utils/normalizedUtils";
import {
  MapPin,
  Clock,
  Car,
  User,
  Users,
  XCircle,
  ExternalLink,
  RefreshCw,
  Accessibility,
  Info,
} from "lucide-react";

interface BookingDetailViewProps {
  booking: NormalizedBookingDetail;
  onRefresh: () => void;
  onRequestCancel: (booking: NormalizedBookingDetail) => void;
  isRefreshing?: boolean;
  isCancelling?: boolean;
}

export const BookingDetailView: React.FC<BookingDetailViewProps> = ({
  booking,
  onRefresh,
  onRequestCancel,
  isRefreshing = false,
  isCancelling = false,
}) => {
  const [liveLocation, setLiveLocation] = useState<LiveLocationPoint | null>(null);
  const [routeProgress, setRouteProgress] = useState<RouteProgressSnapshot | null>(null);
  const safe = projectBookingForSafeDisplay(booking);
  const endpoints = summarizePassengerRouteEndpoints(booking.stops);
  const activeMapStops = getActiveRouteStopsForMap(booking.stops);
  const sortedStops = [...booking.stops].sort(
    (a, b) => a.sequence_order - b.sequence_order
  );

  return (
    <div className="space-y-6 text-[#111312]">
      {/* Primary Summary Card */}
      <section className="surface-card p-5 sm:p-7 space-y-5">
        <div className="flex flex-col md:flex-row md:items-start justify-between gap-4 border-b border-[#E2E4E0] pb-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] text-[#111312]">
                {safe.id}
              </span>
              <CopyButton
                value={safe.id}
                label="Copy ID"
                ariaLabel="Copy booking reference ID"
              />
              <StatusPill status={safe.status} prefix="Booking" />
              <StatusPill status={safe.tripStatus} prefix="Trip" />
            </div>
            <h2 className="text-xl font-bold text-[#111312]">
              {safe.originName} &rarr; {safe.destinationName}
            </h2>
            <p className="text-xs text-[#4B524E] flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-[#14533C]" />
              Scheduled Departure: {formatLocalDateTime(safe.scheduledDepartureAt)}
              {safe.estimatedArrivalAt &&
                ` · Est. Arrival ${formatLocalDateTime(safe.estimatedArrivalAt)}`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onRefresh}
              disabled={isRefreshing}
              className="btn-secondary px-3.5 py-2 text-xs"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin" : ""}`}
              />
              Refresh
            </button>

            <Link
              href={`/shared-trips/${encodeURIComponent(safe.tripId)}`}
              className="btn-primary px-4 py-2 text-xs"
            >
              View Shared Trip
              <ExternalLink className="h-3.5 w-3.5" />
            </Link>

            {safe.canCancel && (
              <button
                type="button"
                onClick={() => onRequestCancel(booking)}
                disabled={isCancelling}
                className="px-4 py-2 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] hover:bg-[#FDE4E1] border border-[#F6C8C4] flex items-center gap-1.5 disabled:opacity-60"
              >
                <XCircle className="h-3.5 w-3.5" />
                {isCancelling ? "Cancelling..." : "Cancel Booking"}
              </button>
            )}
          </div>
        </div>

        {/* Cancelled Note */}
        {safe.status === "cancelled" && (
          <div className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] p-4 text-xs text-[#B42318] space-y-1">
            <p className="font-bold">Booking Cancelled</p>
            <p>
              Reason: {safe.cancellationReason || "Cancelled by passenger"}
              {safe.cancelledAt &&
                ` · Cancelled at ${formatLocalDateTime(safe.cancelledAt)}`}
            </p>
          </div>
        )}

        {/* Passenger Pickup & Drop-off Summary */}
        {(endpoints.pickupName || endpoints.dropoffName) && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-3.5 text-xs">
            <div className="flex items-start gap-2.5">
              <span className="h-6 w-6 rounded-full bg-[#EFEFED] border border-[#C7CBC4] text-[#111312] font-bold text-[11px] flex items-center justify-center shrink-0">
                ↑
              </span>
              <div>
                <p className="text-[11px] font-semibold text-[#6E7571]">
                  Your Pickup Point
                </p>
                <p className="font-bold text-[#111312]">
                  {endpoints.pickupName || safe.originName}
                </p>
                {endpoints.pickupTimeLabel && (
                  <p className="text-[11px] text-[#4B524E]">
                    Est. {endpoints.pickupTimeLabel}
                  </p>
                )}
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <span className="h-6 w-6 rounded-full bg-[#14533C] text-white font-bold text-[11px] flex items-center justify-center shrink-0">
                ↓
              </span>
              <div>
                <p className="text-[11px] font-semibold text-[#6E7571]">
                  Your Drop-off Point
                </p>
                <p className="font-bold text-[#111312]">
                  {endpoints.dropoffName || safe.destinationName}
                </p>
                {endpoints.dropoffTimeLabel && (
                  <p className="text-[11px] text-[#4B524E]">
                    Est. {endpoints.dropoffTimeLabel}
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Metrics Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-center">
          <div className="p-3.5 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
            <span className="text-[11px] text-[#6E7571] block">
              Your Reserved Seats
            </span>
            <span className="text-lg font-bold text-[#111312]">
              {safe.seatsAllocated}
            </span>
          </div>
          <div className="p-3.5 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
            <span className="text-[11px] text-[#6E7571] block">
              Trip Capacity (Open)
            </span>
            <span className="text-sm font-bold text-[#111312]">
              {safe.seatsBooked}/{safe.seatCapacity} ({safe.availableSeats} free)
            </span>
          </div>
          <div className="p-3.5 rounded-lg bg-[#ECF3F0] border border-[#B7D2C6]">
            <span className="text-[11px] text-[#14533C] font-semibold block">
              Your Pooled Fare
            </span>
            <span className="text-lg font-bold text-[#14533C]">
              &#8377;{safe.pooledFareInr}
            </span>
          </div>
          <div className="p-3.5 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
            <span className="text-[11px] text-[#6E7571] block">
              Savings vs Solo &#8377;{safe.soloFareInr}
            </span>
            <span className="text-sm font-bold text-[#14533C]">
              &#8377;{safe.savingsAmountInr} ({safe.savingsPct.toFixed(0)}%)
            </span>
          </div>
        </div>

        {/* Privacy-safe Driver & Vehicle Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {safe.driverSummary && (
            <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-4 flex items-center gap-3 text-xs">
              <User className="h-5 w-5 text-[#14533C] shrink-0" />
              <div>
                <p className="text-[11px] font-semibold text-[#6E7571]">
                  Assigned Driver (Privacy-Safe)
                </p>
                <p className="text-sm font-bold text-[#111312]">
                  {safe.driverSummary.displayName}
                </p>
                <p className="text-[11px] text-[#4B524E]">
                  Rating {safe.driverSummary.rating.toFixed(1)} &middot;{" "}
                  {safe.driverSummary.totalTrips} completed trips
                </p>
              </div>
            </div>
          )}

          {safe.vehicleSummary && (
            <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-4 flex items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-3">
                <Car className="h-5 w-5 text-[#14533C] shrink-0" />
                <div>
                  <p className="text-[11px] font-semibold text-[#6E7571]">
                    Assigned Vehicle
                  </p>
                  <p className="text-sm font-bold text-[#111312]">
                    {safe.vehicleSummary.makeModel}
                  </p>
                  <p className="text-[11px] text-[#4B524E] capitalize">
                    {safe.vehicleSummary.category} &middot;{" "}
                    {safe.vehicleSummary.fuelType}
                    {safe.vehicleSummary.color
                      ? ` · ${safe.vehicleSummary.color}`
                      : ""}
                  </p>
                </div>
              </div>
              {safe.vehicleSummary.wheelchairAccessible && (
                <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C]">
                  <Accessibility className="h-3 w-3" />
                  Accessible
                </span>
              )}
            </div>
          )}
        </div>
      </section>

      {/* Route Map & Stops Sequence */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 space-y-6">
          {activeMapStops.length >= 2 ? (
            <SchematicRouteMap
              stops={activeMapStops}
              distanceKm={safe.totalDistanceKm}
              durationMin={safe.totalDurationMin}
              liveLocation={liveLocation}
              routeProgress={routeProgress}
            />
          ) : (
            <div className="surface-card p-8 text-center text-xs text-[#4B524E] space-y-2">
              <MapPin className="h-6 w-6 text-[#6E7571] mx-auto" />
              <p className="font-bold text-[#111312]">
                No active route stops remaining
              </p>
              <p>
                All stops linked to this booking are cancelled or inactive. See
                the stops history log for full audit visibility.
              </p>
            </div>
          )}

          <PassengerLiveTrackingCard
            tripId={safe.tripId}
            tripStatus={safe.tripStatus}
            canViewLiveTracking={
              booking.status === "confirmed" || booking.status === "boarded"
            }
            onLiveLocationChange={setLiveLocation}
            onRouteProgressChange={setRouteProgress}
          />
        </div>

        <section className="lg:col-span-5 surface-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-[#E2E4E0] pb-3">
            <h3 className="text-sm font-bold text-[#111312] flex items-center gap-1.5">
              <Users className="h-4 w-4 text-[#14533C]" />
              Corridor Stop Sequence ({sortedStops.length})
            </h3>
            <span className="text-xs font-medium text-[#6E7571]">
              {safe.totalDistanceKm.toFixed(1)} km &middot;{" "}
              {safe.totalDurationMin} min
            </span>
          </div>

          {sortedStops.length === 0 ? (
            <p className="text-xs text-[#6E7571]">No route stops recorded.</p>
          ) : (
            <ul className="space-y-2">
              {sortedStops.map((stop) => {
                const isCancelled = stop.status === "cancelled";
                return (
                  <li
                    key={stop.id}
                    className={`rounded-lg p-3 border text-xs flex items-start justify-between gap-2 ${
                      isCancelled
                        ? "bg-[#FEF3F2] border-[#F6C8C4] opacity-75"
                        : stop.is_own_stop
                        ? "bg-[#ECF3F0] border-[#B7D2C6]"
                        : "bg-[#F7F7F5] border-[#E2E4E0]"
                    }`}
                  >
                    <div className="space-y-0.5">
                      <p
                        className={`font-bold ${
                          isCancelled
                            ? "line-through text-[#B42318]"
                            : "text-[#111312]"
                        }`}
                      >
                        {stop.sequence_order}. {stop.location_name}
                      </p>
                      <p className="text-[11px] text-[#4B524E] capitalize">
                        {stop.stop_type} &middot;{" "}
                        {stop.is_own_stop
                          ? "Your stop"
                          : stop.stop_type === "waypoint"
                          ? "Driver corridor hub"
                          : "Co-passenger stop"}
                        {stop.estimated_arrival_at
                          ? ` · ETA ${formatLocalDateTime(stop.estimated_arrival_at)}`
                          : ""}
                      </p>
                    </div>
                    <StatusPill status={stop.status} />
                  </li>
                );
              })}
            </ul>
          )}

          <div className="flex items-start gap-2 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-3 text-xs text-[#4B524E]">
            <Info className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
            <span>
              License plates, co-passenger phone numbers, and private account
              identifiers are never exposed in booking views.
            </span>
          </div>
        </section>
      </div>
    </div>
  );
};
