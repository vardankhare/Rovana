"use client";

import React, { useState, useEffect } from "react";
import { NormalizedBookingDetail } from "@/types";
import {
  formatCancellationReason,
  formatLocalDateTime,
  projectBookingForSafeDisplay,
} from "@/utils/normalizedUtils";
import {
  X,
  AlertTriangle,
  AlertCircle,
  ArrowRight,
  RefreshCw,
} from "lucide-react";

interface CancelBookingModalProps {
  booking: NormalizedBookingDetail | null;
  isOpen: boolean;
  onClose: () => void;
  onConfirmCancel: (bookingId: string, reason: string) => void;
  onRefreshState?: () => void;
  isCancelling?: boolean;
  errorMessage?: string | null;
}

const PRESET_REASONS = [
  "Change of travel plans",
  "Need different pickup time",
  "Destination changed",
  "Booked by mistake",
  "Other",
];

export const CancelBookingModal: React.FC<CancelBookingModalProps> = ({
  booking,
  isOpen,
  onClose,
  onConfirmCancel,
  onRefreshState,
  isCancelling = false,
  errorMessage = null,
}) => {
  const [selectedPreset, setSelectedPreset] = useState(PRESET_REASONS[0]);
  const [customReason, setCustomReason] = useState("");

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isCancelling) onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isCancelling, onClose]);

  if (!isOpen || !booking) return null;

  const safe = projectBookingForSafeDisplay(booking);
  const effectiveReason = formatCancellationReason(
    selectedPreset === "Other" ? customReason : selectedPreset
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 overflow-y-auto"
      onClick={() => {
        if (!isCancelling) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="cancel-booking-modal-title"
        className="w-full max-w-md rounded-xl bg-white border border-[#E2E4E0] overflow-hidden shadow-lg text-[#111312]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="p-5 border-b border-[#F6C8C4] flex items-center justify-between bg-[#FEF3F2]">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="h-5 w-5 text-[#B42318] shrink-0" />
            <div>
              <h2
                id="cancel-booking-modal-title"
                className="text-base font-bold text-[#111312]"
              >
                Cancel Booking
              </h2>
              <p className="text-xs font-mono text-[#B42318]">
                Ref: {safe.id}
              </p>
            </div>
          </div>

          <button
            type="button"
            aria-label="Close cancellation dialog"
            onClick={onClose}
            disabled={isCancelling}
            className="p-1.5 rounded-lg text-[#B42318] hover:bg-white/70 disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 space-y-4">
          <div className="rounded-lg bg-[#F7F7F5] p-3.5 text-xs space-y-1 border border-[#E2E4E0]">
            <p className="font-bold text-[#111312]">
              {safe.originName} &rarr; {safe.destinationName}
            </p>
            <p className="text-[#4B524E]">
              Departure: {formatLocalDateTime(safe.scheduledDepartureAt)} &middot;{" "}
              {safe.seatsAllocated} reserved seat(s) &middot; Pooled Fare &#8377;
              {safe.pooledFareInr}
            </p>
          </div>

          <div>
            <label
              htmlFor="cancel-reason-select"
              className="block text-xs font-semibold text-[#111312] mb-1.5"
            >
              Reason for Cancellation
            </label>
            <select
              id="cancel-reason-select"
              value={selectedPreset}
              onChange={(e) => setSelectedPreset(e.target.value)}
              disabled={isCancelling}
              className="input-editorial px-3 py-2.5 text-xs font-medium"
            >
              {PRESET_REASONS.map((preset) => (
                <option key={preset} value={preset}>
                  {preset}
                </option>
              ))}
            </select>

            {selectedPreset === "Other" && (
              <input
                type="text"
                value={customReason}
                onChange={(e) => setCustomReason(e.target.value)}
                maxLength={255}
                disabled={isCancelling}
                placeholder="Briefly describe your cancellation reason..."
                aria-label="Custom cancellation reason"
                className="input-editorial mt-2 px-3 py-2 text-xs"
              />
            )}
          </div>

          <p className="text-xs text-[#4B524E] leading-relaxed">
            Confirming sends an atomic cancellation request to the backend,
            releasing your {safe.seatsAllocated} reserved seat(s) back to shared
            trip inventory while keeping this booking in your history.
          </p>

          {errorMessage && (
            <div
              role="alert"
              className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] p-3 text-xs text-[#B42318] space-y-2"
            >
              <div className="flex items-start gap-2 font-semibold">
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                <span>{errorMessage}</span>
              </div>
              {onRefreshState && (
                <button
                  type="button"
                  onClick={onRefreshState}
                  className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-md bg-white border border-[#F6C8C4] text-[#B42318] hover:bg-[#FDE4E1]"
                >
                  <RefreshCw className="h-3 w-3" />
                  Refresh Booking Status
                </button>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-5 border-t border-[#E2E4E0] bg-[#F7F7F5] flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            disabled={isCancelling}
            className="btn-secondary px-4 py-2 text-xs"
          >
            Keep Ride
          </button>
          <button
            type="button"
            onClick={() => onConfirmCancel(booking.id, effectiveReason)}
            disabled={isCancelling}
            className="px-4 py-2 rounded-lg text-xs font-semibold text-white bg-[#B42318] hover:bg-[#911C13] flex items-center gap-1.5 disabled:opacity-60 cursor-pointer"
          >
            {isCancelling ? "Cancelling..." : "Confirm Cancellation"}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
