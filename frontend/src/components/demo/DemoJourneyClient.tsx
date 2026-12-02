"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Award,
  Car,
  CheckCircle2,
  Clock,
  Compass,
  MapPin,
  Navigation as NavIcon,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  Route,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
} from "lucide-react";
import { api } from "@/services/api";
import {
  DemoJourneyActionKey,
  DemoJourneyState,
  NormalizedMatchOffer,
} from "@/types";
import { SchematicRouteMap } from "@/components/SchematicRouteMap";
import { OfferCard } from "@/components/OfferCard";
import { StatusPill } from "@/components/StatusPill";
import { VehiclePhoto } from "@/components/VehiclePhoto";
import { formatLocalDateTime } from "@/utils/normalizedUtils";

const DEMO_SESSION_STORAGE_KEY = "rovana_demo_session_id";

function getOrCreateDemoSessionId(): string {
  if (typeof window === "undefined") return "demo_sess_ssr";
  try {
    const existing = window.sessionStorage.getItem(DEMO_SESSION_STORAGE_KEY);
    if (existing && /^[a-zA-Z0-9_-]{4,64}$/.test(existing)) {
      return existing;
    }
    const generated = `demo_sess_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
    window.sessionStorage.setItem(DEMO_SESSION_STORAGE_KEY, generated);
    return generated;
  } catch {
    return "demo_sess_local";
  }
}

export const DemoJourneyClient: React.FC = () => {
  const [state, setState] = useState<DemoJourneyState | null>(null);
  const [sessionId, setSessionId] = useState<string>("");
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isMutating, setIsMutating] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [safetyNote, setSafetyNote] = useState<string>(
    "Route check & passenger coordination test"
  );
  const [showSafetyBox, setShowSafetyBox] = useState<boolean>(false);

  const loadInitialDemoState = useCallback(async (isRetry = false) => {
    if (isRetry) {
      setIsLoading(true);
      setErrorMessage(null);
    }
    const sid = getOrCreateDemoSessionId();
    try {
      const next = await api.getDemoJourneyState(sid);
      setSessionId(sid);
      setState(next);
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Unable to initialize the interactive demo ride."
      );
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const sid = getOrCreateDemoSessionId();
    api
      .getDemoJourneyState(sid)
      .then((next) => {
        if (!active) return;
        setSessionId(sid);
        setState(next);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "Unable to initialize the interactive demo ride."
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleAction = useCallback(
    async (action: DemoJourneyActionKey, note?: string) => {
      if (isMutating) return;
      const activeSid = sessionId || getOrCreateDemoSessionId();
      setIsMutating(true);
      setErrorMessage(null);
      try {
        const updated = await api.runDemoJourneyAction({
          session_id: activeSid,
          action,
          ...(note ? { safety_note: note } : {}),
        });
        setState(updated);
        if (action === "reset") {
          setShowSafetyBox(false);
        }
      } catch (err) {
        setErrorMessage(
          err instanceof Error ? err.message : "Demo step transition failed."
        );
      } finally {
        setIsMutating(false);
      }
    },
    [isMutating, sessionId]
  );

  if (isLoading && !state) {
    return (
      <div className="py-16 text-center space-y-3 text-[#4B524E]">
        <RefreshCw className="h-6 w-6 animate-spin mx-auto text-[#14533C]" />
        <p className="text-sm font-medium">
          Loading Mumbai Airport interactive shared ride demo...
        </p>
      </div>
    );
  }

  if (!state) {
    return (
      <div className="surface-card p-6 sm:p-8 max-w-xl mx-auto my-8 space-y-4 text-[#111312]">
        <div className="flex items-start gap-2.5 text-[#B42318]">
          <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" />
          <div>
            <h1 className="text-base font-bold">Demo Journey Unavailable</h1>
            <p className="text-xs text-[#4B524E] mt-1">
              {errorMessage || "Ensure the Rovana backend server is running."}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void loadInitialDemoState(true)}
          className="btn-primary px-4 py-2 text-xs"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry Demo Setup
        </button>
      </div>
    );
  }

  const { scenario, driver, vehicle, fare_summary, current_stage } = state;
  const paxA = scenario.passenger_a;
  const paxB = scenario.passenger_b;
  const routeDistance =
    state.route_progress?.total_distance_km ??
    scenario.corridor.total_pooled_distance_km;
  const routeDuration = scenario.corridor.total_pooled_duration_min;

  return (
    <div className="space-y-6 text-[#111312]">
      {/* Persistent DEMO MODE Header Banner */}
      <section
        aria-label="Demo mode banner"
        className="rounded-xl border border-[#F0D6B3] bg-[#FDF6EC] px-4 py-3.5 sm:px-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
      >
        <div className="flex items-start gap-3">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#9A5B13] text-white text-[11px] font-bold tracking-wide shrink-0 mt-0.5">
            <Sparkles className="h-3 w-3" />
            DEMO MODE
          </span>
          <div className="space-y-0.5">
            <p className="text-xs sm:text-sm font-bold text-[#111312]">
              Guided Presentation Walkthrough — Mumbai Airport Shared Cab Pooling
            </p>
            <p className="text-[11px] sm:text-xs text-[#4B524E]">
              Isolated presentation sandbox. Zero real users, bookings, OTPs, SMS, emails, or payments are created or modified.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => void handleAction("reset")}
          disabled={isMutating}
          className="btn-secondary px-3.5 py-2 text-xs shrink-0 self-start sm:self-auto"
        >
          <RotateCcw className="h-3.5 w-3.5" />
          Reset Demo
        </button>
      </section>

      {/* 9-Stage Progress Strip */}
      <nav
        aria-label="Demo ride lifecycle stages"
        className="surface-card p-3.5 sm:p-4 space-y-3"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-semibold text-[#111312]">
            Stage {state.stage_index} of {state.total_stages}:{" "}
            <span className="text-[#14533C]">{current_stage.title}</span>
          </span>
          <span className="text-[#6E7571]">
            {Math.round((state.stage_index / state.total_stages) * 100)}% of walkthrough
          </span>
        </div>

        <div className="grid grid-cols-3 sm:grid-cols-5 lg:grid-cols-9 gap-1.5">
          {state.stages.map((st) => {
            const isDone = st.index < state.stage_index;
            const isCurrent = st.index === state.stage_index;
            return (
              <div
                key={st.key}
                className={`rounded-lg px-2 py-1.5 border text-[11px] flex items-center gap-1.5 transition-colors ${
                  isCurrent
                    ? "bg-[#14533C] text-white border-[#14533C] font-semibold"
                    : isDone
                    ? "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6] font-medium"
                    : "bg-[#F7F7F5] text-[#6E7571] border-[#E2E4E0]"
                }`}
              >
                <span className="shrink-0 font-bold">
                  {isDone ? "✓" : `${st.index}.`}
                </span>
                <span className="truncate">{st.short_label}</span>
              </div>
            );
          })}
        </div>
      </nav>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] px-4 py-3 text-xs text-[#B42318] flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* Main Split Presentation Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left / Primary Stage Workspace */}
        <div className="lg:col-span-7 space-y-5">
          {/* Active Stage Control Banner */}
          <section className="surface-card p-5 sm:p-6 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-[#E2E4E0] pb-4">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#ECF3F0] text-[#14533C] border border-[#B7D2C6]">
                    Stage {state.stage_index} of {state.total_stages}
                  </span>
                  {state.booking_status !== "not_booked" && (
                    <StatusPill status={state.booking_status} prefix="Booking" />
                  )}
                  {state.trip_status !== "not_started" && (
                    <StatusPill status={state.trip_status} prefix="Trip" />
                  )}
                </div>
                <h1 className="text-xl sm:text-2xl font-bold text-[#111312]">
                  {current_stage.title}
                </h1>
                <p className="text-xs sm:text-sm text-[#4B524E] leading-relaxed">
                  {current_stage.summary}
                </p>
              </div>
            </div>

            {/* Sequential Presentation Controls */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  type="button"
                  onClick={() =>
                    void handleAction(state.next_recommended_action.action)
                  }
                  disabled={isMutating}
                  className="btn-primary px-5 py-2.5 text-xs sm:text-sm"
                >
                  {isMutating ? (
                    <>
                      <RefreshCw className="h-4 w-4 animate-spin" />
                      Updating demo...
                    </>
                  ) : (
                    <>
                      <Play className="h-3.5 w-3.5" />
                      {state.next_recommended_action.label}
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>

                {state.stage_index === 8 && state.in_trip_step < 3 && (
                  <button
                    type="button"
                    onClick={() => void handleAction("complete_ride")}
                    disabled={isMutating}
                    className="btn-secondary px-4 py-2.5 text-xs"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#14533C]" />
                    Complete Ride Now
                  </button>
                )}
              </div>

              {state.stage_index > 1 && state.stage_index < 9 && (
                <button
                  type="button"
                  onClick={() => void handleAction("reset")}
                  disabled={isMutating}
                  className="text-xs font-semibold text-[#6E7571] hover:text-[#111312] inline-flex items-center gap-1 cursor-pointer"
                >
                  <RotateCcw className="h-3 w-3" />
                  Restart from Stage 1
                </button>
              )}
            </div>
          </section>

          {/* ================= STAGE 1: SEARCH FOR A RIDE ================= */}
          {state.stage_index === 1 && (
            <section className="surface-card p-5 sm:p-6 space-y-5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-bold text-[#111312]">
                  Passenger Route Search Input
                </h2>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#F7F7F5] border border-[#E2E4E0] text-[#4B524E]">
                  Passenger A (You)
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                <div className="surface-subtle p-3.5 space-y-1">
                  <span className="text-[11px] font-semibold text-[#6E7571] flex items-center gap-1">
                    <MapPin className="h-3 w-3 text-[#14533C]" />
                    Pickup Location
                  </span>
                  <p className="text-sm font-bold text-[#111312]">
                    {paxA.pickup}
                  </p>
                  <p className="text-[11px] text-[#4B524E]">
                    Arrivals Pillar 4 Shared Cab Bay
                  </p>
                </div>

                <div className="surface-subtle p-3.5 space-y-1">
                  <span className="text-[11px] font-semibold text-[#6E7571] flex items-center gap-1">
                    <NavIcon className="h-3 w-3 text-[#14533C]" />
                    Destination
                  </span>
                  <p className="text-sm font-bold text-[#111312]">
                    {paxA.destination}
                  </p>
                  <p className="text-[11px] text-[#4B524E]">
                    Est. Solo Distance: {paxA.solo_distance_km} km ({paxA.solo_duration_min} min)
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2.5 text-center text-xs">
                <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5">
                  <span className="text-[11px] text-[#6E7571] block">Seats</span>
                  <span className="font-bold text-[#111312]">{paxA.seats} Seat</span>
                </div>
                <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5">
                  <span className="text-[11px] text-[#6E7571] block">Luggage</span>
                  <span className="font-bold text-[#111312]">{paxA.luggage}</span>
                </div>
                <div className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] p-2.5">
                  <span className="text-[11px] text-[#6E7571] block">Est. Solo Cab</span>
                  <span className="font-bold text-[#111312]">₹{paxA.solo_fare_inr}</span>
                </div>
              </div>

              <div className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-3.5 text-xs text-[#111312] flex items-start gap-2.5">
                <Compass className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
                <span>
                  Click <strong>Find Shared Ride</strong> above to run Rovana&apos;s directional corridor &amp; fare engine and discover compatible co-passengers leaving Mumbai Airport.
                </span>
              </div>
            </section>
          )}

          {/* ================= STAGE 2: DISCOVER SHARED RIDE ================= */}
          {state.stage_index === 2 && state.match_offer && (
            <section className="space-y-4">
              <div className="surface-card p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-bold text-[#111312]">
                    Compatible Shared Ride Found
                  </h2>
                  <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded bg-[#ECF3F0] text-[#14533C] border border-[#B7D2C6]">
                    {scenario.corridor.overlap_pct.toFixed(0)}% Route Overlap · +{scenario.corridor.detour_km.toFixed(1)} km Detour
                  </span>
                </div>

                <p className="text-xs sm:text-sm text-[#4B524E] leading-relaxed">
                  <strong>{paxB.name}</strong> is departing from the same{" "}
                  <strong>{paxB.pickup}</strong> terminal toward{" "}
                  <strong>{paxB.destination}</strong> — directly along the Sahar / Andheri–Kurla / JVLR corridor toward Powai (
                  {scenario.corridor.bearing_alignment_deg.toFixed(0)}° directional alignment).
                </p>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs pt-1">
                  <div className="surface-subtle p-3 space-y-1">
                    <span className="text-[11px] font-semibold text-[#14533C] block">
                      Passenger A (You)
                    </span>
                    <p className="font-bold text-[#111312]">
                      Mumbai Airport (T2) → Powai
                    </p>
                    <p className="text-[#4B524E]">
                      Solo ₹{paxA.solo_fare_inr} → Pooled <strong>₹{paxA.pooled_fare_inr}</strong>{" "}
                      <span className="text-[#14533C] font-semibold">
                        (Save ₹{paxA.savings_inr} / {paxA.savings_pct}%)
                      </span>
                    </p>
                  </div>
                  <div className="surface-subtle p-3 space-y-1">
                    <span className="text-[11px] font-semibold text-[#14533C] block">
                      Passenger B ({paxB.name} [DEMO])
                    </span>
                    <p className="font-bold text-[#111312]">
                      Mumbai Airport (T2) → Andheri East
                    </p>
                    <p className="text-[#4B524E]">
                      Solo ₹{paxB.solo_fare_inr} → Pooled <strong>₹{paxB.pooled_fare_inr}</strong>{" "}
                      <span className="text-[#14533C] font-semibold">
                        (Save ₹{paxB.savings_inr} / {paxB.savings_pct}%)
                      </span>
                    </p>
                  </div>
                </div>
              </div>

              <OfferCard
                offer={state.match_offer as NormalizedMatchOffer}
                onInspect={() => void handleAction("accept_match")}
                onInvalidate={() => void handleAction("reset")}
                onAcceptRequest={() => void handleAction("accept_match")}
                isAccepting={isMutating}
              />
            </section>
          )}

          {/* ================= STAGE 3: MATCH AND ACCEPT ================= */}
          {state.stage_index === 3 && state.match_offer && (
            <section className="surface-card p-5 sm:p-6 space-y-4">
              <div className="flex items-start justify-between gap-2 border-b border-[#E2E4E0] pb-3.5">
                <div>
                  <span className="text-xs font-semibold text-[#14533C] block">
                    Pre-Booking Confirmation Review
                  </span>
                  <h2 className="text-base sm:text-lg font-bold text-[#111312] mt-0.5">
                    {state.match_offer.corridor_summary}
                  </h2>
                </div>
                <span className="text-xs font-semibold px-2.5 py-0.5 rounded-md bg-[#14533C] text-white shrink-0">
                  {state.match_offer.match_score}% Match
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2.5 text-center text-xs">
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Your Pooled Fare</span>
                  <span className="text-base font-bold text-[#111312]">
                    ₹{state.match_offer.estimated_pooled_fare_inr}
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Your Savings</span>
                  <span className="text-base font-bold text-[#14533C]">
                    ₹{state.match_offer.estimated_savings_inr}
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Shared Distance</span>
                  <span className="text-sm font-bold text-[#111312]">
                    {state.match_offer.estimated_pooled_distance_km} km · {state.match_offer.estimated_pooled_duration_min}m
                  </span>
                </div>
              </div>

              <div className="space-y-2 text-xs">
                <p className="font-semibold text-[#111312]">
                  Ordered Shared Corridor Stops
                </p>
                <div className="space-y-1.5">
                  {state.stops.map((s) => (
                    <div
                      key={`${s.sequence_order}-${s.location_id}`}
                      className="flex items-center justify-between gap-2 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] px-3 py-2"
                    >
                      <span className="font-medium text-[#111312]">
                        {s.sequence_order}. {s.location_name}
                      </span>
                      <span className="text-[11px] text-[#4B524E]">
                        {s.passenger_name} · Est. {s.estimated_time}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-3 text-xs text-[#111312] flex items-start gap-2">
                <ShieldCheck className="h-4 w-4 text-[#14533C] shrink-0 mt-0.5" />
                <span>
                  Review complete: Click <strong>Confirm Booking</strong> to lock seat 1 of 4 in demo mode (no payment collected).
                </span>
              </div>
            </section>
          )}

          {/* ================= STAGE 4: BOOKING CONFIRMATION ================= */}
          {state.stage_index === 4 && state.booking && (
            <section className="surface-card p-5 sm:p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3.5">
                <div>
                  <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-[#F7F7F5] border border-[#E2E4E0]">
                    {state.booking.id} [DEMO]
                  </span>
                  <h2 className="text-lg font-bold text-[#111312] mt-1.5">
                    Booking Confirmed — Awaiting Driver Acceptance
                  </h2>
                </div>
                <StatusPill status={state.booking.status} prefix="Booking" />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="surface-subtle p-3.5 space-y-1.5">
                  <span className="font-semibold text-[#14533C] flex items-center gap-1.5">
                    <Users className="h-3.5 w-3.5" />
                    Co-Passengers Locked
                  </span>
                  <p className="font-medium text-[#111312]">
                    1. {paxA.name} → Powai (₹{paxA.pooled_fare_inr})
                  </p>
                  <p className="font-medium text-[#111312]">
                    2. {paxB.name} [DEMO] → Andheri East (₹{paxB.pooled_fare_inr})
                  </p>
                </div>

                <div className="surface-subtle p-3.5 space-y-1.5">
                  <span className="font-semibold text-[#14533C] flex items-center gap-1.5">
                    <MapPin className="h-3.5 w-3.5" />
                    Pickup Bay &amp; Schedule
                  </span>
                  <p className="font-medium text-[#111312]">
                    {driver.pickup_bay}
                  </p>
                  <p className="text-[#4B524E]">
                    Departure: {formatLocalDateTime(state.booking.scheduled_departure_at)}
                  </p>
                </div>
              </div>

              <div className="rounded-lg border border-[#E2E4E0] p-3.5 space-y-2 text-xs">
                <p className="font-semibold text-[#111312]">
                  Assigned Demo Fleet Vehicle (Pending Driver Acceptance)
                </p>
                <p className="text-[#4B524E]">
                  {driver.display_name} · {vehicle.make_model} ({vehicle.registration_number}) ·{" "}
                  {vehicle.passenger_seat_capacity} Seats
                </p>
              </div>
            </section>
          )}

          {/* ================= STAGE 5: DRIVER ACCEPTS THE RIDE ================= */}
          {state.stage_index === 5 && (
            <section className="space-y-4">
              <div className="surface-card p-5 sm:p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3.5">
                  <div className="flex items-center gap-2">
                    <UserCheck className="h-5 w-5 text-[#14533C]" />
                    <h2 className="text-lg font-bold text-[#111312]">
                      Driver Accepted Shared Dispatch
                    </h2>
                  </div>
                  <StatusPill status="approved" prefix="Driver" />
                </div>

                <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4 surface-subtle p-4">
                  <VehiclePhoto
                    src={vehicle.car_image}
                    modelName={vehicle.make_model}
                    category={vehicle.category}
                    size="md"
                  />
                  <div className="space-y-1 text-xs flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-bold text-[#111312]">
                        {driver.display_name}
                      </p>
                      <span className="px-2 py-0.5 rounded bg-[#ECF3F0] text-[#14533C] font-semibold text-[11px]">
                        {driver.rating_label}
                      </span>
                    </div>
                    <p className="text-[#4B524E]">{driver.profile_summary}</p>
                    <p className="font-semibold text-[#111312] pt-1">
                      {vehicle.make_model} · {vehicle.color} · {vehicle.fuel_type}
                    </p>
                    <p className="font-mono text-[11px] text-[#4B524E]">
                      Reg: {vehicle.registration_number} · Capacity: 2 of {vehicle.passenger_seat_capacity} seats reserved
                    </p>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="rounded-lg border border-[#E2E4E0] p-3 space-y-1">
                    <span className="font-semibold text-[#14533C] block">
                      Driver Hub Action Simulated
                    </span>
                    <p className="text-[#4B524E]">
                      Verified driver confirmed passenger manifest (Demo Passenger + Aarav Mehta) and is approaching Terminal 2.
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#E2E4E0] p-3 space-y-1">
                    <span className="font-semibold text-[#14533C] block">
                      What Passengers See
                    </span>
                    <p className="text-[#4B524E]">
                      Assigned vehicle details, Arrivals Pillar 4 pickup point, and live driver approach on the map.
                    </p>
                  </div>
                </div>
              </div>
            </section>
          )}

          {/* ================= STAGE 6: PICKUP & ARRIVAL ================= */}
          {state.stage_index === 6 && (
            <section className="surface-card p-5 sm:p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3.5">
                <h2 className="text-lg font-bold text-[#111312]">
                  Cab Arrived at Mumbai Airport (T2)
                </h2>
                <StatusPill status="arrived" prefix="Pickup" />
              </div>

              <div className="rounded-lg bg-[#ECF3F0] border border-[#B7D2C6] p-4 text-xs text-[#111312] space-y-1.5">
                <p className="font-bold flex items-center gap-1.5">
                  <CheckCircle2 className="h-4 w-4 text-[#14533C]" />
                  Both Co-Passengers Met at Arrivals Pillar 4
                </p>
                <p className="text-[#4B524E]">
                  {driver.display_name} ({vehicle.make_model}, {vehicle.registration_number}) is parked at{" "}
                  <strong>{driver.pickup_bay}</strong>. Both passengers have verified their shared trip and boarded.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                <div className="surface-subtle p-3.5 flex items-center justify-between">
                  <div>
                    <p className="font-bold text-[#111312]">{paxA.name}</p>
                    <p className="text-[#4B524E]">Dest: Powai, Mumbai</p>
                  </div>
                  <StatusPill status="boarded" />
                </div>
                <div className="surface-subtle p-3.5 flex items-center justify-between">
                  <div>
                    <p className="font-bold text-[#111312]">{paxB.name} [DEMO]</p>
                    <p className="text-[#4B524E]">Dest: Andheri East, Mumbai</p>
                  </div>
                  <StatusPill status="boarded" />
                </div>
              </div>
            </section>
          )}

          {/* ================= STAGE 7 & 8: START & IN-TRIP EXPERIENCE ================= */}
          {(state.stage_index === 7 || state.stage_index === 8) && (
            <section className="space-y-4">
              <div className="surface-card p-5 sm:p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3.5">
                  <div className="flex items-center gap-2">
                    <Radio className="h-4 w-4 text-[#14533C] animate-pulse" />
                    <h2 className="text-lg font-bold text-[#111312]">
                      {state.stage_index === 7
                        ? "Shared Trip Started — Leaving Mumbai Airport"
                        : `Live Shared Trip — Checkpoint ${state.in_trip_step} of 3`}
                    </h2>
                  </div>
                  <span className="text-[11px] font-semibold px-2.5 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C] border border-[#B7D2C6]">
                    Simulated GPS Telemetry
                  </span>
                </div>

                {state.route_progress && (
                  <div className="space-y-3">
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-center text-xs">
                      <div className="surface-subtle p-2.5">
                        <span className="text-[11px] text-[#6E7571] block">Progress</span>
                        <span className="text-sm font-bold text-[#14533C]">
                          {state.route_progress.completion_pct.toFixed(0)}%
                        </span>
                      </div>
                      <div className="surface-subtle p-2.5">
                        <span className="text-[11px] text-[#6E7571] block">Remaining</span>
                        <span className="text-sm font-bold text-[#111312]">
                          {state.route_progress.remaining_distance_km.toFixed(1)} km
                        </span>
                      </div>
                      <div className="surface-subtle p-2.5">
                        <span className="text-[11px] text-[#6E7571] block">Est. ETA</span>
                        <span className="text-sm font-bold text-[#111312]">
                          {state.route_progress.eta_minutes ?? "—"} min
                        </span>
                      </div>
                      <div className="surface-subtle p-2.5">
                        <span className="text-[11px] text-[#6E7571] block">Corridor Status</span>
                        <span className="text-sm font-bold text-[#14533C] capitalize">
                          {state.route_progress.deviation_status.replace(/_/g, " ")}
                        </span>
                      </div>
                    </div>

                    <div className="w-full h-2 rounded-full bg-[#EFEFED] overflow-hidden">
                      <div
                        className="h-full bg-[#14533C] transition-all duration-300"
                        style={{
                          width: `${Math.min(100, Math.max(4, state.route_progress.completion_pct))}%`,
                        }}
                      />
                    </div>
                  </div>
                )}

                {/* Ordered Stop Progress */}
                <div className="space-y-2 text-xs">
                  <p className="font-semibold text-[#111312]">
                    Corridor Stops &amp; Passenger Milestones
                  </p>
                  {state.stops.map((stop) => (
                    <div
                      key={`${stop.sequence_order}-${stop.location_id}`}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] px-3 py-2.5"
                    >
                      <div>
                        <p className="font-bold text-[#111312]">
                          {stop.sequence_order}. {stop.location_name}
                        </p>
                        <p className="text-[11px] text-[#4B524E]">
                          {stop.passenger_name} · Planned {stop.estimated_time}
                        </p>
                      </div>
                      <StatusPill status={stop.status || "pending"} />
                    </div>
                  ))}
                </div>

                {/* Isolated Demo Safety Reporting Tool */}
                <div className="pt-2 border-t border-[#E2E4E0] space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#111312] flex items-center gap-1.5">
                      <ShieldAlert className="h-3.5 w-3.5 text-[#9A5B13]" />
                      In-Trip Safety Feature (Demo Sandbox)
                    </span>
                    <button
                      type="button"
                      onClick={() => setShowSafetyBox((prev) => !prev)}
                      className="btn-secondary px-3 py-1.5 text-[11px]"
                    >
                      {showSafetyBox ? "Hide Safety Test" : "Test Demo Safety Alert"}
                    </button>
                  </div>

                  {showSafetyBox && (
                    <div className="surface-subtle p-3 space-y-2 text-xs">
                      <p className="text-[#4B524E]">
                        Demonstrates safety incident logging strictly inside isolated demo state (zero real admin alerts dispatched).
                      </p>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          value={safetyNote}
                          onChange={(e) => setSafetyNote(e.target.value)}
                          placeholder="Enter demo safety check note"
                          aria-label="Demo safety alert note"
                          className="input-editorial px-3 py-1.5 text-xs flex-1"
                        />
                        <button
                          type="button"
                          onClick={() =>
                            void handleAction("report_demo_safety", safetyNote)
                          }
                          disabled={isMutating}
                          className="btn-primary px-3.5 py-1.5 text-xs shrink-0"
                        >
                          Log Demo Incident
                        </button>
                      </div>
                    </div>
                  )}

                  {state.safety_reports.length > 0 && (
                    <div className="space-y-1.5">
                      {state.safety_reports.map((rep) => (
                        <div
                          key={rep.id}
                          className="rounded-lg bg-[#FDF6EC] border border-[#F0D6B3] px-3 py-2 text-[11px] text-[#111312] flex items-start gap-2"
                        >
                          <AlertTriangle className="h-3.5 w-3.5 text-[#9A5B13] shrink-0 mt-0.5" />
                          <div>
                            <p className="font-semibold">
                              {rep.id}: {rep.description}
                            </p>
                            <p className="text-[#4B524E]">{rep.notice}</p>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </section>
          )}

          {/* ================= STAGE 9: COMPLETED SUMMARY & FARE BREAKDOWN ================= */}
          {state.stage_index === 9 && (
            <section className="surface-card p-5 sm:p-6 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E4E0] pb-3.5">
                <div className="flex items-center gap-2">
                  <Award className="h-5 w-5 text-[#14533C]" />
                  <h2 className="text-lg font-bold text-[#111312]">
                    Shared Ride Completed — Final Summary
                  </h2>
                </div>
                <StatusPill status="completed" prefix="Trip" />
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-center text-xs">
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Pooled Distance</span>
                  <span className="text-sm font-bold text-[#111312]">
                    {fare_summary.total_pooled_distance_km} km
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Trip Duration</span>
                  <span className="text-sm font-bold text-[#111312]">
                    {fare_summary.total_pooled_duration_min} min
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Total Shared Meter</span>
                  <span className="text-sm font-bold text-[#111312]">
                    ₹{fare_summary.total_pooled_fare}
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-[11px] text-[#6E7571] block">Group Savings</span>
                  <span className="text-sm font-bold text-[#14533C]">
                    ₹{fare_summary.total_group_savings} ({fare_summary.average_savings_pct}%)
                  </span>
                </div>
              </div>

              {/* Reconciled Demo Fare Breakdown */}
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-bold text-[#111312]">
                    Reconciled Demo Fare Breakdown
                  </h3>
                  <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#ECF3F0] text-[#14533C] border border-[#B7D2C6]">
                    {fare_summary.allocation_reconciled
                      ? "Mathematically Reconciled"
                      : "Pending"}
                  </span>
                </div>

                <div className="overflow-x-auto rounded-lg border border-[#E2E4E0]">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#F7F7F5] text-[#4B524E] border-b border-[#E2E4E0]">
                      <tr>
                        <th className="py-2.5 px-3 font-semibold">Passenger</th>
                        <th className="py-2.5 px-3 font-semibold">Route</th>
                        <th className="py-2.5 px-3 font-semibold">Solo Fare</th>
                        <th className="py-2.5 px-3 font-semibold">Demo Pool</th>
                        <th className="py-2.5 px-3 font-semibold">Savings</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E4E0]">
                      {fare_summary.passenger_breakdowns.map((row, idx) => (
                        <tr key={row.passenger_id}>
                          <td className="py-2.5 px-3 font-semibold text-[#111312]">
                            {row.passenger_name}
                          </td>
                          <td className="py-2.5 px-3 text-[#4B524E]">
                            {idx === 0
                              ? "Airport T2 → Powai"
                              : "Airport T2 → Andheri East"}
                          </td>
                          <td className="py-2.5 px-3 text-[#6E7571] line-through">
                            ₹{row.solo_fare}
                          </td>
                          <td className="py-2.5 px-3 font-bold text-[#111312]">
                            ₹{row.pooled_fare}
                          </td>
                          <td className="py-2.5 px-3 font-semibold text-[#14533C]">
                            ₹{row.savings_amount} ({row.savings_percentage}%)
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="text-[11px] text-[#6E7571]">
                  {fare_summary.disclaimer} {fare_summary.fare_model_description}
                </p>
              </div>
            </section>
          )}
        </div>

        {/* Right Rail: Interactive Map + Scenario Roster + Demo State Log */}
        <div className="lg:col-span-5 space-y-5">
          {/* Interactive Corridor Map */}
          <section className="surface-card p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Route className="h-4 w-4 text-[#14533C]" />
                <h2 className="text-sm font-bold text-[#111312]">
                  Corridor Map (Mumbai Airport → Powai)
                </h2>
              </div>
              <span className="text-[11px] text-[#6E7571]">
                {state.live_location ? "Live GPS Marker Active" : "Corridor Preview"}
              </span>
            </div>

            <SchematicRouteMap
              stops={state.stops}
              distanceKm={routeDistance}
              durationMin={routeDuration}
              liveLocation={state.live_location}
              routeProgress={state.route_progress}
              compact
            />
          </section>

          {/* Demo Entities Reference Card */}
          <section className="surface-card p-4 space-y-3 text-xs">
            <h2 className="text-sm font-bold text-[#111312] flex items-center gap-1.5">
              <Car className="h-4 w-4 text-[#14533C]" />
              Demo Scenario &amp; Fleet Details
            </h2>

            <div className="space-y-2">
              <div className="surface-subtle p-2.5 flex items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-[#111312]">{paxA.name}</p>
                  <p className="text-[11px] text-[#4B524E]">
                    {paxA.pickup} → Powai, Mumbai
                  </p>
                </div>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-white border border-[#E2E4E0]">
                  DEMO A
                </span>
              </div>

              <div className="surface-subtle p-2.5 flex items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-[#111312]">{paxB.name}</p>
                  <p className="text-[11px] text-[#4B524E]">
                    {paxB.pickup} → Andheri East, Mumbai
                  </p>
                </div>
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-white border border-[#E2E4E0]">
                  DEMO B
                </span>
              </div>

              <div className="surface-subtle p-2.5 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <p className="font-semibold text-[#111312]">
                    {driver.display_name}
                  </p>
                  <span className="text-[11px] font-semibold text-[#14533C]">
                    {driver.rating_label}
                  </span>
                </div>
                <p className="text-[11px] text-[#4B524E]">
                  {vehicle.make_model} · {vehicle.registration_number} ·{" "}
                  {vehicle.passenger_seat_capacity} Seats
                </p>
              </div>
            </div>
          </section>

          {/* Transition Activity Log */}
          <section className="surface-card p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-[#111312] flex items-center gap-1.5">
                <Clock className="h-4 w-4 text-[#14533C]" />
                Demo State Transitions
              </h2>
              <span className="font-mono text-[10px] text-[#6E7571]">
                {state.session_id.slice(0, 14)}
              </span>
            </div>

            <ul className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
              {[...state.activity_log].reverse().map((item, index) => (
                <li
                  key={`${item.timestamp}-${index}`}
                  className="rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] px-2.5 py-2 text-[11px] text-[#4B524E]"
                >
                  <span className="font-semibold text-[#111312] uppercase mr-1.5">
                    [{item.stage.replace(/_/g, " ")}]
                  </span>
                  <span>{item.message}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
};
