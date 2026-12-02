"use client";

import React, { useState, useEffect, useCallback, useMemo, useRef } from "react";
import { AuthGuard } from "@/components/AuthGuard";
import { Header } from "@/components/Header";
import { StatusPill } from "@/components/StatusPill";
import { DriverProfilePanel } from "@/components/driver/DriverProfilePanel";
import { VehicleFleetPanel } from "@/components/driver/VehicleFleetPanel";
import { PublishTripPanel } from "@/components/driver/PublishTripPanel";
import { DriverTripsPanel } from "@/components/driver/DriverTripsPanel";
import { DemoDriverDirectoryPanel } from "@/components/driver/DemoDriverDirectoryPanel";
import { SchematicRouteMap } from "@/components/SchematicRouteMap";
import { api, ApiError } from "@/services/api";
import { useAuth } from "@/context/AuthContext";
import {
  DriverPrivateProfile,
  DriverTripDetail,
  DriverTripPublishCreate,
  Location,
  VehicleCreate,
  VehicleOwner,
  VehicleUpdate,
} from "@/types";
import {
  Car,
  PlusCircle,
  Route,
  UserCheck,
  RefreshCw,
  AlertCircle,
  Sparkles,
  Users,
} from "lucide-react";

type DriverTab = "publish" | "trips" | "vehicles" | "profile";

function DriverDashboardContent() {
  const [profile, setProfile] = useState<DriverPrivateProfile | null>(null);
  const [vehicles, setVehicles] = useState<VehicleOwner[]>([]);
  const [trips, setTrips] = useState<DriverTripDetail[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);
  const [busyTripId, setBusyTripId] = useState<string | null>(null);
  const [selectedTab, setSelectedTab] = useState<DriverTab | null>(null);

  const tripActionLockRef = useRef(false);

  const loadDriverWorkspace = useCallback(async () => {
    setRefreshing(true);
    setGlobalError(null);
    try {
      const [locs, profRes, vehRes, tripsRes] = await Promise.all([
        api.getLocations(),
        api.getMyDriverProfile().catch((err: unknown) => {
          if (err instanceof ApiError && err.status === 404) return null;
          throw err;
        }),
        api.listMyVehicles(),
        api.listDriverTrips({ limit: 50 }),
      ]);
      setLocations(locs);
      setProfile(profRes);
      setVehicles(vehRes);
      setTrips(tripsRes);
    } catch (err) {
      setGlobalError(
        err instanceof ApiError
          ? err.message
          : "Unable to load driver workspace data."
      );
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getLocations(),
      api.getMyDriverProfile().catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }),
      api.listMyVehicles(),
      api.listDriverTrips({ limit: 50 }),
    ])
      .then(([locs, profRes, vehRes, tripsRes]) => {
        if (!active) return;
        setLocations(locs);
        setProfile(profRes);
        setVehicles(vehRes);
        setTrips(tripsRes);
        setGlobalError(null);
      })
      .catch((err) => {
        if (!active) return;
        setGlobalError(
          err instanceof ApiError
            ? err.message
            : "Unable to load driver workspace data."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const eligibleVehiclesCount = useMemo(
    () => vehicles.filter((v) => v.is_eligible_for_trips).length,
    [vehicles]
  );

  const activeTab: DriverTab = useMemo(() => {
    if (selectedTab) return selectedTab;
    if (!profile) return "profile";
    if (profile.can_publish_rides && eligibleVehiclesCount > 0) {
      return trips.length > 0 ? "trips" : "publish";
    }
    if (vehicles.length === 0) return "vehicles";
    return "profile";
  }, [selectedTab, profile, eligibleVehiclesCount, vehicles.length, trips.length]);

  const handleCreateProfile = async (payload: {
    license_number: string;
    license_expiry?: string | null;
    experience_years: number;
    home_city: string;
    bio?: string | null;
  }) => {
    const created = await api.createDriverProfile(payload);
    setProfile(created);
  };

  const handleUpdateProfile = async (payload: {
    license_number?: string;
    license_expiry?: string | null;
    experience_years?: number;
    home_city?: string;
    bio?: string | null;
    status?: "active" | "inactive" | "offline";
    resubmit_for_review?: boolean;
  }) => {
    const updated = await api.updateMyDriverProfile(payload);
    setProfile(updated);
  };

  const handleRegisterVehicle = async (payload: VehicleCreate) => {
    await api.registerVehicle(payload);
    await loadDriverWorkspace();
  };

  const handleUpdateVehicle = async (
    vehicleId: string,
    payload: VehicleUpdate
  ) => {
    await api.updateMyVehicle(vehicleId, payload);
    await loadDriverWorkspace();
  };

  const handlePublishTrip = async (payload: DriverTripPublishCreate) => {
    const created = await api.publishDriverTrip(payload);
    setTrips((prev) => [created, ...prev]);
    setSelectedTab("trips");
  };

  const handleStartTrip = async (tripId: string) => {
    if (tripActionLockRef.current) return;
    tripActionLockRef.current = true;
    setBusyTripId(tripId);
    setGlobalError(null);
    try {
      const updated = await api.startDriverTrip(tripId);
      setTrips((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (err) {
      setGlobalError(
        err instanceof ApiError ? err.message : "Could not start trip."
      );
    } finally {
      tripActionLockRef.current = false;
      setBusyTripId(null);
    }
  };

  const handleCompleteTrip = async (tripId: string) => {
    if (tripActionLockRef.current) return;
    tripActionLockRef.current = true;
    setBusyTripId(tripId);
    setGlobalError(null);
    try {
      const updated = await api.completeDriverTrip(tripId);
      setTrips((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      await loadDriverWorkspace();
    } catch (err) {
      setGlobalError(
        err instanceof ApiError ? err.message : "Could not complete trip."
      );
    } finally {
      tripActionLockRef.current = false;
      setBusyTripId(null);
    }
  };

  const handleCancelTrip = async (tripId: string, reason: string) => {
    if (tripActionLockRef.current) return;
    tripActionLockRef.current = true;
    setBusyTripId(tripId);
    setGlobalError(null);
    try {
      const updated = await api.cancelDriverTrip(tripId, { reason });
      setTrips((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (err) {
      setGlobalError(
        err instanceof ApiError ? err.message : "Could not cancel trip."
      );
    } finally {
      tripActionLockRef.current = false;
      setBusyTripId(null);
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-6 text-[#111312]">
      <Header
        title="Driver Fleet & Ride Publishing"
        subtitle="Onboard your driver credentials, register verified vehicles, publish shared corridors, and manage upcoming trips."
        actionButton={
          <button
            type="button"
            onClick={() => void loadDriverWorkspace()}
            disabled={refreshing || loading}
            className="btn-secondary px-4 py-2 text-xs flex items-center gap-1.5"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${
                refreshing || loading ? "animate-spin" : ""
              }`}
            />
            Refresh Status
          </button>
        }
      />

      {globalError && (
        <div
          role="alert"
          className="rounded-2xl bg-red-50 border border-red-200 p-4 text-xs font-semibold text-red-700 flex items-center justify-between gap-2"
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            {globalError}
          </span>
          <button
            type="button"
            onClick={() => void loadDriverWorkspace()}
            className="underline font-bold"
          >
            Retry
          </button>
        </div>
      )}

      {/* Status Telemetry Strip */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="surface-card p-4 flex items-center justify-between">
          <div>
            <span className="text-xs font-medium text-[#6E7571] block">
              Driver Approval Status
            </span>
            <p className="text-sm font-semibold text-[#111312] mt-0.5 capitalize">
              {profile ? profile.approval_state : "Not Onboarded"}
            </p>
          </div>
          {profile && <StatusPill status={profile.approval_state} />}
        </div>

        <div className="surface-card p-4 flex items-center justify-between">
          <div>
            <span className="text-xs font-medium text-[#6E7571] block">
              Verified Active Vehicles
            </span>
            <p className="text-sm font-semibold text-[#111312] mt-0.5">
              {eligibleVehiclesCount} of {vehicles.length} eligible
            </p>
          </div>
          <Car className="h-5 w-5 text-[#14533C]" />
        </div>

        <div className="surface-card p-4 flex items-center justify-between">
          <div>
            <span className="text-xs font-medium text-[#6E7571] block">
              Published Trips
            </span>
            <p className="text-sm font-semibold text-[#111312] mt-0.5">
              {trips.length} recorded
            </p>
          </div>
          <Route className="h-5 w-5 text-[#14533C]" />
        </div>
      </section>

      {/* Navigation Tabs */}
      <div
        role="tablist"
        aria-label="Driver dashboard sections"
        className="flex flex-wrap items-center gap-2 border-b border-[#E2E4E0] pb-3"
      >
        {[
          { key: "publish" as const, label: "Publish Shared Ride", icon: PlusCircle },
          { key: "trips" as const, label: `My Published Rides (${trips.length})`, icon: Route },
          { key: "vehicles" as const, label: `Vehicles Fleet (${vehicles.length})`, icon: Car },
          { key: "profile" as const, label: "Driver Profile & Status", icon: UserCheck },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setSelectedTab(tab.key)}
              className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-colors ${
                active
                  ? "bg-[#14533C] text-white"
                  : "bg-white text-[#4B524E] border border-[#E2E4E0] hover:bg-[#EFEFED] hover:text-[#111312]"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* Tab Body */}
      {loading ? (
        <div className="surface-card p-10 text-center text-xs text-[#6E7571] animate-pulse">
          Loading driver profile, fleet, and published rides...
        </div>
      ) : activeTab === "profile" ? (
        <DriverProfilePanel
          key={profile ? `${profile.id}:${profile.updated_at}` : "new"}
          profile={profile}
          onCreateProfile={handleCreateProfile}
          onUpdateProfile={handleUpdateProfile}
        />
      ) : activeTab === "vehicles" ? (
        <VehicleFleetPanel
          hasDriverProfile={Boolean(profile)}
          vehicles={vehicles}
          onRegisterVehicle={handleRegisterVehicle}
          onUpdateVehicle={handleUpdateVehicle}
        />
      ) : activeTab === "publish" ? (
        <PublishTripPanel
          key={vehicles
            .filter((v) => v.is_eligible_for_trips)
            .map((v) => `${v.id}:${v.passenger_seat_capacity}:${v.luggage_capacity}:${v.wheelchair_accessible}`)
            .join(",")}
          profile={profile}
          vehicles={vehicles}
          locations={locations}
          onPublishTrip={handlePublishTrip}
          renderRouteMap={({ stops, distanceKm, durationMin }) => (
            <SchematicRouteMap
              stops={stops}
              distanceKm={distanceKm}
              durationMin={durationMin}
              compact
            />
          )}
        />
      ) : (
        <DriverTripsPanel
          trips={trips}
          onStartTrip={handleStartTrip}
          onCompleteTrip={handleCompleteTrip}
          onCancelTrip={handleCancelTrip}
          busyTripId={busyTripId}
        />
      )}
    </div>
  );
}

export default function DriverHubPage() {
  const { isAuthenticated } = useAuth();
  const [hubSection, setHubSection] = useState<"showcase" | "workspace" | null>(
    null
  );

  const activeSection =
    hubSection ?? (isAuthenticated ? "showcase" : "showcase");

  return (
    <div className="max-w-6xl mx-auto space-y-6 pb-20 lg:pb-6 text-[#111312]">
      {/* Driver Hub Section Switcher */}
      <div
        role="tablist"
        aria-label="Driver Hub mode"
        className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#E2E4E0] pb-4"
      >
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-[#111312] tracking-tight">
            Driver Hub
          </h1>
          <p className="text-xs sm:text-sm text-[#4B524E] mt-1">
            Explore verified demo drivers with interactive 3D vehicles, or manage your real driver fleet and published corridors.
          </p>
        </div>

        <div className="grid grid-cols-2 sm:flex sm:items-center gap-2 w-full sm:w-auto">
          <button
            type="button"
            role="tab"
            aria-selected={activeSection === "showcase"}
            onClick={() => setHubSection("showcase")}
            className={`inline-flex items-center justify-center gap-1.5 px-3 sm:px-4 py-2.5 sm:py-2 min-h-[42px] rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
              activeSection === "showcase"
                ? "bg-[#14533C] text-white border-[#14533C]"
                : "bg-white text-[#4B524E] border-[#E2E4E0] hover:text-[#111312]"
            }`}
          >
            <Sparkles className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">Demo 3D Fleet</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeSection === "workspace"}
            onClick={() => setHubSection("workspace")}
            className={`inline-flex items-center justify-center gap-1.5 px-3 sm:px-4 py-2.5 sm:py-2 min-h-[42px] rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
              activeSection === "workspace"
                ? "bg-[#14533C] text-white border-[#14533C]"
                : "bg-white text-[#4B524E] border-[#E2E4E0] hover:text-[#111312]"
            }`}
          >
            <Users className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">My Workspace</span>
          </button>
        </div>
      </div>

      {activeSection === "showcase" ? (
        <DemoDriverDirectoryPanel />
      ) : (
        <AuthGuard
          title="Sign In for My Driver Workspace"
          description="Driver onboarding, fleet registration, and ride publishing are strictly scoped to your verified account."
        >
          <DriverDashboardContent />
        </AuthGuard>
      )}
    </div>
  );
}
