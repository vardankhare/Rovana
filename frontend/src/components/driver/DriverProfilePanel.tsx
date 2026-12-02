"use client";

import React, { useState } from "react";
import { DriverPrivateProfile } from "@/types";
import { ApiError } from "@/services/api";
import {
  formatLocalDateTime,
  validateDriverProfileForm,
} from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import {
  ShieldCheck,
  AlertCircle,
  CheckCircle2,
  Clock,
  Star,
  UserCheck,
  History,
} from "lucide-react";

interface DriverProfilePanelProps {
  profile: DriverPrivateProfile | null;
  onCreateProfile: (payload: {
    license_number: string;
    license_expiry?: string | null;
    experience_years: number;
    home_city: string;
    bio?: string | null;
  }) => Promise<void>;
  onUpdateProfile: (payload: {
    license_number?: string;
    license_expiry?: string | null;
    experience_years?: number;
    home_city?: string;
    bio?: string | null;
    status?: "active" | "inactive" | "offline";
    resubmit_for_review?: boolean;
  }) => Promise<void>;
}

export const DriverProfilePanel: React.FC<DriverProfilePanelProps> = ({
  profile,
  onCreateProfile,
  onUpdateProfile,
}) => {
  const [licenseNumber, setLicenseNumber] = useState(
    () => profile?.license_number || ""
  );
  const [licenseExpiryDate, setLicenseExpiryDate] = useState(() =>
    profile?.license_expiry ? profile.license_expiry.slice(0, 10) : ""
  );
  const [experienceYears, setExperienceYears] = useState<number>(
    () => profile?.experience_years ?? 1
  );
  const [homeCity, setHomeCity] = useState(() => profile?.home_city || "Mumbai");
  const [bio, setBio] = useState(() => profile?.bio || "");

  const [isSaving, setIsSaving] = useState(false);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent, resubmit = false) => {
    e.preventDefault();
    if (isSaving) return;

    setApiError(null);
    setSuccessMsg(null);
    const check = validateDriverProfileForm({
      licenseNumber,
      licenseExpiryDate,
      experienceYears,
      homeCity,
    });
    if (!check.valid) {
      setValidationErrors(check.errors);
      return;
    }

    setValidationErrors([]);
    setIsSaving(true);
    try {
      if (!profile) {
        await onCreateProfile({
          license_number: check.normalizedLicense,
          license_expiry: check.expiryIso ?? null,
          experience_years: experienceYears,
          home_city: homeCity.trim(),
          bio: bio.trim() || null,
        });
        setSuccessMsg(
          "Driver profile submitted! An administrator must manually review and approve it before you can publish rides."
        );
      } else {
        await onUpdateProfile({
          license_number: check.normalizedLicense,
          license_expiry: check.expiryIso ?? null,
          experience_years: experienceYears,
          home_city: homeCity.trim(),
          bio: bio.trim() || null,
          resubmit_for_review: resubmit,
        });
        setSuccessMsg(
          resubmit
            ? "Profile resubmitted for administrator verification."
            : "Driver profile updated."
        );
      }
    } catch (err) {
      setApiError(
        err instanceof ApiError
          ? err.message
          : "Unable to save driver profile. Verify your entries and try again."
      );
    } finally {
      setIsSaving(false);
    }
  };

  const handleToggleAvailability = async (targetStatus: "active" | "inactive") => {
    if (isSaving || !profile) return;
    setApiError(null);
    setSuccessMsg(null);
    setIsSaving(true);
    try {
      await onUpdateProfile({ status: targetStatus });
      setSuccessMsg(
        targetStatus === "active"
          ? "Driver status set to Active. You can now publish shared rides with a verified vehicle."
          : "Driver status set to Inactive."
      );
    } catch (err) {
      setApiError(
        err instanceof ApiError ? err.message : "Could not update driver availability."
      );
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 text-[#111312]">
      {/* Onboarding / Edit Form */}
      <form
        onSubmit={(e) => void handleSubmit(e, false)}
        noValidate
        className="lg:col-span-7 surface-card p-6 space-y-4"
      >
        <div className="border-b border-[#E2E4E0] pb-3 flex items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-[#111312]">
              {profile ? "Manage Driver Profile" : "Driver Onboarding Application"}
            </h2>
            <p className="text-xs text-[#6E7571]">
              {profile
                ? "Changing your license number triggers manual administrator re-verification."
                : "Register your driving license details. Manual administrator approval is required before publishing rides."}
            </p>
          </div>
          {profile && <StatusPill status={profile.approval_state} />}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label
              htmlFor="driver-license-no"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Driver License Number *
            </label>
            <input
              id="driver-license-no"
              type="text"
              value={licenseNumber}
              onChange={(e) => setLicenseNumber(e.target.value)}
              placeholder="e.g. MH01-20260001234"
              maxLength={40}
              className="input-editorial p-2.5 text-sm font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="driver-license-expiry"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              License Expiry Date (Optional)
            </label>
            <input
              id="driver-license-expiry"
              type="date"
              value={licenseExpiryDate}
              onChange={(e) => setLicenseExpiryDate(e.target.value)}
              className="input-editorial p-2.5 text-sm font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="driver-exp-years"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Driving Experience (Years)
            </label>
            <input
              id="driver-exp-years"
              type="number"
              min={0}
              max={80}
              value={experienceYears}
              onChange={(e) => setExperienceYears(Number(e.target.value) || 0)}
              className="input-editorial p-2.5 text-sm font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="driver-home-city"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Primary Operating City *
            </label>
            <input
              id="driver-home-city"
              type="text"
              value={homeCity}
              onChange={(e) => setHomeCity(e.target.value)}
              maxLength={80}
              className="input-editorial p-2.5 text-sm font-medium"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="driver-bio"
            className="block text-xs font-semibold text-[#111312] mb-1"
          >
            Corridor Introduction / Notes (Optional)
          </label>
          <textarea
            id="driver-bio"
            rows={2}
            maxLength={255}
            value={bio}
            onChange={(e) => setBio(e.target.value)}
            placeholder="Daily weekday commuter along Western Express & BKC corridors."
            className="input-editorial p-2.5 text-xs"
          />
        </div>

        {validationErrors.length > 0 && (
          <div
            role="alert"
            className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13] space-y-1"
          >
            {validationErrors.map((err) => (
              <p key={err} className="flex items-center gap-1.5 font-medium">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                {err}
              </p>
            ))}
          </div>
        )}

        {apiError && (
          <div
            role="alert"
            className="rounded-lg bg-[#FEF3F2] border border-[#B42318]/25 p-3 text-xs font-medium text-[#B42318] flex items-center gap-2"
          >
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{apiError}</span>
          </div>
        )}

        {successMsg && (
          <div
            role="status"
            className="rounded-lg bg-[#ECF3F0] border border-[#14533C]/25 p-3 text-xs font-medium text-[#14533C] flex items-center gap-2"
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <button
            type="submit"
            disabled={isSaving}
            className="btn-primary px-5 py-2.5 text-xs disabled:opacity-60"
          >
            {isSaving
              ? "Saving..."
              : profile
              ? "Update Driver Profile"
              : "Submit Onboarding Profile"}
          </button>

          {profile?.verification_status === "rejected" &&
            profile.status !== "suspended" && (
              <button
                type="button"
                disabled={isSaving}
                onClick={(e) => void handleSubmit(e, true)}
                className="btn-secondary px-4 py-2.5 text-xs"
              >
                Resubmit for Admin Approval
              </button>
            )}
        </div>
      </form>

      {/* Right Column: Approval Lifecycle & Audit Trail */}
      <aside className="lg:col-span-5 space-y-4">
        <div className="surface-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-[#E2E4E0] pb-3">
            <h3 className="text-sm font-semibold text-[#111312] flex items-center gap-1.5">
              <UserCheck className="h-4 w-4 text-[#14533C]" />
              Verification &amp; Availability
            </h3>
            {profile && <StatusPill status={profile.approval_state} />}
          </div>

          {!profile ? (
            <div className="surface-subtle p-4 text-xs text-[#4B524E] space-y-1.5">
              <p className="font-semibold text-[#111312]">Not Yet Onboarded</p>
              <p>
                Complete the form on the left to submit your license details. An
                administrator must manually verify your profile before rides can be
                published.
              </p>
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2.5 text-center">
                <div className="surface-subtle p-3">
                  <span className="text-xs text-[#6E7571] block">Rating</span>
                  <span className="text-base font-semibold text-[#111312] inline-flex items-center gap-1">
                    <Star className="h-3.5 w-3.5 text-[#9A5B13] fill-[#9A5B13]" />
                    {profile.rating.toFixed(1)}
                  </span>
                </div>
                <div className="surface-subtle p-3">
                  <span className="text-xs text-[#6E7571] block">
                    Completed Trips
                  </span>
                  <span className="text-base font-semibold text-[#111312]">
                    {profile.total_trips}
                  </span>
                </div>
              </div>

              <div className="rounded-lg bg-[#ECF3F0] border border-[#14533C]/20 p-3 space-y-1">
                <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                  {profile.can_publish_rides ? (
                    <ShieldCheck className="h-4 w-4 text-[#14533C]" />
                  ) : (
                    <Clock className="h-4 w-4 text-[#9A5B13]" />
                  )}
                  {profile.can_publish_rides
                    ? "Verified & Active for Ride Publishing"
                    : profile.approval_state === "suspended"
                    ? "Account Suspended — Contact Admin"
                    : profile.approval_state === "rejected"
                    ? "Verification Rejected — Review Notes Below"
                    : profile.verification_status !== "verified"
                    ? "Pending Manual Administrator Review"
                    : "Verified Driver (Currently Inactive)"}
                </p>
                {profile.review_notes && (
                  <p className="text-xs text-[#4B524E]">
                    <strong>Admin Note:</strong> {profile.review_notes}
                  </p>
                )}
              </div>

              {profile.verification_status === "verified" &&
                profile.status !== "suspended" && (
                  <div className="flex items-center justify-between gap-2 pt-1">
                    <span className="text-xs font-medium text-[#4B524E]">
                      Driver Availability Status
                    </span>
                    <button
                      type="button"
                      disabled={isSaving}
                      onClick={() =>
                        void handleToggleAvailability(
                          profile.status === "active" ? "inactive" : "active"
                        )
                      }
                      className="btn-secondary px-3.5 py-1.5 text-xs"
                    >
                      {profile.status === "active"
                        ? "Go Inactive / Offline"
                        : "Set Active"}
                    </button>
                  </div>
                )}

              {profile.approval_logs.length > 0 && (
                <div className="pt-2 border-t border-[#E2E4E0] space-y-2">
                  <p className="text-xs font-semibold text-[#111312] flex items-center gap-1">
                    <History className="h-3.5 w-3.5 text-[#14533C]" />
                    Approval Audit Trail
                  </p>
                  <ul className="space-y-1.5 max-h-44 overflow-y-auto pr-1">
                    {profile.approval_logs.map((log) => (
                      <li
                        key={log.id}
                        className="surface-subtle px-3 py-2 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2 font-semibold text-[#111312]">
                          <span className="capitalize">{log.action}</span>
                          <span className="text-[11px] font-normal text-[#6E7571]">
                            {formatLocalDateTime(log.created_at)}
                          </span>
                        </div>
                        {log.reason && (
                          <p className="text-[#4B524E] mt-0.5">{log.reason}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
};
