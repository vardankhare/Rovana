"use client";

import React from "react";
import Link from "next/link";

export const Footer: React.FC = () => {
  return (
    <footer className="mt-16 border-t border-[#E2E4E0] bg-white pt-10 pb-24 lg:pb-10 text-[#4B524E] text-xs">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 lg:px-10">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-8 pb-8">
          <div className="md:col-span-5 space-y-3">
            <div className="flex items-center gap-2">
              <span className="h-7 w-7 rounded-lg overflow-hidden bg-[#030507] border border-[#28302C]/40 flex items-center justify-center shrink-0">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src="/icons/brand-mark.png"
                  alt=""
                  aria-hidden="true"
                  className="h-full w-full object-cover"
                />
              </span>
              <span className="font-bold text-base text-[#111312]">Rovana</span>
            </div>
            <p className="text-[#4B524E] text-xs leading-relaxed max-w-sm">
              Shared urban mobility platform built for direction-matched cab pooling, verified drivers, and transparent booking coordination.
            </p>
          </div>

          <div className="md:col-span-3 space-y-2.5">
            <h4 className="font-semibold text-[#111312] text-xs">Platform</h4>
            <ul className="space-y-2 text-xs">
              <li><Link href="/demo" className="font-semibold text-[#14533C] hover:underline transition-colors">Explore Demo Ride</Link></li>
              <li><Link href="/book" className="hover:text-[#14533C] transition-colors">Book a Ride</Link></li>
              <li><Link href="/matches" className="hover:text-[#14533C] transition-colors">Find Shared Rides</Link></li>
              <li><Link href="/trips" className="hover:text-[#14533C] transition-colors">My Bookings</Link></li>
              <li><Link href="/driver" className="hover:text-[#14533C] transition-colors">Driver Hub</Link></li>
            </ul>
          </div>

          <div className="md:col-span-4 space-y-2.5">
            <h4 className="font-semibold text-[#111312] text-xs">Operations & Account</h4>
            <ul className="space-y-2 text-xs">
              <li><Link href="/how-it-works" className="hover:text-[#14533C] transition-colors">How It Works</Link></li>
              <li><Link href="/login" className="hover:text-[#14533C] transition-colors">Sign In</Link></li>
              <li><Link href="/signup" className="hover:text-[#14533C] transition-colors">Create Account</Link></li>
            </ul>
            <p className="text-[11px] text-[#6E7571] leading-relaxed pt-1">
              Safety incident reporting alerts platform administrators and does not dispatch public emergency responders.
            </p>
          </div>
        </div>

        <div className="pt-5 border-t border-[#E2E4E0] flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-[#6E7571] text-[11px]">
          <p>© 2026 Rovana Mobility · Last updated: November 27, 2026</p>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                if (typeof window !== "undefined") {
                  window.dispatchEvent(
                    new CustomEvent("rovana:open-cookie-preferences")
                  );
                }
              }}
              className="no-print hover:text-[#14533C] underline cursor-pointer"
            >
              Cookie Preferences
            </button>
            <p>Your route. Shared with others.</p>
          </div>
        </div>
      </div>
    </footer>
  );
};
