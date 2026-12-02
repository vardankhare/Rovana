"use client";

import React, { useState, useEffect, useMemo } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  MapPin,
  ShieldCheck,
  Navigation,
  Users,
  Clock,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import { api } from "@/services/api";
import { Location } from "@/types";
import { haversineKm } from "@/utils/normalizedUtils";

const WORKFLOW_STEPS = [
  {
    number: "01",
    title: "Find your route",
    description:
      "Select your pickup hub, drop-off destination, departure time window, seat count, and acceptable detour threshold.",
  },
  {
    number: "02",
    title: "Match with travellers",
    description:
      "Rovana filters compatible ride requests and driver-published trips by route direction, timing overlap, luggage, and accessibility.",
  },
  {
    number: "03",
    title: "Confirm your shared ride",
    description:
      "Inspect the ordered stop sequence, driver and vehicle details, and passenger seat allocation before reserving atomically.",
  },
  {
    number: "04",
    title: "Track your journey",
    description:
      "Follow live GPS updates over authenticated WebSockets, view recalculated stop ETAs, and coordinate through arrival.",
  },
];

const CAPABILITIES = [
  {
    title: "Route-based ride matching",
    detail:
      "Deterministic directional and detour evaluation pairs requests travelling along shared urban corridors without backtracking.",
  },
  {
    title: "Ride requests & match offers",
    detail:
      "Create normalized ride requests, refresh live corridor offers, and accept compatible proposals with seat-level locking.",
  },
  {
    title: "Driver trip publishing",
    detail:
      "Verified drivers publish scheduled corridor trips with vehicle seat capacity, luggage limits, and route stop management.",
  },
  {
    title: "Booking & lifecycle management",
    detail:
      "Atomic seat reservations, idempotent booking confirmations, and clean cancellation state transitions keep trip counts accurate.",
  },
  {
    title: "GPS tracking & WebSockets",
    detail:
      "Real-time location broadcasts enforce coordinate bounds, freshness validation, deviation alerts, and automatic trip-end teardown.",
  },
  {
    title: "Shared trip coordination",
    detail:
      "Ordered stop timelines and privacy-masked passenger summaries help co-riders coordinate pickups without exposing phone numbers or emails.",
  },
  {
    title: "Driver & vehicle verification",
    detail:
      "Drivers and vehicles require explicit administrator verification and non-expired driver licenses before publishing trips or receiving offers.",
  },
  {
    title: "Safety incident reporting",
    detail:
      "Participants can submit in-trip safety reports stored persistently in the database and routed directly to platform administrators.",
  },
];

const SAFETY_CONTROLS = [
  "Administrator approval required for every driver profile and vehicle registration.",
  "Automatic license expiry enforcement blocks trip publishing, offer matching, and trip start for expired licenses.",
  "Authenticated JWT sessions with server-side session revocation on sign-out and account suspension.",
  "Privacy-masked rider projections hide co-passenger email addresses, phone numbers, and vehicle plate numbers where restricted.",
  "In-trip safety reporting notifies available platform administrators immediately.",
];

export default function HomePage() {
  const router = useRouter();
  const [locations, setLocations] = useState<Location[]>([]);
  const [pickup, setPickup] = useState("csmt");
  const [dropoff, setDropoff] = useState("bkc");
  const [pickupTime, setPickupTime] = useState("09:30");
  const [passengers, setPassengers] = useState(1);
  const [quickSearchError, setQuickSearchError] = useState<string | null>(null);

  useEffect(() => {
    api.getLocations().then(setLocations).catch(() => {});
  }, []);

  const selectedCorridor = useMemo(() => {
    const start = locations.find((loc) => loc.id === pickup);
    const end = locations.find((loc) => loc.id === dropoff);
    if (!start || !end || start.id === end.id) return null;
    const directKm = haversineKm(start.lat, start.lng, end.lat, end.lng);
    const roadKm = Math.max(1.2, Math.round(directKm * 1.28 * 10) / 10);
    const estMinutes = Math.max(10, Math.round((roadKm / 26) * 60));
    return {
      start,
      end,
      roadKm,
      estMinutes,
    };
  }, [locations, pickup, dropoff]);

  const handleQuickSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (!pickup || !dropoff || pickup === dropoff) {
      setQuickSearchError("Choose distinct pickup and drop-off hubs to continue.");
      return;
    }
    setQuickSearchError(null);
    const params = new URLSearchParams({
      pickup,
      dropoff,
      time: pickupTime,
      passengers: String(passengers),
    });
    router.push(`/book?${params.toString()}`);
  };

  return (
    <div className="lg:-mt-8 space-y-20 sm:space-y-24 text-[#111312]">
      {/* ================= HERO SECTION ================= */}
      <div className="relative">
      <section className="relative left-1/2 isolate flex min-h-[560px] w-screen -translate-x-1/2 items-center overflow-hidden bg-[#101512] sm:min-h-[640px]">
        <Image
          src="/images/airport-transfer-hero.png"
          alt=""
          fill
          priority
          sizes="(max-width: 1152px) 100vw, 1152px"
          className="object-cover object-[65%_center] sm:object-center"
          aria-hidden="true"
        />
        <div className="absolute inset-0 bg-[#101512]/60 sm:bg-gradient-to-r sm:from-[#101512]/90 sm:via-[#101512]/65 sm:to-[#101512]/15" />
        <div data-intro="hero-copy" className="relative z-10 max-w-2xl space-y-6 px-6 py-12 text-white sm:px-10 lg:px-14">
            <span className="inline-block px-3 py-1 rounded-md border border-white/30 bg-white/15 text-white text-xs font-semibold backdrop-blur-sm">
              Shared mobility
            </span>

            <h1 className="text-4xl sm:text-5xl font-bold text-white leading-[1.08] tracking-[-0.025em]">
              Your route. Shared with others.
            </h1>

            <p className="text-base sm:text-lg text-white/90 leading-relaxed max-w-lg">
              Find people travelling in the same direction, share a cab, and coordinate your journey from booking to arrival.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link href="/demo" className="btn-primary px-5 py-3 text-sm">
                Explore Demo Ride
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link href="/book" className="btn-secondary !border-white/60 !bg-black/25 !text-white px-5 py-3 text-sm hover:!bg-black/40">
                Find a ride
              </Link>
              <Link href="/driver" className="btn-secondary !border-white/60 !bg-black/25 !text-white px-5 py-3 text-sm hover:!bg-black/40">
                Offer a ride
              </Link>
            </div>
        </div>
      </section>

      {/* Functional Corridor Route Bar */}
      <form
          data-intro="hero-search"
          onSubmit={handleQuickSearch}
          className="mt-16 relative z-10 mx-3 surface-card p-4 sm:mx-6 sm:p-5 lg:mx-8"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-3.5 items-end">
            <div className="lg:col-span-4">
              <label
                htmlFor="hero-pickup"
                className="block text-xs font-semibold text-[#4B524E] mb-1.5"
              >
                Pickup hub
              </label>
              <div className="relative">
                <MapPin className="h-4 w-4 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <select
                  id="hero-pickup"
                  value={pickup}
                  onChange={(e) => {
                    setPickup(e.target.value);
                    if (quickSearchError) setQuickSearchError(null);
                  }}
                  className="input-editorial pl-9 pr-3 py-2.5 text-sm font-medium"
                >
                  {locations.length === 0 ? (
                    <option value="csmt">CSMT</option>
                  ) : (
                    locations.map((loc) => (
                      <option key={loc.id} value={loc.id}>
                        {loc.name}
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>

            <div className="lg:col-span-4">
              <label
                htmlFor="hero-dropoff"
                className="block text-xs font-semibold text-[#4B524E] mb-1.5"
              >
                Drop-off destination
              </label>
              <div className="relative">
                <Navigation className="h-4 w-4 text-[#14533C] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <select
                  id="hero-dropoff"
                  value={dropoff}
                  onChange={(e) => {
                    setDropoff(e.target.value);
                    if (quickSearchError) setQuickSearchError(null);
                  }}
                  className="input-editorial pl-9 pr-3 py-2.5 text-sm font-medium"
                >
                  {locations.length === 0 ? (
                    <option value="bkc">Bandra Kurla Complex (BKC)</option>
                  ) : (
                    locations.map((loc) => (
                      <option key={loc.id} value={loc.id}>
                        {loc.name}
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>

            <div className="lg:col-span-2">
              <label
                htmlFor="hero-time"
                className="block text-xs font-semibold text-[#4B524E] mb-1.5"
              >
                Departure
              </label>
              <div className="relative">
                <Clock className="h-4 w-4 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  id="hero-time"
                  type="time"
                  value={pickupTime}
                  onChange={(e) => setPickupTime(e.target.value)}
                  className="input-editorial pl-9 pr-3 py-2.5 text-sm font-medium"
                />
              </div>
            </div>

            <div className="sm:col-span-2 lg:col-span-2 flex flex-col sm:flex-row items-stretch sm:items-end gap-2">
              <div className="flex-1 min-w-0 w-full sm:w-auto">
                <label
                  htmlFor="hero-seats"
                  className="mb-1.5 flex items-center justify-between gap-2 text-xs font-semibold text-[#4B524E]"
                >
                  <span>Seats</span>
                  <span aria-live="polite" className="text-[#14533C]">
                    {passengers} {passengers === 1 ? "member" : "members"}
                  </span>
                </label>
                <div className="relative">
                  <Users className="h-4 w-4 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <select
                    id="hero-seats"
                    value={passengers}
                    onChange={(e) => setPassengers(Number(e.target.value))}
                    className="input-editorial pl-9 pr-2 py-2.5 text-sm font-medium"
                  >
                    <option value={1}>1</option>
                    <option value={2}>2</option>
                    <option value={3}>3</option>
                  </select>
                </div>
              </div>
              <button
                type="submit"
                className="btn-primary w-full px-4 py-2.5 text-sm shrink-0 sm:w-auto"
              >
                Continue
              </button>
            </div>
          </div>

          {quickSearchError && (
            <p
              role="alert"
              className="mt-3 text-xs font-medium text-[#B42318] flex items-center gap-1.5"
            >
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              {quickSearchError}
            </p>
          )}
      </form>
      </div>

      {/* ================= FOUR-POINT WORKFLOW GRID ================= */}
      <section className="space-y-8">
        <div className="max-w-2xl space-y-2">
          <h2 className="text-2xl sm:text-3xl font-bold text-[#111312]">
            How Rovana works
          </h2>
          <p className="text-sm sm:text-base text-[#4B524E] leading-relaxed">
            Every trip follows a clear operational sequence from route matching through live arrival.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-8">
          {WORKFLOW_STEPS.map((step) => (
            <div
              key={step.number}
              className="pt-5 border-t border-[#C7CBC4] space-y-2.5"
            >
              <span className="text-xs font-semibold text-[#14533C] tracking-wide block">
                {step.number}
              </span>
              <h3 className="text-base font-bold text-[#111312]">{step.title}</h3>
              <p className="text-sm text-[#4B524E] leading-relaxed">
                {step.description}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* ================= CAPABILITIES OVERVIEW ================= */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-10 border-t border-[#E2E4E0] pt-14">
        <div className="lg:col-span-4 space-y-3">
          <h2 className="text-2xl sm:text-3xl font-bold text-[#111312]">
            Built around real shared transit
          </h2>
          <p className="text-sm text-[#4B524E] leading-relaxed">
            Passenger discovery, driver trip management, live corridor telemetry, and administrative safety controls operate on one unified system.
          </p>
          <div className="pt-2">
            <Link
              href="/how-it-works"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#14533C] hover:underline"
            >
              Read matching methodology
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>

        <div className="lg:col-span-8 grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-7">
          {CAPABILITIES.map((cap) => (
            <div key={cap.title} className="space-y-1.5">
              <h3 className="text-sm font-bold text-[#111312]">{cap.title}</h3>
              <p className="text-sm text-[#4B524E] leading-relaxed">{cap.detail}</p>
            </div>
          ))}
        </div>
      </section>

      {/* ================= LIVE CORRIDOR DEMONSTRATION ================= */}
      <section className="surface-card p-6 sm:p-8 lg:p-10">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
          <div className="lg:col-span-5 space-y-3">
            <span className="inline-block px-2.5 py-1 rounded-md bg-[#EFEFED] text-[#4B524E] text-xs font-semibold">
              Corridor estimation
            </span>
            <h2 className="text-2xl font-bold text-[#111312]">
              Inspect route geometry before booking
            </h2>
            <p className="text-sm text-[#4B524E] leading-relaxed">
              The quick route selector above uses live hub coordinates from the Rovana backend to estimate road distance and travel duration prior to creating a ride request.
            </p>
            <div className="pt-2">
              <Link href="/matches" className="btn-secondary px-4 py-2 text-xs">
                Open Match Offers
              </Link>
            </div>
          </div>

          <div className="lg:col-span-7 bg-[#F7F7F5] rounded-xl border border-[#E2E4E0] p-5 sm:p-6 space-y-5">
            {selectedCorridor ? (
              <>
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-4 border-b border-[#E2E4E0]">
                  <div>
                    <p className="text-xs font-medium text-[#6E7571]">Selected corridor</p>
                    <p className="text-base font-bold text-[#111312] mt-0.5">
                      {selectedCorridor.start.name} to {selectedCorridor.end.name}
                    </p>
                  </div>
                  <span className="inline-flex items-center px-2.5 py-1 rounded-md bg-[#ECF3F0] text-[#14533C] text-xs font-semibold self-start sm:self-auto">
                    Active corridor hubs
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="bg-white rounded-lg border border-[#E2E4E0] p-4">
                    <p className="text-xs text-[#6E7571]">Estimated road distance</p>
                    <p className="text-xl font-bold text-[#111312] mt-1">
                      {selectedCorridor.roadKm} km
                    </p>
                  </div>
                  <div className="bg-white rounded-lg border border-[#E2E4E0] p-4">
                    <p className="text-xs text-[#6E7571]">Estimated travel time</p>
                    <p className="text-xl font-bold text-[#111312] mt-1">
                      {selectedCorridor.estMinutes} min
                    </p>
                  </div>
                  <div className="bg-white rounded-lg border border-[#E2E4E0] p-4">
                    <p className="text-xs text-[#6E7571]">Requested seats</p>
                    <p className="text-xl font-bold text-[#14533C] mt-1">
                      {passengers} {passengers === 1 ? "seat" : "seats"}
                    </p>
                  </div>
                </div>
              </>
            ) : (
              <p className="text-sm text-[#4B524E]">
                Select two distinct transit hubs in the route bar above to preview corridor distance and travel time.
              </p>
            )}
          </div>
        </div>
      </section>

      {/* ================= TRUST & SAFETY ================= */}
      <section className="grid grid-cols-1 lg:grid-cols-12 gap-10 border-t border-[#E2E4E0] pt-14">
        <div className="lg:col-span-5 space-y-3">
          <div className="inline-flex items-center gap-2 text-xs font-semibold text-[#14533C]">
            <ShieldCheck className="h-4 w-4" />
            <span>Trust & operational safety</span>
          </div>
          <h2 className="text-2xl sm:text-3xl font-bold text-[#111312]">
            Verification and accountability built into every trip
          </h2>
          <p className="text-sm text-[#4B524E] leading-relaxed">
            Platform access, driver eligibility, and trip execution follow enforced server-side checks from registration to trip completion.
          </p>
        </div>

        <div className="lg:col-span-7 space-y-4">
          <ul className="space-y-3">
            {SAFETY_CONTROLS.map((item) => (
              <li
                key={item}
                className="flex items-start gap-3 pb-3 border-b border-[#E2E4E0] last:border-b-0 last:pb-0 text-sm text-[#111312]"
              >
                <CheckCircle2 className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
                <span>{item}</span>
              </li>
            ))}
          </ul>

          <div className="rounded-lg bg-[#EFEFED] border border-[#E2E4E0] p-4 text-xs text-[#4B524E] leading-relaxed space-y-2">
            <p>
              Safety reports submitted inside an active trip create persistent incident records and notify platform administrators. Rovana does not automatically contact police or public emergency services—call local emergency responders directly if you are in immediate danger.
            </p>
            <p className="text-[11px] text-[#6E7571]">
              Platform documentation last updated: <time dateTime="2026-11-27">November 27, 2026</time>
            </p>
          </div>
        </div>
      </section>

      {/* ================= FINAL CTA ================= */}
      <section className="surface-card p-8 sm:p-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
        <div className="space-y-1.5 max-w-xl">
          <h2 className="text-2xl font-bold text-[#111312]">
            Ready to coordinate your next shared journey?
          </h2>
          <p className="text-sm text-[#4B524E]">
            Request a corridor seat as a passenger or register your vehicle as a driver.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 shrink-0">
          <Link href="/book" className="btn-primary px-5 py-2.5 text-sm">
            Find a ride
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link href="/signup" className="btn-secondary px-5 py-2.5 text-sm">
            Create account
          </Link>
        </div>
      </section>
    </div>
  );
}
