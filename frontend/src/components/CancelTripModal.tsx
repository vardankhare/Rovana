"use client";

import React, { useState } from "react";
import { ConfirmedTrip } from "@/types";
import { X, AlertTriangle, ArrowRight } from "lucide-react";

interface CancelTripModalProps {
  trip: ConfirmedTrip | null;
  isOpen: boolean;
  onClose: () => void;
  onConfirmCancel: (tripId: string, reason: string) => void;
  isCancelling?: boolean;
}

export const CancelTripModal: React.FC<CancelTripModalProps> = ({
  trip,
  isOpen,
  onClose,
  onConfirmCancel,
  isCancelling = false,
}) => {
  const [reason, setReason] = useState("Change of travel schedule");

  if (!isOpen || !trip) return null;

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-[#111312]/45 flex items-center justify-center p-4">
      <div className="relative w-full max-w-md rounded-xl bg-white text-[#111312] shadow-md border border-[#E2E4E0] overflow-hidden">
        {/* Header */}
        <div className="p-5 border-b border-[#B42318]/20 flex items-center justify-between bg-[#FEF3F2]">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-lg bg-white border border-[#B42318]/25 text-[#B42318] flex items-center justify-center">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div>
              <h3 className="text-base font-semibold text-[#111312]">Cancel Shared Ride</h3>
              <p className="text-xs text-[#B42318]">Trip Ref: {trip.id}</p>
            </div>
          </div>

          <button
            onClick={onClose}
            aria-label="Close cancel modal"
            className="p-1.5 rounded-lg text-[#4B524E] hover:text-[#111312] hover:bg-white transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 space-y-4">
          <div className="surface-subtle p-3 text-xs space-y-1">
            <p className="font-semibold text-[#111312]">
              {trip.pickup_name} &rarr; {trip.drop_name}
            </p>
            <p className="text-[#4B524E]">
              Scheduled: {trip.pickup_time} · {trip.driver_name} ({trip.vehicle_model})
            </p>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#111312] mb-1.5">
              Reason for Cancellation
            </label>
            <select
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="input-editorial px-3 py-2 text-xs"
            >
              <option value="Change of travel schedule">Change of travel schedule</option>
              <option value="Need different pickup time">Need different pickup time</option>
              <option value="Destination changed">Destination changed</option>
              <option value="Plans no longer needed">Plans no longer needed</option>
            </select>
          </div>

          <p className="text-xs text-[#6E7571] leading-relaxed">
            Cancelling immediately updates the trip status and releases reserved vehicle capacity.
          </p>
        </div>

        {/* Footer */}
        <div className="p-5 border-t border-[#E2E4E0] bg-[#F7F7F5] flex items-center justify-end gap-3">
          <button
            onClick={onClose}
            className="btn-secondary px-4 py-2 text-xs"
          >
            Keep Ride
          </button>
          <button
            onClick={() => onConfirmCancel(trip.id, reason)}
            disabled={isCancelling}
            className="px-4 py-2 rounded-lg text-xs font-semibold text-white bg-[#B42318] hover:bg-[#911B12] disabled:opacity-50 flex items-center gap-1.5 transition-colors"
          >
            {isCancelling ? "Cancelling..." : "Confirm Cancellation"}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
