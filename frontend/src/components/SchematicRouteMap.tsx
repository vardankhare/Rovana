"use client";

import React from "react";
import dynamic from "next/dynamic";
import { LiveLocationPoint, RouteProgressSnapshot, StopPoint } from "@/types";
import { Compass } from "lucide-react";

interface SchematicRouteMapProps {
  stops: StopPoint[];
  distanceKm?: number;
  durationMin?: number;
  interactive?: boolean;
  compact?: boolean;
  liveLocation?: LiveLocationPoint | null;
  routeProgress?: RouteProgressSnapshot | null;
}

// Dynamically import the real interactive Leaflet map to guarantee SSR-safe execution
const RealLeafletMap = dynamic(() => import("./RealLeafletMap"), {
  ssr: false,
  loading: () => (
    <div className="relative w-full h-[380px] sm:h-[420px] rounded-xl border border-[#E2E4E0] bg-[#EFEFED] flex flex-col items-center justify-center p-6 text-center">
      <div className="flex items-center justify-center w-11 h-11 rounded-full bg-white border border-[#E2E4E0] text-[#14533C] mb-3">
        <Compass className="h-5 w-5 animate-spin text-[#14533C]" />
      </div>
      <h4 className="text-sm font-bold text-[#111312]">Loading Mumbai Route Map</h4>
      <p className="text-xs text-[#4B524E] mt-1 max-w-sm">
        Initializing street layers, corridor geometry, and stop sequence...
      </p>
    </div>
  ),
});

export const SchematicRouteMap: React.FC<SchematicRouteMapProps> = (props) => {
  return <RealLeafletMap {...props} />;
};

export default SchematicRouteMap;
