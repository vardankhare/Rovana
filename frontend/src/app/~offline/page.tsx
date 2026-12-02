"use client";

import React from "react";
import Link from "next/link";
import { RefreshCw, WifiOff, ArrowLeft, ShieldAlert } from "lucide-react";

export default function OfflinePage() {
  const handleRetry = () => {
    if (typeof window !== "undefined") {
      window.location.reload();
    }
  };

  return (
    <div className="min-h-[70vh] flex items-center justify-center py-8 px-2">
      <section
        aria-labelledby="offline-heading"
        className="w-full max-w-lg surface-card p-6 sm:p-8 space-y-5"
      >
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-lg bg-[#ECF3F0] text-[#14533C] flex items-center justify-center shrink-0">
            <WifiOff className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <p className="text-xs font-semibold text-[#14533C]">Rovana Offline Mode</p>
            <h1
              id="offline-heading"
              className="text-xl sm:text-2xl font-bold text-[#111312] tracking-tight"
            >
              You Are Currently Offline
            </h1>
          </div>
        </div>

        <p className="text-sm text-[#4B524E] leading-relaxed">
          Your device does not have an active internet connection right now.
        </p>

        <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-4 space-y-1.5 text-xs text-[#4B524E]">
          <div className="flex items-center gap-2 font-semibold text-[#111312]">
            <ShieldAlert className="h-4 w-4 text-[#14533C] shrink-0" />
            <span>Unavailable Without Connectivity</span>
          </div>
          <p className="leading-relaxed">
            For accuracy and account security, Rovana never shows stale cached rides or queues offline changes. Live GPS tracking, WebSocket updates, matching, and booking actions resume automatically once you reconnect.
          </p>
        </div>

        <div className="flex flex-col sm:flex-row items-center gap-3 pt-1">
          <button
            type="button"
            onClick={handleRetry}
            className="w-full sm:w-auto btn-primary px-5 py-2.5 text-sm"
          >
            <RefreshCw className="h-4 w-4" />
            Retry Connection
          </button>
          <Link
            href="/"
            className="w-full sm:w-auto btn-secondary px-5 py-2.5 text-sm"
          >
            <ArrowLeft className="h-4 w-4" />
            Return Home
          </Link>
        </div>
      </section>
    </div>
  );
}
