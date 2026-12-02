"use client";

import React, { useState, useEffect, useCallback } from "react";
import {
  AdminBookingOversightItem,
  AdminMatchOfferOversightItem,
} from "@/types";
import { api, ApiError } from "@/services/api";
import {
  formatLocalDateTime,
  projectAdminBookingForSafeDisplay,
  validateAdminSearchInput,
} from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import { Search, RefreshCw, AlertCircle, Ticket, Sparkles } from "lucide-react";

const PAGE_SIZE = 10;

export const AdminOversightPanel: React.FC = () => {
  const [subView, setSubView] = useState<"bookings" | "offers">("bookings");

  // Bookings state
  const [bookings, setBookings] = useState<AdminBookingOversightItem[]>([]);
  const [bkTotal, setBkTotal] = useState(0);
  const [bkOffset, setBkOffset] = useState(0);
  const [bkStatus, setBkStatus] = useState("");
  const [bkSearchInput, setBkSearchInput] = useState("");
  const [bkQuery, setBkQuery] = useState("");

  // Offers state
  const [offers, setOffers] = useState<AdminMatchOfferOversightItem[]>([]);
  const [offTotal, setOffTotal] = useState(0);
  const [offOffset, setOffOffset] = useState(0);
  const [offStatus, setOffStatus] = useState("");
  const [includeExpired, setIncludeExpired] = useState(true);
  const [offSearchInput, setOffSearchInput] = useState("");
  const [offQuery, setOffQuery] = useState("");

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const reloadCurrent = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      if (subView === "bookings") {
        const res = await api.adminListBookings({
          status: bkStatus || undefined,
          q: bkQuery || undefined,
          limit: PAGE_SIZE,
          offset: bkOffset,
        });
        setBookings(res.items);
        setBkTotal(res.total);
      } else {
        const res = await api.adminListMatchOffers({
          status: offStatus || undefined,
          include_expired: includeExpired,
          q: offQuery || undefined,
          limit: PAGE_SIZE,
          offset: offOffset,
        });
        setOffers(res.items);
        setOffTotal(res.total);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load operational oversight records."
      );
    } finally {
      setLoading(false);
    }
  }, [
    subView,
    bkStatus,
    bkQuery,
    bkOffset,
    offStatus,
    includeExpired,
    offQuery,
    offOffset,
  ]);

  useEffect(() => {
    let active = true;
    const req =
      subView === "bookings"
        ? api.adminListBookings({
            status: bkStatus || undefined,
            q: bkQuery || undefined,
            limit: PAGE_SIZE,
            offset: bkOffset,
          })
        : api.adminListMatchOffers({
            status: offStatus || undefined,
            include_expired: includeExpired,
            q: offQuery || undefined,
            limit: PAGE_SIZE,
            offset: offOffset,
          });

    req
      .then((res) => {
        if (!active) return;
        if (subView === "bookings") {
          const bkRes = res as { items: AdminBookingOversightItem[]; total: number };
          setBookings(bkRes.items);
          setBkTotal(bkRes.total);
        } else {
          const offRes = res as {
            items: AdminMatchOfferOversightItem[];
            total: number;
          };
          setOffers(offRes.items);
          setOffTotal(offRes.total);
        }
        setErrorMsg(null);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof ApiError
            ? err.message
            : "Unable to load operational oversight records."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    subView,
    bkStatus,
    bkQuery,
    bkOffset,
    offStatus,
    includeExpired,
    offQuery,
    offOffset,
  ]);

  const currentTotal = subView === "bookings" ? bkTotal : offTotal;
  const currentOffset = subView === "bookings" ? bkOffset : offOffset;

  return (
    <section
      aria-labelledby="admin-oversight-heading"
      className="surface-card p-5 sm:p-7 space-y-5 text-[#111312]"
    >
      <div className="flex flex-col gap-4 border-b border-[#E2E4E0] pb-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2
              id="admin-oversight-heading"
              className="text-lg font-semibold text-[#111312] flex items-center gap-2"
            >
              <Ticket className="h-5 w-5 text-[#14533C]" />
              Read-Only Booking &amp; Match Offer Oversight
            </h2>
            <p className="text-xs text-[#6E7571] mt-0.5">
              Audit live passenger seat allocations, cancellations, fare savings,
              and expiring match offers without exposing private PII.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                setSubView("bookings");
              }}
              aria-pressed={subView === "bookings"}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                subView === "bookings"
                  ? "bg-[#14533C] text-white border-[#14533C]"
                  : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
              }`}
            >
              Bookings ({bkTotal})
            </button>
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                setSubView("offers");
              }}
              aria-pressed={subView === "offers"}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                subView === "offers"
                  ? "bg-[#14533C] text-white border-[#14533C]"
                  : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
              }`}
            >
              Match Offers ({offTotal})
            </button>
            <button
              type="button"
              onClick={() => void reloadCurrent()}
              disabled={loading}
              className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
              />
              Refresh
            </button>
          </div>
        </div>

        {subView === "bookings" ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <select
              aria-label="Filter oversight bookings by status"
              value={bkStatus}
              onChange={(e) => {
                setBkOffset(0);
                setLoading(true);
                setBkStatus(e.target.value);
              }}
              className="input-editorial px-3 py-2 font-medium"
            >
              <option value="">All Booking Statuses</option>
              <option value="confirmed">Confirmed</option>
              <option value="boarded">Boarded</option>
              <option value="completed">Completed</option>
              <option value="cancelled">Cancelled</option>
            </select>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const check = validateAdminSearchInput(bkSearchInput);
                if (!check.valid) {
                  setErrorMsg(check.error);
                  return;
                }
                setBkOffset(0);
                setLoading(true);
                setBkQuery(check.cleaned);
              }}
              className="md:col-span-2 flex items-center gap-2"
            >
              <div className="relative flex-1">
                <Search className="h-3.5 w-3.5 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={bkSearchInput}
                  onChange={(e) => setBkSearchInput(e.target.value)}
                  maxLength={80}
                  placeholder="Search booking ID, trip ID or corridor..."
                  aria-label="Search oversight bookings"
                  className="input-editorial pl-8 pr-3 py-2"
                />
              </div>
              <button
                type="submit"
                className="btn-primary px-3 py-2 text-xs"
              >
                Search
              </button>
            </form>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs items-center">
            <select
              aria-label="Filter match offers by status"
              value={offStatus}
              onChange={(e) => {
                setOffOffset(0);
                setLoading(true);
                setOffStatus(e.target.value);
              }}
              className="input-editorial px-3 py-2 font-medium"
            >
              <option value="">All Offer Statuses</option>
              <option value="pending">Pending</option>
              <option value="accepted">Accepted</option>
              <option value="expired">Expired</option>
              <option value="cancelled">Cancelled</option>
              <option value="rejected">Rejected</option>
            </select>

            <label className="inline-flex items-center gap-2 font-medium text-[#111312]">
              <input
                type="checkbox"
                checked={includeExpired}
                onChange={(e) => {
                  setOffOffset(0);
                  setLoading(true);
                  setIncludeExpired(e.target.checked);
                }}
                className="rounded accent-[#14533C]"
              />
              Include expired offers
            </label>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                const check = validateAdminSearchInput(offSearchInput);
                if (!check.valid) {
                  setErrorMsg(check.error);
                  return;
                }
                setOffOffset(0);
                setLoading(true);
                setOffQuery(check.cleaned);
              }}
              className="md:col-span-2 flex items-center gap-2"
            >
              <div className="relative flex-1">
                <Search className="h-3.5 w-3.5 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={offSearchInput}
                  onChange={(e) => setOffSearchInput(e.target.value)}
                  maxLength={80}
                  placeholder="Search offer, request, trip ID or hub..."
                  aria-label="Search oversight match offers"
                  className="input-editorial pl-8 pr-3 py-2"
                />
              </div>
              <button
                type="submit"
                className="btn-primary px-3 py-2 text-xs"
              >
                Search
              </button>
            </form>
          </div>
        )}
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-3 text-xs font-medium text-[#B42318] flex items-center gap-2"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {loading ? (
        <div className="p-6 text-center text-xs text-[#6E7571] animate-pulse">
          Loading normalized operational records...
        </div>
      ) : subView === "bookings" ? (
        bookings.length === 0 ? (
          <div className="surface-subtle p-6 text-center text-xs text-[#6E7571]">
            No bookings matched your filters.
          </div>
        ) : (
          <div className="space-y-3">
            {bookings.map((raw) => {
              const b = projectAdminBookingForSafeDisplay(raw);
              return (
                <article
                  key={b.id}
                  className="surface-subtle p-4 text-xs space-y-1.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-[#111312]">
                        {b.id}
                      </span>
                      <StatusPill status={b.status} />
                      <StatusPill status={b.tripStatus} prefix="Trip" />
                    </div>
                    <span className="font-semibold text-[#14533C]">
                      Pooled ₹{b.pooledFareInr} &middot; Solo ₹{b.soloFareInr} (Saved ₹
                      {b.savingsAmountInr})
                    </span>
                  </div>
                  <p className="font-semibold text-[#111312]">
                    {b.originName} &rarr; {b.destinationName}
                  </p>
                  <p className="text-xs text-[#4B524E]">
                    {b.passengerLabel} &middot; {b.seatsAllocated} seat(s) booked &middot; Trip Occupancy:{" "}
                    {b.tripSeatsBooked}/{b.tripSeatCapacity} &middot; Trip ID:{" "}
                    <span className="font-mono">{b.tripId}</span> &middot; Departure:{" "}
                    {formatLocalDateTime(b.tripDepartureAt)}
                  </p>
                  {b.cancellationReason && (
                    <p className="text-xs text-[#B42318] font-medium">
                      Cancellation Note: {b.cancellationReason}
                    </p>
                  )}
                </article>
              );
            })}
          </div>
        )
      ) : offers.length === 0 ? (
        <div className="surface-subtle p-6 text-center text-xs text-[#6E7571]">
          No match offers matched your filters.
        </div>
      ) : (
        <div className="space-y-3">
          {offers.map((off) => (
            <article
              key={off.id}
              className="surface-subtle p-4 text-xs space-y-1.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Sparkles className="h-3.5 w-3.5 text-[#14533C]" />
                  <span className="font-mono font-semibold text-[#111312]">
                    {off.id}
                  </span>
                  <StatusPill status={off.effective_status} />
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-white border border-[#E2E4E0] text-[#4B524E]">
                    {off.offer_type === "shared_trip"
                      ? "Shared Trip"
                      : "Peer Match"}
                  </span>
                </div>
                <span className="font-semibold text-[#111312]">
                  Score {off.match_score}% &middot; Overlap {off.overlap_pct}%
                </span>
              </div>
              <p className="font-semibold text-[#111312]">
                {off.corridor_summary || "Mumbai Corridor"}
              </p>
              <p className="text-xs text-[#4B524E]">
                {off.requester_label} &middot; Detour +{off.detour_km} km &middot; Pooled Est. ₹
                {off.estimated_pooled_fare_inr} (vs ₹{off.estimated_solo_fare_inr}) &middot; Expires:{" "}
                {formatLocalDateTime(off.expires_at)}
              </p>
            </article>
          ))}
        </div>
      )}

      {currentTotal > 0 && (
        <div className="flex items-center justify-between gap-3 pt-2 border-t border-[#E2E4E0] text-xs text-[#4B524E]">
          <span>
            Showing {currentOffset + 1}&ndash;
            {Math.min(currentOffset + PAGE_SIZE, currentTotal)} of{" "}
            {currentTotal} records
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={currentOffset === 0 || loading}
              onClick={() => {
                setLoading(true);
                if (subView === "bookings") {
                  setBkOffset((o) => Math.max(0, o - PAGE_SIZE));
                } else {
                  setOffOffset((o) => Math.max(0, o - PAGE_SIZE));
                }
              }}
              className="btn-secondary px-3 py-1 text-xs disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={currentOffset + PAGE_SIZE >= currentTotal || loading}
              onClick={() => {
                setLoading(true);
                if (subView === "bookings") {
                  setBkOffset((o) => o + PAGE_SIZE);
                } else {
                  setOffOffset((o) => o + PAGE_SIZE);
                }
              }}
              className="btn-secondary px-3 py-1 text-xs disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </section>
  );
};
