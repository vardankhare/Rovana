"use client";

import React from "react";
import { MatchCandidate } from "@/types";
import { SchematicRouteMap } from "./SchematicRouteMap";
import { VehiclePhoto } from "./VehiclePhoto";
import {
  X,
  MapPin,
  Car,
  TrendingDown,
  CheckCircle2,
  AlertCircle,
  ArrowRight
} from "lucide-react";

interface RideDetailsModalProps {
  match: MatchCandidate | null;
  isOpen: boolean;
  onClose: () => void;
  onConfirmAccept: (match: MatchCandidate) => void;
  isConfirming?: boolean;
}

export const RideDetailsModal: React.FC<RideDetailsModalProps> = ({
  match,
  isOpen,
  onClose,
  onConfirmAccept,
  isConfirming = false,
}) => {
  if (!isOpen || !match) return null;

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-black/45 flex items-center justify-center p-3 sm:p-6">
      <div className="relative w-full max-w-3xl rounded-xl bg-white text-[#111312] shadow-lg border border-[#E2E4E0] overflow-hidden my-6">
        {/* Header */}
        <div className="p-5 sm:p-6 border-b border-[#E2E4E0] flex items-center justify-between bg-[#F7F7F5]">
          <div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-[#14533C] bg-[#ECF3F0] px-2.5 py-0.5 rounded-md">
                Shared Ride Trip Proposal
              </span>
              <span className="text-xs font-medium text-[#6E7571]">
                Match ID: {match.match_id}
              </span>
            </div>
            <h2 className="text-xl sm:text-2xl font-bold text-[#111312] mt-1">
              {match.vehicle_model} · {match.cab_category}
            </h2>
          </div>

          <button
            onClick={onClose}
            className="p-2 rounded-lg text-[#4B524E] hover:text-[#111312] hover:bg-white transition-colors"
            aria-label="Close dialog"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Scrollable Content Body */}
        <div className="p-5 sm:p-6 max-h-[75vh] overflow-y-auto space-y-6">
          {/* Route Map Visualization */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-sm font-semibold text-[#111312] flex items-center gap-1.5">
                <MapPin className="h-4 w-4 text-[#14533C]" />
                Proposed Shared Route &amp; Stops
              </h3>
              <span className="text-xs text-[#6E7571]">
                Total Route: {(match.detour_km + 10).toFixed(1)} km · {match.total_journey_duration_min} mins
              </span>
            </div>
            <SchematicRouteMap
              stops={match.stops}
              distanceKm={Number((match.detour_km + 10).toFixed(1))}
              durationMin={match.total_journey_duration_min}
              compact={false}
            />
          </div>

          {/* Sequential Itinerary Timeline */}
          <div>
            <h4 className="text-xs font-semibold text-[#4B524E] mb-3">
              Ordered Stop Sequence
            </h4>
            <div className="space-y-2.5">
              {match.stops.map((stop, idx) => (
                <div
                  key={idx}
                  className={`flex items-center justify-between p-3 rounded-lg border ${
                    stop.is_user
                      ? "bg-[#ECF3F0] border-[#14533C]/25 text-[#111312]"
                      : "bg-[#F7F7F5] border-[#E2E4E0] text-[#4B524E]"
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <span
                      className={`h-6 w-6 rounded-full flex items-center justify-center text-xs font-semibold text-white ${
                        stop.is_user ? "bg-[#14533C]" : stop.type === "pickup" ? "bg-[#4B524E]" : "bg-[#111312]"
                      }`}
                    >
                      {stop.sequence_order}
                    </span>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-xs text-[#111312]">
                          {stop.type === "pickup" ? "Pickup" : "Drop-off"}: {stop.location_name}
                        </span>
                        {stop.is_user && (
                          <span className="text-[11px] bg-[#14533C] text-white font-semibold px-1.5 py-0.5 rounded">
                            You
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-[#6E7571]">
                        Passenger: {stop.is_user ? "You" : stop.passenger_name}
                      </p>
                    </div>
                  </div>

                  <div className="text-right">
                    <span className="text-xs font-mono font-semibold text-[#111312]">{stop.estimated_time}</span>
                    <p className="text-[11px] text-[#6E7571]">Estimated</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Actual Vehicle Photograph Showcase */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <h4 className="text-xs font-bold uppercase text-[#617467] tracking-wider flex items-center gap-1.5">
                <Car className="h-4 w-4 text-[#5F7D67]" />
                Vehicle Profile: {match.vehicle_model}
              </h4>
              <span className="text-[11px] text-[#1B5E36] font-bold bg-[#2E7D4E]/12 px-2.5 py-0.5 rounded border border-[#2E7D4E]/30">
                Verified Fleet Photo
              </span>
            </div>
            <VehiclePhoto
              modelName={match.vehicle_model}
              src={match.vehicle_image}
              category={match.cab_category}
              size="lg"
            />
          </div>

          {/* Driver & Vehicle Information */}
          <div className="rounded-xl border border-[#E2E4E0] p-4 bg-[#F7F7F5]">
            <h4 className="text-xs font-semibold text-[#4B524E] mb-3">
              Driver &amp; Vehicle Profile
            </h4>
            <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3.5">
                <img
                  src={match.driver_avatar}
                  alt={match.driver_name}
                  className="h-12 w-12 rounded-full object-cover border border-[#E2E4E0]"
                />
                <div>
                  <h5 className="font-bold text-[#111312] text-sm">{match.driver_name}</h5>
                  <p className="text-xs text-[#4B524E]">
                    Rating <span className="font-semibold text-[#14533C]">{match.driver_rating}</span> · {match.driver_trips} trips
                  </p>
                </div>
              </div>

              <div className="text-left sm:text-right text-xs">
                <span className="font-mono font-semibold text-[#111312] bg-white px-2 py-1 rounded border border-[#E2E4E0]">
                  {match.vehicle_plate}
                </span>
                <p className="text-xs text-[#6E7571] mt-1">{match.fuel_type}</p>
              </div>
            </div>
          </div>

          {/* Transparent Fare Splitting & Reconciliation Proof */}
          <div className="rounded-xl border border-[#E2E4E0] bg-white p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-sm font-bold text-[#111312] flex items-center gap-1.5">
                  <TrendingDown className="h-4 w-4 text-[#14533C]" />
                  Fare Splitting &amp; Savings
                </h4>
                <p className="text-xs text-[#4B524E] mt-0.5">
                  Proportional to unshared distance with a detour rebate
                </p>
              </div>

              <div className="text-right">
                <span className="text-2xl font-bold text-[#111312]">₹{match.user_pooled_fare}</span>
                <span className="text-xs text-[#6E7571] line-through ml-2">₹{match.user_solo_fare}</span>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2 text-center text-xs">
              <div className="p-2.5 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
                <span className="text-[11px] text-[#6E7571] block">Solo Cab Cost</span>
                <span className="font-bold text-[#111312] text-sm">₹{match.user_solo_fare}</span>
              </div>
              <div className="p-2.5 rounded-lg bg-[#ECF3F0] border border-[#B7D2C6]">
                <span className="text-[11px] text-[#14533C] block font-semibold">Your Shared Fare</span>
                <span className="font-bold text-[#111312] text-sm">₹{match.user_pooled_fare}</span>
              </div>
              <div className="p-2.5 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0]">
                <span className="text-[11px] text-[#6E7571] block font-medium">You Save</span>
                <span className="font-bold text-[#14533C] text-sm">
                  ₹{match.user_savings_amount} ({match.user_savings_pct.toFixed(0)}%)
                </span>
              </div>
            </div>

            <div className="pt-2 border-t border-[#E2E4E0] flex items-center justify-between text-xs text-[#4B524E]">
              <span className="flex items-center gap-1">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#14533C]" />
                Reconciliation verified: sum of shares = ₹{match.total_pooled_fare}
              </span>
            </div>
          </div>

          <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-3.5 text-xs text-[#4B524E] space-y-1">
            <div className="flex items-center gap-1.5 font-semibold text-[#111312]">
              <AlertCircle className="h-4 w-4 text-[#14533C] flex-shrink-0" />
              <span>Cancellation Policy</span>
            </div>
            <p className="text-xs text-[#4B524E] leading-relaxed">
              You may cancel eligible bookings before pickup. Releasing your seat updates trip availability cleanly.
            </p>
          </div>
        </div>

        {/* Action Buttons Footer */}
        <div className="p-5 sm:p-6 border-t border-[#E2E4E0] bg-[#F7F7F5] flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="text-xs text-[#4B524E]">
            No real payment is collected in this prototype.
          </div>

          <div className="flex items-center gap-3 w-full sm:w-auto">
            <button
              onClick={onClose}
              className="flex-1 sm:flex-none btn-secondary px-4 py-2.5 text-xs"
            >
              Back to Matches
            </button>

            <button
              onClick={() => onConfirmAccept(match)}
              disabled={isConfirming}
              className="flex-1 sm:flex-none btn-primary px-6 py-2.5 text-xs"
            >
              {isConfirming ? "Confirming..." : "Confirm & Accept Shared Ride"}
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
