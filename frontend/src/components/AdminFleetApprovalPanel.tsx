"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import {
  AdminDriverReviewItem,
  AdminVehicleReviewItem,
  DriverReviewDecision,
  VehicleStatus,
} from "@/types";
import { api, ApiError } from "@/services/api";
import {
  formatLocalDateTime,
  validateAdminReason,
  validateAdminSearchInput,
} from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import {
  ShieldCheck,
  Car,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  UserCheck,
  Ban,
  RotateCcw,
  Search,
  History,
  X,
} from "lucide-react";

type FleetFilterTab =
  | "all"
  | "pending"
  | "approved"
  | "rejected"
  | "suspended";

const FILTER_TABS: Array<{ key: FleetFilterTab; label: string }> = [
  { key: "all", label: "All Fleet" },
  { key: "pending", label: "Pending" },
  { key: "approved", label: "Approved Fleet" },
  { key: "rejected", label: "Rejected" },
  { key: "suspended", label: "Suspended Drivers" },
];

export const AdminFleetApprovalPanel: React.FC = () => {
  const [drivers, setDrivers] = useState<AdminDriverReviewItem[]>([]);
  const [vehicles, setVehicles] = useState<AdminVehicleReviewItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [filterTab, setFilterTab] = useState<FleetFilterTab>("all");
  const [searchInput, setSearchInput] = useState("");

  const [reasonDrafts, setReasonDrafts] = useState<Record<string, string>>({});
  const [statusDrafts, setStatusDrafts] = useState<
    Record<string, VehicleStatus>
  >({});
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [selectedDriverDetail, setSelectedDriverDetail] =
    useState<AdminDriverReviewItem | null>(null);
  const [selectedVehicleDetail, setSelectedVehicleDetail] =
    useState<AdminVehicleReviewItem | null>(null);

  const actionLockRef = useRef(false);

  const loadFleet = useCallback(async (qValue?: string) => {
    const cleanQ = (qValue ?? "").trim();
    const checkQ = validateAdminSearchInput(cleanQ);
    if (!checkQ.valid) {
      setErrorMsg(checkQ.error);
      return;
    }

    setRefreshing(true);
    setErrorMsg(null);
    try {
      const opts = checkQ.cleaned ? { q: checkQ.cleaned } : undefined;
      const [drvList, vehList] = await Promise.all([
        api.adminListDrivers(opts),
        api.adminListVehicles(opts),
      ]);
      setDrivers(drvList);
      setVehicles(vehList);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load driver and vehicle approval queue."
      );
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([api.adminListDrivers(), api.adminListVehicles()])
      .then(([drvList, vehList]) => {
        if (!active) return;
        setDrivers(drvList);
        setVehicles(vehList);
        setErrorMsg(null);
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof ApiError
            ? err.message
            : "Unable to load driver and vehicle approval queue."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (evt: KeyboardEvent) => {
      if (evt.key === "Escape") {
        setSelectedDriverDetail(null);
        setSelectedVehicleDetail(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleDriverReview = async (
    driverId: string,
    decision: DriverReviewDecision
  ) => {
    if (actionLockRef.current) return;
    const reason = (reasonDrafts[driverId] || "").trim();
    if ((decision === "reject" || decision === "suspend") && reason.length < 3) {
      setErrorMsg(
        `Please enter a brief review reason (at least 3 characters) before choosing '${decision}'.`
      );
      return;
    }

    actionLockRef.current = true;
    setBusyKey(`drv:${driverId}`);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const updated = await api.adminReviewDriver(driverId, {
        decision,
        reason: reason || `Manual admin review: ${decision}`,
      });
      setDrivers((prev) =>
        prev.map((d) => (d.id === updated.id ? updated : d))
      );
      if (selectedDriverDetail?.id === updated.id) {
        setSelectedDriverDetail(updated);
      }
      setSuccessMsg(
        `Driver ${updated.driver_display_name} updated (${updated.approval_state}).`
      );
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Driver review action failed."
      );
    } finally {
      actionLockRef.current = false;
      setBusyKey(null);
    }
  };

  const handleVehicleReview = async (
    vehicleId: string,
    decision: "approve" | "reject"
  ) => {
    if (actionLockRef.current) return;
    const reason = (reasonDrafts[vehicleId] || "").trim();
    if (decision === "reject" && reason.length < 3) {
      setErrorMsg(
        "Please enter a rejection reason (at least 3 characters) for the vehicle."
      );
      return;
    }

    actionLockRef.current = true;
    setBusyKey(`veh:${vehicleId}`);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const updated = await api.adminReviewVehicle(vehicleId, {
        decision,
        reason: reason || `Manual admin vehicle review: ${decision}`,
      });
      setVehicles((prev) =>
        prev.map((v) => (v.id === updated.id ? updated : v))
      );
      if (selectedVehicleDetail?.id === updated.id) {
        setSelectedVehicleDetail(updated);
      }
      setSuccessMsg(
        `Vehicle ${updated.plate_number} updated (${updated.verification_status}).`
      );
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Vehicle review action failed."
      );
    } finally {
      actionLockRef.current = false;
      setBusyKey(null);
    }
  };

  const handleVehicleStatusUpdate = async (vehicle: AdminVehicleReviewItem) => {
    if (actionLockRef.current) return;
    const nextStatus =
      statusDrafts[vehicle.id] || (vehicle.status as VehicleStatus);
    if (nextStatus === vehicle.status) {
      setErrorMsg("Select a different operational vehicle status first.");
      return;
    }
    const reasonCheck = validateAdminReason(reasonDrafts[vehicle.id] || "");
    if (!reasonCheck.valid) {
      setErrorMsg(
        reasonCheck.error ||
          "Please provide a short operational note (at least 3 characters)."
      );
      return;
    }

    actionLockRef.current = true;
    setBusyKey(`veh_st:${vehicle.id}`);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const updated = await api.adminUpdateVehicleStatus(vehicle.id, {
        status: nextStatus,
        reason: reasonCheck.cleaned,
      });
      setVehicles((prev) =>
        prev.map((v) => (v.id === updated.id ? updated : v))
      );
      if (selectedVehicleDetail?.id === updated.id) {
        setSelectedVehicleDetail(updated);
      }
      setSuccessMsg(
        `Vehicle ${updated.plate_number} status set to '${updated.status}'.`
      );
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Vehicle status update failed."
      );
    } finally {
      actionLockRef.current = false;
      setBusyKey(null);
    }
  };

  const openDriverDetail = async (driverId: string) => {
    setErrorMsg(null);
    try {
      const detail = await api.adminGetDriverDetail(driverId);
      setSelectedDriverDetail(detail);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load driver verification details."
      );
    }
  };

  const openVehicleDetail = async (vehicleId: string) => {
    setErrorMsg(null);
    try {
      const detail = await api.adminGetVehicleDetail(vehicleId);
      setSelectedVehicleDetail(detail);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load vehicle verification details."
      );
    }
  };

  const filteredDrivers = useMemo(() => {
    if (filterTab === "all") return drivers;
    if (filterTab === "pending") {
      return drivers.filter(
        (d) =>
          d.approval_state === "pending" ||
          d.verification_status === "pending"
      );
    }
    if (filterTab === "approved") {
      return drivers.filter(
        (d) =>
          d.approval_state === "approved" ||
          (d.verification_status === "verified" && d.status !== "suspended")
      );
    }
    if (filterTab === "rejected") {
      return drivers.filter(
        (d) =>
          d.approval_state === "rejected" || d.verification_status === "rejected"
      );
    }
    return drivers.filter(
      (d) => d.approval_state === "suspended" || d.status === "suspended"
    );
  }, [drivers, filterTab]);

  const filteredVehicles = useMemo(() => {
    if (filterTab === "all") return vehicles;
    if (filterTab === "pending") {
      return vehicles.filter((v) => v.verification_status === "pending");
    }
    if (filterTab === "approved") {
      return vehicles.filter((v) => v.verification_status === "verified");
    }
    if (filterTab === "rejected") {
      return vehicles.filter((v) => v.verification_status === "rejected");
    }
    return vehicles.filter((v) => v.driver_approval_state === "suspended");
  }, [vehicles, filterTab]);

  return (
    <section
      aria-labelledby="admin-fleet-approvals-heading"
      className="surface-card p-5 sm:p-7 space-y-5 text-[#111312]"
    >
      <div className="flex flex-col gap-4 border-b border-[#E2E4E0] pb-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2
              id="admin-fleet-approvals-heading"
              className="text-lg font-semibold text-[#111312] flex items-center gap-2"
            >
              <ShieldCheck className="h-5 w-5 text-[#14533C]" />
              Manual Fleet &amp; Driver Verification Queue
            </h2>
            <p className="text-xs text-[#6E7571] mt-0.5">
              Review pending onboarding, inspect immutable verification logs,
              manage vehicle availability, and suspend unsafe operators.
              Self-approval is blocked server-side.
            </p>
          </div>

          <button
            type="button"
            onClick={() => void loadFleet(searchInput)}
            disabled={refreshing}
            className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1 self-start sm:self-auto"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
            />
            Refresh Fleet
          </button>
        </div>

        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {FILTER_TABS.map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setFilterTab(tab.key)}
                aria-pressed={filterTab === tab.key}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors ${
                  filterTab === tab.key
                    ? "bg-[#14533C] text-white border-[#14533C]"
                    : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:bg-[#EFEFED]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadFleet(searchInput);
            }}
            className="flex items-center gap-2"
          >
            <div className="relative flex-1 sm:w-64">
              <Search className="h-3.5 w-3.5 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                maxLength={80}
                placeholder="Search driver, city, model, plate..."
                aria-label="Search drivers and vehicles"
                className="input-editorial pl-8 pr-3 py-1.5 text-xs"
              />
            </div>
            <button
              type="submit"
              className="btn-primary px-3 py-1.5 text-xs"
            >
              Search
            </button>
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
          Loading driver &amp; vehicle approval queue...
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Drivers Queue */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold text-[#4B524E] flex items-center gap-1.5">
              <UserCheck className="h-4 w-4 text-[#14533C]" />
              Driver Applications ({filteredDrivers.length})
            </h3>

            {filteredDrivers.length === 0 ? (
              <div className="surface-subtle p-5 text-xs text-[#6E7571]">
                No driver profiles match this filter.
              </div>
            ) : (
              filteredDrivers.map((drv) => {
                const isBusy = busyKey === `drv:${drv.id}`;
                return (
                  <article
                    key={drv.id}
                    className="surface-subtle p-4 space-y-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-semibold text-[#111312]">
                          {drv.driver_display_name} &middot; {drv.home_city}
                        </p>
                        <p className="text-xs font-mono text-[#4B524E]">
                          License: {drv.license_number} &middot;{" "}
                          {drv.experience_years}y exp &middot;{" "}
                          {drv.vehicles_count} vehicle(s)
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <StatusPill status={drv.approval_state} />
                      </div>
                    </div>

                    {drv.review_notes && (
                      <p className="text-xs text-[#4B524E]">
                        Last Note: {drv.review_notes}
                        {drv.reviewed_at
                          ? ` (${formatLocalDateTime(drv.reviewed_at)})`
                          : ""}
                      </p>
                    )}

                    <input
                      type="text"
                      placeholder="Review / rejection / suspension reason..."
                      value={reasonDrafts[drv.id] || ""}
                      onChange={(e) =>
                        setReasonDrafts((prev) => ({
                          ...prev,
                          [drv.id]: e.target.value,
                        }))
                      }
                      aria-label={`Review reason for ${drv.driver_display_name}`}
                      className="input-editorial px-3 py-1.5 text-xs"
                    />

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {drv.status !== "suspended" &&
                          drv.verification_status !== "verified" && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() =>
                                void handleDriverReview(drv.id, "approve")
                              }
                              className="btn-primary px-3 py-1.5 text-xs disabled:opacity-50"
                            >
                              Approve Driver
                            </button>
                          )}
                        {drv.status !== "suspended" &&
                          drv.verification_status !== "rejected" && (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() =>
                                void handleDriverReview(drv.id, "reject")
                              }
                              className="px-3 py-1.5 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] border border-[#B42318]/25 hover:bg-[#FEE4E2] disabled:opacity-50 transition-colors"
                            >
                              Reject
                            </button>
                          )}
                        {drv.status !== "suspended" ? (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              void handleDriverReview(drv.id, "suspend")
                            }
                            className="px-3 py-1.5 rounded-lg text-xs font-semibold text-[#9A5B13] bg-[#FDF6EC] border border-[#9A5B13]/25 hover:bg-[#FCECD7] inline-flex items-center gap-1 disabled:opacity-50 transition-colors"
                          >
                            <Ban className="h-3 w-3" />
                            Suspend
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              void handleDriverReview(drv.id, "reactivate")
                            }
                            className="btn-secondary px-3 py-1.5 text-xs inline-flex items-center gap-1 disabled:opacity-50"
                          >
                            <RotateCcw className="h-3 w-3" />
                            Reactivate
                          </button>
                        )}
                      </div>

                      <button
                        type="button"
                        onClick={() => void openDriverDetail(drv.id)}
                        className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-[#111312] bg-white border border-[#E2E4E0] hover:bg-[#EFEFED] inline-flex items-center gap-1 transition-colors"
                      >
                        <History className="h-3 w-3" />
                        Details &amp; History ({drv.approval_logs?.length ?? 0})
                      </button>
                    </div>
                  </article>
                );
              })
            )}
          </div>

          {/* Vehicles Queue */}
          <div className="space-y-3">
            <h3 className="text-xs font-semibold text-[#4B524E] flex items-center gap-1.5">
              <Car className="h-4 w-4 text-[#14533C]" />
              Registered Vehicles ({filteredVehicles.length})
            </h3>

            {filteredVehicles.length === 0 ? (
              <div className="surface-subtle p-5 text-xs text-[#6E7571]">
                No registered vehicles match this filter.
              </div>
            ) : (
              filteredVehicles.map((veh) => {
                const isBusy =
                  busyKey === `veh:${veh.id}` || busyKey === `veh_st:${veh.id}`;
                const selectedOpStatus =
                  statusDrafts[veh.id] || (veh.status as VehicleStatus);

                return (
                  <article
                    key={veh.id}
                    className="surface-subtle p-4 space-y-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-semibold text-[#111312]">
                          {veh.make_model} ({veh.category})
                        </p>
                        <p className="text-xs text-[#4B524E]">
                          Owner: {veh.driver_display_name} &middot;{" "}
                          <span className="font-mono font-semibold">
                            {veh.plate_number}
                          </span>{" "}
                          &middot; {veh.passenger_seat_capacity}/
                          {veh.total_seat_capacity} seats &middot;{" "}
                          {veh.luggage_capacity} luggage
                          {veh.wheelchair_accessible ? " · Wheelchair OK" : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-1">
                        <StatusPill status={veh.verification_status} />
                        <StatusPill status={veh.status} prefix="Op" />
                      </div>
                    </div>

                    <input
                      type="text"
                      placeholder="Vehicle verification / status note..."
                      value={reasonDrafts[veh.id] || ""}
                      onChange={(e) =>
                        setReasonDrafts((prev) => ({
                          ...prev,
                          [veh.id]: e.target.value,
                        }))
                      }
                      aria-label={`Review note for ${veh.plate_number}`}
                      className="input-editorial px-3 py-1.5 text-xs"
                    />

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {veh.verification_status !== "verified" && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              void handleVehicleReview(veh.id, "approve")
                            }
                            className="btn-primary px-3 py-1.5 text-xs disabled:opacity-50"
                          >
                            Verify Vehicle
                          </button>
                        )}
                        {veh.verification_status !== "rejected" && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() =>
                              void handleVehicleReview(veh.id, "reject")
                            }
                            className="px-3 py-1.5 rounded-lg text-xs font-semibold text-[#B42318] bg-[#FEF3F2] border border-[#B42318]/25 hover:bg-[#FEE4E2] disabled:opacity-50 transition-colors"
                          >
                            Reject Vehicle
                          </button>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <select
                          aria-label={`Operational status for ${veh.plate_number}`}
                          value={selectedOpStatus}
                          onChange={(e) =>
                            setStatusDrafts((prev) => ({
                              ...prev,
                              [veh.id]: e.target.value as VehicleStatus,
                            }))
                          }
                          className="rounded-lg border border-[#E2E4E0] px-2 py-1 text-xs bg-white font-medium text-[#111312]"
                        >
                          <option value="active">Active</option>
                          <option value="maintenance">Maintenance</option>
                          <option value="inactive">Inactive</option>
                          <option value="retired">Retired</option>
                        </select>
                        <button
                          type="button"
                          disabled={
                            isBusy || selectedOpStatus === veh.status
                          }
                          onClick={() => void handleVehicleStatusUpdate(veh)}
                          className="btn-secondary px-2.5 py-1 text-xs disabled:opacity-50"
                        >
                          Set Status
                        </button>
                        <button
                          type="button"
                          onClick={() => void openVehicleDetail(veh.id)}
                          className="px-2.5 py-1 rounded-lg text-xs font-medium text-[#111312] bg-white border border-[#E2E4E0] hover:bg-[#EFEFED] inline-flex items-center gap-1 transition-colors"
                        >
                          <History className="h-3 w-3" />
                          History ({veh.approval_logs?.length ?? 0})
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Driver Verification Detail Modal */}
      {selectedDriverDetail && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="driver-detail-modal-title"
          className="fixed inset-0 z-50 bg-[#111312]/45 flex items-center justify-center p-4"
        >
          <div className="max-w-lg w-full rounded-xl bg-white p-6 border border-[#E2E4E0] shadow-md space-y-4 max-h-[85vh] overflow-y-auto text-xs">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="driver-detail-modal-title"
                  className="text-base font-semibold text-[#111312]"
                >
                  {selectedDriverDetail.driver_display_name} &middot;{" "}
                  {selectedDriverDetail.home_city}
                </h3>
                <p className="text-xs font-mono text-[#6E7571]">
                  ID: {selectedDriverDetail.id} &middot; License:{" "}
                  {selectedDriverDetail.license_number}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setSelectedDriverDetail(null)}
                className="p-1.5 rounded-lg text-[#4B524E] hover:bg-[#EFEFED]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusPill status={selectedDriverDetail.approval_state} />
              <span className="text-xs text-[#4B524E]">
                Rating: {selectedDriverDetail.rating.toFixed(1)} &middot; Trips:{" "}
                {selectedDriverDetail.total_trips} &middot;{" "}
                {selectedDriverDetail.experience_years}y exp
              </span>
            </div>

            {selectedDriverDetail.vehicles &&
              selectedDriverDetail.vehicles.length > 0 && (
                <div className="space-y-1.5">
                  <p className="font-semibold text-[#111312]">Linked Vehicles</p>
                  {selectedDriverDetail.vehicles.map((v) => (
                    <div
                      key={v.id}
                      className="surface-subtle px-3 py-2 flex items-center justify-between gap-2"
                    >
                      <span>
                        {v.make_model} ({v.category}) &middot;{" "}
                        <span className="font-mono">{v.plate_number}</span>
                      </span>
                      <div className="flex items-center gap-1">
                        <StatusPill status={v.verification_status} />
                        <StatusPill status={v.status} />
                      </div>
                    </div>
                  ))}
                </div>
              )}

            <div className="space-y-1.5">
              <p className="font-semibold text-[#111312]">
                Verification Audit History
              </p>
              {selectedDriverDetail.approval_logs.length === 0 ? (
                <p className="text-[#6E7571]">No approval logs recorded.</p>
              ) : (
                selectedDriverDetail.approval_logs.map((log) => (
                  <div
                    key={log.id}
                    className="surface-subtle p-2.5 space-y-0.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold uppercase text-[11px] text-[#14533C]">
                        {log.action} ({log.previous_status || "new"} &rarr;{" "}
                        {log.new_status})
                      </span>
                      <span className="text-[11px] text-[#6E7571]">
                        {formatLocalDateTime(log.created_at)}
                      </span>
                    </div>
                    {log.reason && (
                      <p className="text-xs text-[#4B524E]">{log.reason}</p>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Vehicle Verification Detail Modal */}
      {selectedVehicleDetail && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="vehicle-detail-modal-title"
          className="fixed inset-0 z-50 bg-[#111312]/45 flex items-center justify-center p-4"
        >
          <div className="max-w-lg w-full rounded-xl bg-white p-6 border border-[#E2E4E0] shadow-md space-y-4 max-h-[85vh] overflow-y-auto text-xs">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="vehicle-detail-modal-title"
                  className="text-base font-semibold text-[#111312]"
                >
                  {selectedVehicleDetail.make_model} (
                  {selectedVehicleDetail.category})
                </h3>
                <p className="text-xs font-mono text-[#6E7571]">
                  Plate: {selectedVehicleDetail.plate_number} &middot; Owner:{" "}
                  {selectedVehicleDetail.driver_display_name}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setSelectedVehicleDetail(null)}
                className="p-1.5 rounded-lg text-[#4B524E] hover:bg-[#EFEFED]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StatusPill status={selectedVehicleDetail.verification_status} />
              <StatusPill status={selectedVehicleDetail.status} prefix="Op" />
              <span className="text-xs text-[#4B524E]">
                {selectedVehicleDetail.passenger_seat_capacity}/
                {selectedVehicleDetail.total_seat_capacity} seats &middot;{" "}
                {selectedVehicleDetail.fuel_type}
              </span>
            </div>

            <div className="space-y-1.5">
              <p className="font-semibold text-[#111312]">
                Vehicle Verification History
              </p>
              {selectedVehicleDetail.approval_logs.length === 0 ? (
                <p className="text-[#6E7571]">No verification history found.</p>
              ) : (
                selectedVehicleDetail.approval_logs.map((log) => (
                  <div
                    key={log.id}
                    className="surface-subtle p-2.5 space-y-0.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold uppercase text-[11px] text-[#14533C]">
                        {log.action} ({log.previous_status || "new"} &rarr;{" "}
                        {log.new_status})
                      </span>
                      <span className="text-[11px] text-[#6E7571]">
                        {formatLocalDateTime(log.created_at)}
                      </span>
                    </div>
                    {log.reason && (
                      <p className="text-xs text-[#4B524E]">{log.reason}</p>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
};
