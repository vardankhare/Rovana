"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import { AdminTripDetail, AdminTripSummary } from "@/types";
import { api, ApiError } from "@/services/api";
import {
  canAdminCancelTrip,
  formatLocalDateTime,
  validateAdminReason,
  validateAdminSearchInput,
} from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import {
  Compass,
  Search,
  RefreshCw,
  Eye,
  XCircle,
  AlertCircle,
  CheckCircle2,
  X,
} from "lucide-react";

interface AdminTripManagementPanelProps {
  onMutated?: () => void;
}

const PAGE_SIZE = 10;

export const AdminTripManagementPanel: React.FC<
  AdminTripManagementPanelProps
> = ({ onMutated }) => {
  const [items, setItems] = useState<AdminTripSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [dateFilter, setDateFilter] = useState<string>("");
  const [searchInput, setSearchInput] = useState<string>("");
  const [appliedSearch, setAppliedSearch] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [detailTrip, setDetailTrip] = useState<AdminTripDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const [cancelTarget, setCancelTarget] = useState<AdminTripSummary | null>(
    null
  );
  const [cancelReason, setCancelReason] = useState("");
  const [submittingCancel, setSubmittingCancel] = useState(false);
  const actionLockRef = useRef(false);

  const fetchTrips = useCallback(
    async (
      nextOffset: number,
      nextStatus: string,
      nextDate: string,
      nextQ: string
    ) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await api.adminListTrips({
          status: nextStatus || undefined,
          departure_date: nextDate || undefined,
          q: nextQ || undefined,
          limit: PAGE_SIZE,
          offset: nextOffset,
        });
        setItems(res.items);
        setTotal(res.total);
      } catch (err) {
        setErrorMsg(
          err instanceof ApiError
            ? err.message
            : "Unable to load published trips."
        );
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    let active = true;
    api
      .adminListTrips({
        status: statusFilter || undefined,
        departure_date: dateFilter || undefined,
        q: appliedSearch || undefined,
        limit: PAGE_SIZE,
        offset,
      })
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setTotal(res.total);
        setErrorMsg(null);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof ApiError
            ? err.message
            : "Unable to load published trips."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [statusFilter, dateFilter, appliedSearch, offset]);

  useEffect(() => {
    const onKeyDown = (evt: KeyboardEvent) => {
      if (evt.key === "Escape") {
        setDetailTrip(null);
        setCancelTarget(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleOpenDetail = async (tripId: string) => {
    setDetailLoading(true);
    setErrorMsg(null);
    try {
      const detail = await api.adminGetTripDetail(tripId);
      setDetailTrip(detail);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Failed to load trip details."
      );
    } finally {
      setDetailLoading(false);
    }
  };

  const handleConfirmCancel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cancelTarget || actionLockRef.current) return;
    const reasonCheck = validateAdminReason(cancelReason);
    if (!reasonCheck.valid) {
      setErrorMsg(reasonCheck.error);
      return;
    }

    actionLockRef.current = true;
    setSubmittingCancel(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      const updated = await api.adminCancelTrip(cancelTarget.id, {
        reason: reasonCheck.cleaned,
      });
      setCancelTarget(null);
      setCancelReason("");
      if (detailTrip?.id === updated.id) {
        setDetailTrip(updated);
      }
      setSuccessMsg(
        `Trip ${updated.id.slice(0, 8)} cancelled cleanly and booking seats released.`
      );
      await fetchTrips(offset, statusFilter, dateFilter, appliedSearch);
      onMutated?.();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Trip cancellation failed."
      );
    } finally {
      actionLockRef.current = false;
      setSubmittingCancel(false);
    }
  };

  return (
    <section
      aria-labelledby="admin-trips-heading"
      className="surface-card p-5 sm:p-7 space-y-5 text-[#111312]"
    >
      <div className="flex flex-col gap-4 border-b border-[#E2E4E0] pb-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2
              id="admin-trips-heading"
              className="text-lg font-semibold text-[#111312] flex items-center gap-2"
            >
              <Compass className="h-5 w-5 text-[#14533C]" />
              Trip Supervision &amp; Cancellation Management
            </h2>
            <p className="text-xs text-[#6E7571] mt-0.5">
              Inspect route occupancy, driver/vehicle verification state, booking
              summaries, and safely cancel upcoming trips with full booking
              propagation.
            </p>
          </div>
          <button
            type="button"
            onClick={() =>
              void fetchTrips(offset, statusFilter, dateFilter, appliedSearch)
            }
            disabled={loading}
            className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
            Refresh Trips
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <select
            aria-label="Filter trips by status"
            value={statusFilter}
            onChange={(e) => {
              setOffset(0);
              setLoading(true);
              setStatusFilter(e.target.value);
            }}
            className="input-editorial px-3 py-2 font-medium"
          >
            <option value="">All Trip Statuses</option>
            <option value="upcoming">Upcoming</option>
            <option value="scheduled">Scheduled</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </select>

          <input
            type="date"
            aria-label="Filter trips by departure date"
            value={dateFilter}
            onChange={(e) => {
              setOffset(0);
              setLoading(true);
              setDateFilter(e.target.value);
            }}
            className="input-editorial px-3 py-2"
          />

          <form
            onSubmit={(e) => {
              e.preventDefault();
              const check = validateAdminSearchInput(searchInput);
              if (!check.valid) {
                setErrorMsg(check.error);
                return;
              }
              setOffset(0);
              setLoading(true);
              setAppliedSearch(check.cleaned);
            }}
            className="md:col-span-2 flex items-center gap-2"
          >
            <div className="relative flex-1">
              <Search className="h-3.5 w-3.5 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                maxLength={80}
                placeholder="Search trip ID, route hub, driver or vehicle..."
                aria-label="Search trips"
                className="input-editorial pl-8 pr-3 py-2"
              />
            </div>
            <button
              type="submit"
              className="btn-primary px-3 py-2 text-xs"
            >
              Search
            </button>
            {(statusFilter || dateFilter || appliedSearch) && (
              <button
                type="button"
                onClick={() => {
                  setStatusFilter("");
                  setDateFilter("");
                  setSearchInput("");
                  setAppliedSearch("");
                  setOffset(0);
                  setLoading(true);
                }}
                className="btn-secondary px-3 py-2 text-xs"
              >
                Reset
              </button>
            )}
          </form>
        </div>
      </div>

      {successMsg && (
        <div
          role="status"
          className="rounded-lg bg-[#ECF3F0] border border-[#14533C]/25 p-3 text-xs font-medium text-[#14533C] flex items-center gap-2"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{successMsg}</span>
        </div>
      )}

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
          Loading normalized shared trips...
        </div>
      ) : items.length === 0 ? (
        <div className="surface-subtle p-6 text-center text-xs text-[#6E7571]">
          No shared trips matched your filters.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((tr) => (
            <article
              key={tr.id}
              className="surface-subtle p-4 text-xs flex flex-col lg:flex-row lg:items-center justify-between gap-4"
            >
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono font-semibold text-[#111312]">
                    {tr.id}
                  </span>
                  <StatusPill status={tr.status} />
                  {tr.is_driver_published && (
                    <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-[#ECF3F0] text-[#14533C] border border-[#14533C]/20">
                      Driver Scheduled
                    </span>
                  )}
                </div>

                <p className="font-semibold text-sm text-[#111312]">
                  {tr.origin_name || "Origin Hub"} &rarr;{" "}
                  {tr.destination_name || "Destination Hub"}
                </p>

                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#4B524E]">
                  <span>
                    Departure:{" "}
                    <strong>
                      {formatLocalDateTime(tr.scheduled_departure_at)}
                    </strong>
                  </span>
                  <span>
                    Occupancy:{" "}
                    <strong>
                      {tr.seats_booked}/{tr.seat_capacity} seats ({tr.occupancy_pct}%)
                    </strong>
                  </span>
                  <span>
                    Bookings: {tr.bookings_summary.active_count} active /{" "}
                    {tr.bookings_summary.cancelled_count} cancelled /{" "}
                    {tr.bookings_summary.total_count} total
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs text-[#4B524E]">
                  <span>
                    Driver: <strong>{tr.driver_summary.display_name}</strong>
                  </span>
                  <StatusPill
                    status={tr.driver_summary.approval_state}
                    prefix="Driver"
                  />
                  <span>
                    Vehicle:{" "}
                    <strong>
                      {tr.vehicle_summary.make_model} ({tr.vehicle_summary.category})
                    </strong>
                  </span>
                  <StatusPill
                    status={tr.vehicle_summary.verification_status}
                    prefix="Veh"
                  />
                </div>

                {tr.cancellation_reason && (
                  <p className="text-xs text-[#B42318] font-medium">
                    Cancellation Note: {tr.cancellation_reason}
                  </p>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <button
                  type="button"
                  disabled={detailLoading}
                  onClick={() => void handleOpenDetail(tr.id)}
                  className="btn-secondary px-3 py-1.5 text-xs inline-flex items-center gap-1"
                >
                  <Eye className="h-3.5 w-3.5" />
                  Inspect
                </button>
                {canAdminCancelTrip(tr) && (
                  <button
                    type="button"
                    onClick={() => {
                      setCancelTarget(tr);
                      setCancelReason("");
                      setErrorMsg(null);
                    }}
                    className="px-3 py-1.5 rounded-lg font-semibold text-xs text-[#B42318] bg-[#FEF3F2] border border-[#B42318]/25 hover:bg-[#FEE4E2] inline-flex items-center gap-1 transition-colors"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Cancel Trip
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      {/* Pagination Footer */}
      {total > 0 && (
        <div className="flex items-center justify-between gap-3 pt-2 border-t border-[#E2E4E0] text-xs text-[#4B524E]">
          <span>
            Showing {offset + 1}&ndash;{Math.min(offset + PAGE_SIZE, total)} of{" "}
            {total} trips
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={offset === 0 || loading}
              onClick={() => {
                setLoading(true);
                setOffset((o) => Math.max(0, o - PAGE_SIZE));
              }}
              className="btn-secondary px-3 py-1 text-xs disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={offset + PAGE_SIZE >= total || loading}
              onClick={() => {
                setLoading(true);
                setOffset((o) => o + PAGE_SIZE);
              }}
              className="btn-secondary px-3 py-1 text-xs disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}

      {/* Trip Detail Modal */}
      {detailTrip && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="admin-trip-detail-title"
          className="fixed inset-0 z-50 bg-[#111312]/45 flex items-center justify-center p-4"
        >
          <div className="max-w-2xl w-full rounded-xl bg-white p-6 border border-[#E2E4E0] shadow-md space-y-4 max-h-[85vh] overflow-y-auto text-xs">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="admin-trip-detail-title"
                  className="text-base font-semibold text-[#111312]"
                >
                  {detailTrip.origin_name || "Origin"} &rarr;{" "}
                  {detailTrip.destination_name || "Destination"}
                </h3>
                <p className="font-mono text-xs text-[#6E7571]">
                  Trip {detailTrip.id}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setDetailTrip(null)}
                className="p-1.5 rounded-lg text-[#4B524E] hover:bg-[#EFEFED]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusPill status={detailTrip.status} />
              <span>
                Seats: {detailTrip.seats_booked}/{detailTrip.seat_capacity}
              </span>
              <span>Distance: {detailTrip.total_distance_km} km</span>
              <span>Pooled Total: ₹{detailTrip.total_pooled_fare_inr}</span>
            </div>

            {detailTrip.driver_notes && (
              <p className="surface-subtle p-2.5 text-[#4B524E]">
                Driver Notes: {detailTrip.driver_notes}
              </p>
            )}

            <div className="space-y-1.5">
              <p className="font-semibold text-[#111312]">
                Corridor Stops ({detailTrip.stops.length})
              </p>
              {detailTrip.stops.map((st) => (
                <div
                  key={st.id}
                  className="surface-subtle px-3 py-2 flex items-center justify-between gap-2"
                >
                  <span>
                    #{st.sequence_order} &middot; {st.location_name} (
                    {st.stop_type})
                  </span>
                  <StatusPill status={st.status} />
                </div>
              ))}
            </div>

            <div className="space-y-1.5">
              <p className="font-semibold text-[#111312]">
                Anonymized Bookings ({detailTrip.bookings.length})
              </p>
              {detailTrip.bookings.length === 0 ? (
                <p className="text-[#6E7571]">No bookings recorded yet.</p>
              ) : (
                detailTrip.bookings.map((b) => (
                  <div
                    key={b.id}
                    className="surface-subtle p-2.5 flex flex-wrap items-center justify-between gap-2"
                  >
                    <div>
                      <p className="font-semibold text-[#111312]">
                        {b.passenger_label} &middot; {b.seats_allocated} seat(s)
                      </p>
                      <p className="text-xs text-[#4B524E]">
                        {b.pickup_name || "Pickup"} &rarr;{" "}
                        {b.drop_name || "Drop-off"} &middot; Pooled ₹
                        {b.pooled_fare_inr} (Saved ₹{b.savings_amount_inr})
                      </p>
                    </div>
                    <StatusPill status={b.status} />
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Cancel Trip Confirmation Modal */}
      {cancelTarget && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="admin-cancel-trip-title"
          className="fixed inset-0 z-50 bg-[#111312]/45 flex items-center justify-center p-4"
        >
          <form
            onSubmit={(e) => void handleConfirmCancel(e)}
            className="max-w-md w-full rounded-xl bg-white p-6 border border-[#B42318]/25 shadow-md space-y-4 text-xs"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="admin-cancel-trip-title"
                  className="text-base font-semibold text-[#B42318]"
                >
                  Confirm Administrative Trip Cancellation
                </h3>
                <p className="text-xs text-[#4B524E] mt-1">
                  Cancelling{" "}
                  <strong>
                    {cancelTarget.origin_name} &rarr;{" "}
                    {cancelTarget.destination_name}
                  </strong>{" "}
                  will release {cancelTarget.seats_booked} booked seat(s) and
                  notify/cancel {cancelTarget.bookings_summary.active_count}{" "}
                  active booking(s). Historical records remain preserved.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setCancelTarget(null)}
                className="p-1.5 rounded-lg text-[#4B524E] hover:bg-[#FEF3F2]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="admin-trip-cancel-reason"
                className="font-semibold text-[#111312] block"
              >
                Administrative Reason (required)
              </label>
              <textarea
                id="admin-trip-cancel-reason"
                required
                minLength={3}
                maxLength={255}
                rows={3}
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
                placeholder="e.g., Operator reported vehicle breakdown / route disruption"
                className="input-editorial p-3 text-xs"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setCancelTarget(null)}
                className="btn-secondary px-4 py-2 text-xs"
              >
                Keep Trip
              </button>
              <button
                type="submit"
                disabled={submittingCancel}
                className="px-4 py-2 rounded-lg font-semibold bg-[#B42318] text-white hover:bg-[#911B12] disabled:opacity-50 transition-colors"
              >
                {submittingCancel ? "Cancelling..." : "Cancel Shared Trip"}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
};
