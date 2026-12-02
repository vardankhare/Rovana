"use client";

import React, { useState, useEffect, useCallback, useRef } from "react";
import { AdminUserItem } from "@/types";
import { api, ApiError } from "@/services/api";
import {
  formatLocalDateTime,
  projectAdminUserForSafeDisplay,
  validateAdminReason,
  validateAdminSearchInput,
} from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import {
  Users,
  Search,
  RefreshCw,
  Ban,
  RotateCcw,
  AlertCircle,
  CheckCircle2,
  X,
} from "lucide-react";

interface AdminUserManagementPanelProps {
  currentAdminUserId?: string;
  onMutated?: () => void;
}

const PAGE_SIZE = 10;

export const AdminUserManagementPanel: React.FC<
  AdminUserManagementPanelProps
> = ({ currentAdminUserId, onMutated }) => {
  const [items, setItems] = useState<AdminUserItem[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [roleFilter, setRoleFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");

  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [modalUser, setModalUser] = useState<{
    user: AdminUserItem;
    mode: "suspend" | "reactivate";
  } | null>(null);
  const [actionReason, setActionReason] = useState("");
  const [submittingAction, setSubmittingAction] = useState(false);
  const actionLockRef = useRef(false);

  const fetchUsers = useCallback(
    async (
      nextOffset: number,
      nextRole: string,
      nextActive: "" | "true" | "false",
      nextQ: string
    ) => {
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await api.adminListUsers({
          role: nextRole || undefined,
          is_active:
            nextActive === "" ? undefined : nextActive === "true",
          q: nextQ || undefined,
          limit: PAGE_SIZE,
          offset: nextOffset,
        });
        setItems(res.items);
        setTotal(res.total);
      } catch (err) {
        setErrorMsg(
          err instanceof ApiError ? err.message : "Unable to load user directory."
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
      .adminListUsers({
        role: roleFilter || undefined,
        is_active: activeFilter === "" ? undefined : activeFilter === "true",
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
          err instanceof ApiError ? err.message : "Unable to load user directory."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [roleFilter, activeFilter, appliedSearch, offset]);

  useEffect(() => {
    const onKeyDown = (evt: KeyboardEvent) => {
      if (evt.key === "Escape") setModalUser(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleConfirmUserAction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!modalUser || actionLockRef.current) return;

    if (modalUser.mode === "suspend") {
      const check = validateAdminReason(actionReason);
      if (!check.valid) {
        setErrorMsg(check.error);
        return;
      }
    }

    actionLockRef.current = true;
    setSubmittingAction(true);
    setErrorMsg(null);
    setSuccessMsg(null);

    try {
      const updated =
        modalUser.mode === "suspend"
          ? await api.adminSuspendUser(modalUser.user.id, {
              reason: actionReason.trim(),
            })
          : await api.adminReactivateUser(modalUser.user.id, {
              note: actionReason.trim() || undefined,
            });
      setModalUser(null);
      setActionReason("");
      setItems((prev) => prev.map((u) => (u.id === updated.id ? updated : u)));
      setSuccessMsg(
        `User ${updated.full_name} account is now '${updated.account_status}'.`
      );
      onMutated?.();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : "Account status action failed."
      );
    } finally {
      actionLockRef.current = false;
      setSubmittingAction(false);
    }
  };

  return (
    <section
      aria-labelledby="admin-users-heading"
      className="surface-card p-5 sm:p-7 space-y-5 text-[#111312]"
    >
      <div className="flex flex-col gap-4 border-b border-[#E2E4E0] pb-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2
              id="admin-users-heading"
              className="text-lg font-semibold text-[#111312] flex items-center gap-2"
            >
              <Users className="h-5 w-5 text-[#14533C]" />
              User Account Directory &amp; Safety Suspension
            </h2>
            <p className="text-xs text-[#6E7571] mt-0.5">
              Paginated directory with redacted identifiers, linked driver
              verification summaries, and safe non-destructive account suspension.
              Role escalation and destructive deletion are disabled.
            </p>
          </div>
          <button
            type="button"
            onClick={() =>
              void fetchUsers(offset, roleFilter, activeFilter, appliedSearch)
            }
            disabled={loading}
            className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            />
            Refresh Users
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
          <select
            aria-label="Filter users by role"
            value={roleFilter}
            onChange={(e) => {
              setOffset(0);
              setLoading(true);
              setRoleFilter(e.target.value);
            }}
            className="input-editorial px-3 py-2 font-medium"
          >
            <option value="">All Roles</option>
            <option value="commuter">Passenger / Commuter</option>
            <option value="driver">Driver</option>
            <option value="admin">Administrator</option>
          </select>

          <select
            aria-label="Filter users by account status"
            value={activeFilter}
            onChange={(e) => {
              setOffset(0);
              setLoading(true);
              setActiveFilter(e.target.value as "" | "true" | "false");
            }}
            className="input-editorial px-3 py-2 font-medium"
          >
            <option value="">All Account States</option>
            <option value="true">Active Accounts</option>
            <option value="false">Suspended Accounts</option>
          </select>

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
                placeholder="Search user ID, full name or email..."
                aria-label="Search users"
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
          Loading user directory...
        </div>
      ) : items.length === 0 ? (
        <div className="surface-subtle p-6 text-center text-xs text-[#6E7571]">
          No users matched your search criteria.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((rawUser) => {
            const safe = projectAdminUserForSafeDisplay(rawUser);
            const isSelf = Boolean(
              currentAdminUserId && safe.id === currentAdminUserId
            );
            const canToggle = safe.role !== "admin" && !isSelf;

            return (
              <article
                key={safe.id}
                className="surface-subtle p-4 text-xs flex flex-col md:flex-row md:items-center justify-between gap-4"
              >
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-sm text-[#111312]">
                      {safe.fullName}
                    </span>
                    <StatusPill status={safe.accountStatus} />
                    <span className="text-[11px] font-medium uppercase px-2 py-0.5 rounded-full bg-white border border-[#E2E4E0] text-[#4B524E]">
                      {safe.role}
                    </span>
                    {isSelf && (
                      <span className="text-[11px] font-semibold text-[#14533C]">
                        (You)
                      </span>
                    )}
                  </div>

                  <p className="text-xs font-mono text-[#4B524E]">
                    {safe.id} &middot; {safe.emailMasked}
                  </p>

                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#4B524E]">
                    <span>Ride Requests: {safe.rideRequestsCount}</span>
                    <span>Bookings: {safe.bookingsCount}</span>
                    {safe.createdAt && (
                      <span>Joined: {formatLocalDateTime(safe.createdAt)}</span>
                    )}
                  </div>

                  {safe.driverProfile && (
                    <div className="flex flex-wrap items-center gap-2 pt-0.5 text-xs">
                      <span className="font-semibold text-[#111312]">
                        Driver Profile:
                      </span>
                      <StatusPill status={safe.driverProfile.approvalState} />
                      <span className="text-[#4B524E]">
                        {safe.driverProfile.vehiclesCount} vehicle(s) &middot;{" "}
                        {safe.driverProfile.totalTrips} completed trip(s)
                      </span>
                    </div>
                  )}

                  {!safe.isActive && safe.suspensionReason && (
                    <p className="text-xs font-medium text-[#B42318]">
                      Suspended: {safe.suspensionReason}
                    </p>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {canToggle ? (
                    safe.isActive ? (
                      <button
                        type="button"
                        onClick={() => {
                          setModalUser({ user: rawUser, mode: "suspend" });
                          setActionReason("");
                          setErrorMsg(null);
                        }}
                        className="px-3 py-1.5 rounded-lg font-semibold text-xs text-[#B42318] bg-[#FEF3F2] border border-[#B42318]/25 hover:bg-[#FEE4E2] inline-flex items-center gap-1 transition-colors"
                      >
                        <Ban className="h-3.5 w-3.5" />
                        Suspend Account
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setModalUser({ user: rawUser, mode: "reactivate" });
                          setActionReason("");
                          setErrorMsg(null);
                        }}
                        className="btn-secondary px-3 py-1.5 text-xs inline-flex items-center gap-1"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        Reactivate
                      </button>
                    )
                  ) : (
                    <span className="text-xs font-medium text-[#6E7571]">
                      Protected Admin
                    </span>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {total > 0 && (
        <div className="flex items-center justify-between gap-3 pt-2 border-t border-[#E2E4E0] text-xs text-[#4B524E]">
          <span>
            Showing {offset + 1}&ndash;{Math.min(offset + PAGE_SIZE, total)} of{" "}
            {total} users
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

      {modalUser && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="user-action-modal-title"
          className="fixed inset-0 z-50 bg-[#111312]/45 flex items-center justify-center p-4"
        >
          <form
            onSubmit={(e) => void handleConfirmUserAction(e)}
            className="max-w-md w-full rounded-xl bg-white p-6 border border-[#E2E4E0] shadow-md space-y-4 text-xs"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3
                  id="user-action-modal-title"
                  className="text-base font-semibold text-[#111312]"
                >
                  {modalUser.mode === "suspend"
                    ? "Confirm Account Suspension"
                    : "Confirm Account Reactivation"}
                </h3>
                <p className="text-xs text-[#4B524E] mt-1">
                  Target: <strong>{modalUser.user.full_name}</strong> (
                  {modalUser.user.email_masked}).{" "}
                  {modalUser.mode === "suspend"
                    ? "Suspending revokes API authentication, OTP login, and matching eligibility immediately."
                    : "Reactivating restores authentication and platform eligibility."}
                </p>
              </div>
              <button
                type="button"
                aria-label="Close"
                onClick={() => setModalUser(null)}
                className="p-1.5 rounded-lg text-[#4B524E] hover:bg-[#EFEFED]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-1">
              <label
                htmlFor="user-action-reason"
                className="font-semibold text-[#111312] block"
              >
                {modalUser.mode === "suspend"
                  ? "Suspension Reason (required)"
                  : "Reactivation Note (optional)"}
              </label>
              <textarea
                id="user-action-reason"
                required={modalUser.mode === "suspend"}
                minLength={modalUser.mode === "suspend" ? 3 : 0}
                maxLength={255}
                rows={3}
                value={actionReason}
                onChange={(e) => setActionReason(e.target.value)}
                placeholder={
                  modalUser.mode === "suspend"
                    ? "e.g., Policy violation / safety investigation"
                    : "Optional verification note..."
                }
                className="input-editorial p-3 text-xs"
              />
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setModalUser(null)}
                className="btn-secondary px-4 py-2 text-xs"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={submittingAction}
                className={`px-4 py-2 rounded-lg font-semibold text-white disabled:opacity-50 transition-colors ${
                  modalUser.mode === "suspend"
                    ? "bg-[#B42318] hover:bg-[#911B12]"
                    : "bg-[#14533C] hover:bg-[#0F402E]"
                }`}
              >
                {submittingAction
                  ? "Processing..."
                  : modalUser.mode === "suspend"
                  ? "Suspend User"
                  : "Reactivate User"}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
};
