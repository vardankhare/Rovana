"use client";

import React, { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import {
  Box,
  ExternalLink,
  Eye,
  RefreshCw,
} from "lucide-react";
import type { DemoShowcaseExternal3DEmbed } from "@/types";
import { VehiclePhoto } from "@/components/VehiclePhoto";
import type { Vehicle3DCanvasProps } from "./Vehicle3DCanvas";

const DynamicVehicle3DCanvas = dynamic(() => import("./Vehicle3DCanvas"), {
  ssr: false,
  loading: () => (
    <div className="rounded-xl border border-[#E2E4E0] bg-[#EFEFED] h-[340px] flex flex-col items-center justify-center p-6 text-center space-y-2.5">
      <RefreshCw className="h-5 w-5 animate-spin text-[#14533C]" />
      <p className="text-xs font-semibold text-[#111312]">
        Initializing 3D Vehicle Viewer...
      </p>
      <p className="text-[11px] text-[#4B524E]">
        Preparing Three.js WebGL scene and vehicle geometry.
      </p>
    </div>
  ),
});

export interface Vehicle3DViewerProps extends Vehicle3DCanvasProps {
  externalEmbed?: DemoShowcaseExternal3DEmbed | null;
}

type ViewMode = "real3d" | "studio3d" | "photo2d";

export const Vehicle3DViewer: React.FC<Vehicle3DViewerProps> = ({
  externalEmbed,
  modelUrl,
  fallbackImageUrl,
  modelName,
  category,
  paintHex,
  colorName,
}) => {
  const [viewMode, setViewMode] = useState<ViewMode>(
    externalEmbed?.embed_url ? "real3d" : "studio3d"
  );
  const [embedLoaded, setEmbedLoaded] = useState<boolean>(false);
  const [embedFailed, setEmbedFailed] = useState<boolean>(false);

  useEffect(() => {
    if (
      externalEmbed?.embed_url &&
      typeof navigator !== "undefined" &&
      navigator.onLine === false
    ) {
      Promise.resolve().then(() => {
        setEmbedFailed(true);
        setViewMode("studio3d");
      });
    }
  }, [externalEmbed?.embed_url]);

  const activeRealEmbed =
    viewMode === "real3d" && Boolean(externalEmbed?.embed_url) && !embedFailed;

  if (viewMode === "photo2d") {
    return (
      <div className="rounded-xl border border-[#E2E4E0] bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold text-[#111312]">
            {modelName} · 2D Vehicle Preview
          </span>
          <div className="flex flex-wrap items-center gap-1.5">
            {externalEmbed?.embed_url && !embedFailed && (
              <button
                type="button"
                onClick={() => {
                  setEmbedLoaded(false);
                  setViewMode("real3d");
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#14533C] text-white text-[11px] font-semibold hover:bg-[#0D3828] transition-colors"
              >
                <Box className="h-3.5 w-3.5" />
                Real-Life 3D
              </button>
            )}
            <button
              type="button"
              onClick={() => setViewMode("studio3d")}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-[#E2E4E0] bg-white text-[#111312] text-[11px] font-medium hover:bg-[#EFEFED] transition-colors"
            >
              Local GLB Studio
            </button>
          </div>
        </div>
        <div className="w-full h-56 sm:h-64 rounded-lg bg-[#EFEFED] flex items-center justify-center p-4">
          <VehiclePhoto
            src={fallbackImageUrl}
            modelName={modelName}
            category={category}
            size="lg"
            className="max-h-56 w-auto"
          />
        </div>
      </div>
    );
  }

  if (activeRealEmbed && externalEmbed) {
    return (
      <div className="rounded-xl border border-[#1E2A25] bg-[#101614] overflow-hidden">
        {/* Top Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-3 sm:px-4 py-2.5 border-b border-[#1E2A25] bg-[#141D1A]">
          <div className="flex items-center gap-2 min-w-0">
            <span className="inline-flex items-center px-2 py-0.5 rounded bg-[#14533C]/40 border border-[#22C55E]/30 text-[10px] font-semibold text-[#4ADE80] shrink-0">
              Real-Life 3D Model
            </span>
            <span className="text-xs font-medium text-[#EFEFED] truncate">
              {modelName} {colorName ? `· ${colorName}` : ""}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setViewMode("studio3d")}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md border border-[#2A3832] text-[11px] font-medium text-[#D1D5D3] hover:bg-[#1E2A25] transition-colors cursor-pointer"
              title="Switch to built-in offline Three.js GLB viewer"
            >
              <Box className="h-3 w-3" />
              Local GLB Studio
            </button>
            <button
              type="button"
              onClick={() => setViewMode("photo2d")}
              className="inline-flex items-center gap-1 px-2.5 py-1.5 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md border border-[#2A3832] text-[11px] font-medium text-[#D1D5D3] hover:bg-[#1E2A25] transition-colors cursor-pointer"
              title="Switch to 2D vehicle photo"
            >
              <Eye className="h-3 w-3" />
              2D Photo
            </button>
            <a
              href={externalEmbed.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md border border-[#2A3832] text-[11px] font-medium text-[#A3B1AB] hover:text-white hover:bg-[#1E2A25] transition-colors"
              title="View original 3D model attribution on Sketchfab"
            >
              <ExternalLink className="h-3 w-3" />
            </a>
          </div>
        </div>

        {/* Interactive Sketchfab Real-Life 3D Stage */}
        <div className="relative h-[260px] sm:h-[340px] lg:h-[380px] w-full bg-[#101614]">
          <iframe
            title={`${modelName} interactive real-life 3D model`}
            src={externalEmbed.embed_url}
            className="w-full h-full border-0"
            allow="autoplay; fullscreen"
            loading="lazy"
            onLoad={() => setEmbedLoaded(true)}
            onError={() => {
              setEmbedFailed(true);
              setViewMode("studio3d");
            }}
          />

          {!embedLoaded && (
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center bg-[#101614]/85 px-4 text-center space-y-2">
              <RefreshCw className="h-5 w-5 animate-spin text-[#4ADE80]" />
              <p className="text-xs font-semibold text-[#EFEFED]">
                Loading real-life 3D {modelName}...
              </p>
              <p className="text-[11px] text-[#94A19B]">
                Streaming interactive Sketchfab 3D model (or switch to Local GLB Studio anytime).
              </p>
            </div>
          )}
        </div>

        {/* Footer Attribution & Interaction Hint */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 px-3 sm:px-4 py-2.5 border-t border-[#1E2A25] bg-[#141D1A] text-[11px] text-[#94A19B]">
          <span>
            Touch/drag to rotate · Pinch/scroll to zoom · Demo Showcase Vehicle
          </span>
          <span>
            Model: {externalEmbed.model_title} by {externalEmbed.author} ({externalEmbed.license})
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {externalEmbed?.embed_url && !embedFailed && (
        <div className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg border border-[#E2E4E0] bg-white text-[11px] text-[#4B524E]">
          <span>Viewing offline built-in Three.js GLB studio model.</span>
          <button
            type="button"
            onClick={() => {
              setEmbedLoaded(false);
              setViewMode("real3d");
            }}
            className="inline-flex items-center gap-1 font-semibold text-[#14533C] hover:underline"
          >
            <Box className="h-3.5 w-3.5" />
            Switch to Real-Life 3D Model
          </button>
        </div>
      )}
      <DynamicVehicle3DCanvas
        modelUrl={modelUrl}
        fallbackImageUrl={fallbackImageUrl}
        modelName={modelName}
        category={category}
        paintHex={paintHex}
        colorName={colorName}
      />
    </div>
  );
};
