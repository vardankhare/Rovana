"use client";

import React from "react";
import { MatchCandidate } from "@/types";
import { VehiclePhoto } from "./VehiclePhoto";
import {
  Users,
  Clock,
  ArrowRight,
  TrendingDown,
  CheckCircle2,
} from "lucide-react";

interface RideCardProps {
  match: MatchCandidate;
  onSelectDetails: (match: MatchCandidate) => void;
  onAcceptRide: (match: MatchCandidate) => void;
  isAccepting?: boolean;
}

export const RideCard: React.FC<RideCardProps> = ({
  match,
  onSelectDetails,
  onAcceptRide,
  isAccepting = false,
}) => {
  return (
    <div className="surface-card p-5 sm:p-6 hover:border-[#C7CBC4] transition-colors text-[#111312]">
      {/* Top Badge & Match Score */}
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex items-center gap-2">
          {match.badge_label ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md text-xs font-semibold bg-[#F7F7F5] text-[#111312] border border-[#E2E4E0]">
              {match.badge_label}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md text-xs font-semibold bg-[#F7F7F5] text-[#4B524E] border border-[#E2E4E0]">
              {match.cab_category} Class
            </span>
          )}

          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md text-xs font-semibold bg-[#ECF3F0] text-[#14533C]">
            {match.match_score}% Match Score
          </span>
        </div>

        <div className="text-right">
          <span className="text-xs text-[#6E7571] font-medium">Extra Detour: </span>
          <span className="text-xs font-bold text-[#111312]">
            +{match.detour_km} km ({match.detour_minutes} min)
          </span>
        </div>
      </div>

      {/* Vehicle and Driver Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-12 gap-4 items-center pb-4 border-b border-[#E2E4E0]">
        <div className="sm:col-span-7 flex items-center gap-3.5">
          <VehiclePhoto
            modelName={match.vehicle_model}
            src={match.vehicle_image}
            category={match.cab_category}
            size="md"
          />

          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-bold text-[#111312] text-base leading-tight">
                {match.vehicle_model}
              </h3>
              <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-[#F7F7F5] text-[#111312] border border-[#E2E4E0] font-semibold">
                {match.vehicle_plate}
              </span>
            </div>

            <p className="text-xs text-[#4B524E] mt-1 flex items-center gap-2">
              <span>{match.fuel_type}</span>
              <span>·</span>
              <span className="flex items-center gap-1">
                <Users className="h-3.5 w-3.5 text-[#6E7571]" />
                {match.filled_seats}/{match.total_capacity} seats taken ({match.available_seats} free)
              </span>
            </p>
          </div>
        </div>

        {/* Driver mini card */}
        <div className="sm:col-span-5 flex items-center sm:justify-end gap-2.5">
          <img
            src={match.driver_avatar}
            alt={match.driver_name}
            className="h-10 w-10 rounded-full object-cover border border-[#E2E4E0]"
          />
          <div className="text-left sm:text-right">
            <span className="text-xs font-bold text-[#111312] block">{match.driver_name}</span>
            <p className="text-xs text-[#4B524E]">
              <span className="font-semibold text-[#14533C]">Rating {match.driver_rating}</span> · {match.driver_trips} trips
            </p>
          </div>
        </div>
      </div>

      {/* Itinerary Preview */}
      <div className="py-3.5 space-y-2">
        <div className="flex items-center justify-between text-xs text-[#4B524E]">
          <div className="flex items-center gap-2">
            <Clock className="h-3.5 w-3.5 text-[#14533C]" />
            <span className="font-semibold text-[#111312]">Pickup around {match.estimated_pickup_time}</span>
            <span className="text-[#C7CBC4]">·</span>
            <span>Est. Drop-off {match.estimated_dropoff_time}</span>
          </div>
          <span className="font-medium text-[#6E7571]">{match.total_journey_duration_min} min journey</span>
        </div>

        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 text-xs">
          <span className="text-[#6E7571] font-medium">Stops:</span>
          {match.stops.map((stop, sIdx) => (
            <div
              key={sIdx}
              className={`flex items-center gap-1 px-2 py-0.5 rounded-md flex-shrink-0 font-medium ${
                stop.is_user
                  ? "bg-[#ECF3F0] text-[#14533C] border border-[#B7D2C6] font-semibold"
                  : "bg-[#F7F7F5] text-[#4B524E] border border-[#E2E4E0]"
              }`}
            >
              <span>
                {stop.type === "pickup" ? "Pick" : "Drop"}: {stop.location_name.split(" ")[0]}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Compatibility explanation highlights */}
      <div className="mb-4 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5 text-xs text-[#4B524E] space-y-1">
        {match.compatibility_reasons.slice(0, 2).map((reason, rIdx) => (
          <div key={rIdx} className="flex items-start gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5 text-[#14533C] mt-0.5 flex-shrink-0" />
            <span>{reason}</span>
          </div>
        ))}
      </div>

      {/* Price and Action Bar */}
      <div className="pt-3 border-t border-[#E2E4E0] flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold text-[#111312] tracking-tight">
              ₹{match.user_pooled_fare}
            </span>
            <span className="text-xs text-[#6E7571] line-through font-medium">
              ₹{match.user_solo_fare} solo
            </span>
            <span className="inline-flex items-center gap-0.5 text-xs font-semibold text-[#14533C] bg-[#ECF3F0] px-2 py-0.5 rounded-md">
              <TrendingDown className="h-3 w-3" />
              Save {match.user_savings_pct.toFixed(0)}% (₹{match.user_savings_amount})
            </span>
          </div>
          <p className="text-[11px] text-[#6E7571] mt-0.5">
            Total vehicle pooled meter: ₹{match.total_pooled_fare}
          </p>
        </div>

        <div className="flex items-center gap-2.5 w-full sm:w-auto">
          <button
            onClick={() => onSelectDetails(match)}
            className="flex-1 sm:flex-none btn-secondary px-4 py-2 text-xs"
          >
            View Route &amp; Stops
          </button>

          <button
            onClick={() => onAcceptRide(match)}
            disabled={isAccepting}
            className="flex-1 sm:flex-none btn-primary px-5 py-2 text-xs"
          >
            {isAccepting ? "Confirming..." : "Accept Ride"}
            <ArrowRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
};
