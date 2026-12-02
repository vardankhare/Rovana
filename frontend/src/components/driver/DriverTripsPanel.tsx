"use client";

import React, { useState, useMemo } from "react";
import Link from "next/link";
import { DriverTripDetail } from "@/types";
import {
  canDriverEditOrCancelTrip,
  formatLocalDateTime,
  projectDriverTripForSafeDisplay,
} from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import {
  Clock,
  Users,
  Car,
  XCircle,
  Eye,
  Play,
  CheckCircle2,
  Route,
} from "lucide-react";

interface DriverTripsPanelProps {
  trips: DriverTripDetail[];
  onStartTrip: (tripId: string) => Promise<void>;
  onCompleteTrip: (tripId: string) => Promise<void>;
  onCancelTrip: (tripId: string, reason: string) => Promise<void>;
  busyTripId: string | null;
}

export const DriverTripsPanel: React.FC<DriverTripsPanelProps> = ({
  trips,
  onStartTrip,
  onCompleteTrip,
  onCancelTrip,
  busyTripId,
}) => {
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [cancelModalTrip, setCancelModalTrip] =
    useState<DriverTripDetail | null>(null);
  const [cancelReason, setCancelReason] = useState("Schedule changed");

  const filteredTrips = useMemo(() => {
    if (statusFilter === "all") return trips;
    return trips.filter((tr) => tr.status === statusFilter);
  }, [trips, statusFilter]);

  return (
    <div className="space-y-4 text-[#111312]">
      <div className="flex flex-wrap items-center gap-2">
        {["all", "upcoming", "in_progress", "completed", "cancelled"].map(
          (st) => (
            <button
              key={st}
              type="button"
              onClick={() => setStatusFilter(st)}
              aria-pressed={statusFilter === st}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold capitalize border transition-colors ${
                statusFilter === st
                  ? "bg-[#14533C] text-white border-[#14533C]"
                  : "bg-white text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
              }`}
            >
              {st.replace("_", " ")}
            </button>
          )
        )}
      </div>

      {filteredTrips.length === 0 ? (
        <div className="surface-card p-8 text-center space-y-2">
          <Route className="h-8 w-8 text-[#14533C] mx-auto" />
          <h3 className="text-sm font-semibold text-[#111312]">
            No published rides found
          </h3>
          <p className="text-xs text-[#6E7571]">
            {statusFilter === "all"
              ? "Once approved with a verified vehicle, publish your first shared corridor trip."
              : `No published rides in status '${statusFilter.replace("_", " ")}'.`}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4">
          {filteredTrips.map((tr) => {
            const safe = projectDriverTripForSafeDisplay(tr);
            const isBusy = busyTripId === safe.id;
            const canCancel = canDriverEditOrCancelTrip(tr);

            return (
              <article
                key={safe.id}
                className="surface-card p-5 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#E2E4E0] pb-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-medium px-2 py-0.5 rounded bg-[#EFEFED] border border-[#E2E4E0] text-[#4B524E]">
                        {safe.id}
                      </span>
                      <StatusPill status={safe.status} />
                    </div>
                    <h3 className="text-sm font-semibold text-[#111312] mt-1">
                      {safe.originName} &rarr; {safe.destinationName}
                    </h3>
                    <p className="text-xs text-[#4B524E] inline-flex items-center gap-1 mt-0.5">
                      <Clock className="h-3.5 w-3.5 text-[#6E7571]" />
                      {formatLocalDateTime(safe.scheduledDepartureAt)} &middot;{" "}
                      {safe.totalDistanceKm.toFixed(1)} km &middot;{" "}
                      {safe.totalDurationMin} mins
                    </p>
                  </div>

                  <div className="text-right text-xs">
                    <span className="inline-flex items-center gap-1 font-semibold text-[#111312] bg-[#F7F7F5] border border-[#E2E4E0] px-2.5 py-1 rounded-lg">
                      <Users className="h-3.5 w-3.5 text-[#14533C]" />
                      {safe.seatsBooked} / {safe.seatCapacity} seats booked
                    </span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#4B524E]">
                  <span className="inline-flex items-center gap-1.5 font-medium">
                    <Car className="h-3.5 w-3.5 text-[#14533C]" />
                    {safe.vehicle.makeModel} ({safe.vehicle.category})
                  </span>
                  <span>
                    {safe.participants.length} passenger booking record(s)
                  </span>
                </div>

                {safe.cancellationReason && (
                  <p className="text-xs bg-[#FEF3F2] border border-[#B42318]/25 text-[#B42318] p-2.5 rounded-lg">
                    <strong>Cancelled:</strong> {safe.cancellationReason}
                  </p>
                )}

                <div className="pt-2 border-t border-[#E2E4E0] flex flex-wrap items-center justify-between gap-2">
                  <Link
                    href={`/driver/trips/${encodeURIComponent(safe.id)}`}
                    className="btn-secondary px-3.5 py-2 text-xs flex items-center gap-1.5"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    Inspect / Edit
                  </Link>

                  <div className="flex flex-wrap items-center gap-2">
                    {safe.status === "upcoming" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void onStartTrip(safe.id)}
                        className="btn-primary px-3.5 py-2 text-xs flex items-center gap-1 disabled:opacity-60"
                      >
                        <Play className="h-3.5 w-3.5" />
                        Start Trip
                      </button>
                    )}

                    {safe.status === "in_progress" && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void onCompleteTrip(safe.id)}
                        className="btn-primary px-3.5 py-2 text-xs flex items-center gap-1 disabled:opacity-60"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Complete Trip
                      </button>
                    )}

                    {canCancel && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => setCancelModalTrip(tr)}
                        className="px-3.5 py-2 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] hover:bg-[#FEE4E2] border border-[#B42318]/25 flex items-center gap-1 disabled:opacity-60 transition-colors"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Cancel Trip
                      </button>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Cancel Trip Confirmation Modal */}
      {cancelModalTrip && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#111312]/45 p-4"
          onClick={() => {
            if (!busyTripId) setCancelModalTrip(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="cancel-driver-trip-title"
            className="w-full max-w-md rounded-xl bg-white border border-[#E2E4E0] p-6 shadow-md space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <h2
              id="cancel-driver-trip-title"
              className="text-base font-semibold text-[#B42318]"
            >
              Confirm Trip Cancellation
            </h2>
            <p className="text-xs text-[#4B524E]">
              Cancelling releases all seats, notifies active passenger bookings
              with status cancelled, and marks pending offers cancelled while
              preserving history.
            </p>
            <div>
              <label
                htmlFor="driver-cancel-reason"
                className="block text-xs font-semibold text-[#111312] mb-1"
              >
                Cancellation Reason
              </label>
              <input
                id="driver-cancel-reason"
                type="text"
                maxLength={255}
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
                className="input-editorial p-2.5 text-xs"
              />
            </div>

            <div className="flex items-center justify-end gap-2.5">
              <button
                type="button"
                disabled={Boolean(busyTripId)}
                onClick={() => setCancelModalTrip(null)}
                className="btn-secondary px-4 py-2 text-xs"
              >
                Keep Trip
              </button>
              <button
                type="button"
                disabled={Boolean(busyTripId)}
                onClick={() => {
                  const id = cancelModalTrip.id;
                  void onCancelTrip(id, cancelReason).then(() =>
                    setCancelModalTrip(null)
                  );
                }}
                className="px-4 py-2 rounded-lg text-xs font-semibold text-white bg-[#B42318] hover:bg-[#911B12] disabled:opacity-60 transition-colors"
              >
                {busyTripId ? "Cancelling..." : "Confirm Cancellation"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
