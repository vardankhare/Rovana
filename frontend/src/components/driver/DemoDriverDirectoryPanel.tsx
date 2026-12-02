"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Car,
  CheckCircle2,
  Compass,
  Filter,
  Fuel,
  Languages,
  Mail,
  MapPin,
  Phone,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Star,
  User,
  Users,
} from "lucide-react";
import { api } from "@/services/api";
import {
  DemoDriversShowcaseResponse,
  DemoShowcaseDriver,
} from "@/types";
import { StatusPill } from "@/components/StatusPill";
import { VehiclePhoto } from "@/components/VehiclePhoto";
import { Vehicle3DViewer } from "@/components/driver/Vehicle3DViewer";

type DetailTabKey = "3d" | "profile" | "vehicle";

const AVAILABILITY_FILTERS = [
  { key: "all", label: "All Statuses" },
  { key: "available", label: "Available" },
  { key: "on_trip", label: "On Trip" },
  { key: "offline", label: "Offline" },
] as const;

const CATEGORY_FILTERS = [
  { key: "all", label: "All Vehicles" },
  { key: "Sedan", label: "Sedan" },
  { key: "SUV", label: "SUV" },
  { key: "Hatchback", label: "Hatchback" },
] as const;

export const DemoDriverDirectoryPanel: React.FC = () => {
  const [payload, setPayload] = useState<DemoDriversShowcaseResponse | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState<string>("");
  const [availabilityFilter, setAvailabilityFilter] = useState<string>("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [selectedDriverId, setSelectedDriverId] = useState<string>("DEMO-DRV-01");
  const [detailTab, setDetailTab] = useState<DetailTabKey>("3d");
  const inspectorRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    api
      .getDemoDrivers()
      .then((res) => {
        if (!active) return;
        setPayload(res);
        if (res.drivers.length > 0) {
          setSelectedDriverId(res.drivers[0].id);
        }
      })
      .catch((err) => {
        if (!active) return;
        setErrorMsg(
          err instanceof Error
            ? err.message
            : "Unable to load demo drivers and 3D fleet showcase."
        );
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const filteredDrivers = useMemo<DemoShowcaseDriver[]>(() => {
    const all = payload?.drivers ?? [];
    const q = searchQuery.trim().toLowerCase();
    return all.filter((d) => {
      if (
        availabilityFilter !== "all" &&
        d.availability_status !== availabilityFilter
      ) {
        return false;
      }
      if (categoryFilter !== "all" && d.vehicle.category !== categoryFilter) {
        return false;
      }
      if (q) {
        const hay = [
          d.id,
          d.full_name,
          d.city,
          d.operating_area,
          d.languages.join(" "),
          d.vehicle.make_model,
          d.vehicle.registration_number,
          d.vehicle.category,
          d.vehicle.fuel_type,
          d.vehicle.color,
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [payload?.drivers, searchQuery, availabilityFilter, categoryFilter]);

  const selectedDriver = useMemo<DemoShowcaseDriver | null>(() => {
    const all = payload?.drivers ?? [];
    if (filteredDrivers.length > 0) {
      return (
        filteredDrivers.find((d) => d.id === selectedDriverId) ??
        filteredDrivers[0]
      );
    }
    return all.find((d) => d.id === selectedDriverId) ?? all[0] ?? null;
  }, [filteredDrivers, payload?.drivers, selectedDriverId]);

  const handleSelectDriver = (driverId: string, preferredTab?: DetailTabKey) => {
    setSelectedDriverId(driverId);
    if (preferredTab) {
      setDetailTab(preferredTab);
    }
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      window.setTimeout(() => {
        inspectorRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 60);
    }
  };

  if (isLoading) {
    return (
      <div className="surface-card p-10 text-center space-y-2 text-[#4B524E]">
        <RefreshCw className="h-5 w-5 animate-spin mx-auto text-[#14533C]" />
        <p className="text-xs font-medium">
          Loading demo driver profiles and 3D fleet showcase...
        </p>
      </div>
    );
  }

  if (errorMsg || !payload) {
    return (
      <div
        role="alert"
        className="surface-card p-6 border-[#F6C8C4] bg-[#FEF3F2] text-[#B42318] text-xs flex items-center gap-2.5"
      >
        <AlertCircle className="h-4 w-4 shrink-0" />
        <span>{errorMsg || "Demo fleet data is unavailable."}</span>
      </div>
    );
  }

  return (
    <div className="space-y-6 text-[#111312]">
      {/* Isolated Demo Notice */}
      <div className="rounded-xl border border-[#F0D6B3] bg-[#FDF6EC] px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
        <div className="flex items-start sm:items-center gap-2.5">
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#9A5B13] text-white text-[11px] font-bold shrink-0">
            <Sparkles className="h-3 w-3" />
            DEMO FLEET
          </span>
          <span className="text-[#111312] font-medium">
            {payload.demo_notice}
          </span>
        </div>
        <span className="text-[11px] font-semibold text-[#4B524E] shrink-0">
          Showing {filteredDrivers.length} of {payload.total_count} demo drivers
        </span>
      </div>

      {/* Search & Filter Toolbar */}
      <section
        aria-label="Filter demo drivers and vehicles"
        className="surface-card p-4 space-y-3"
      >
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-3 items-center">
          <div className="lg:col-span-5 relative">
            <Search className="h-4 w-4 text-[#6E7571] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search name, city, corridor, language, vehicle, or DEMO plate..."
              aria-label="Search demo drivers and vehicles"
              className="input-editorial pl-9 pr-3 py-2 text-xs font-medium"
            />
          </div>

          <div className="lg:col-span-4 flex items-center gap-1.5 overflow-x-auto pb-1 sm:pb-0 sm:flex-wrap max-w-full">
            <span className="text-[11px] font-semibold text-[#6E7571] inline-flex items-center gap-1 mr-1 shrink-0">
              <Filter className="h-3 w-3" /> Status:
            </span>
            {AVAILABILITY_FILTERS.map((f) => (
              <button
                key={f.key}
                type="button"
                onClick={() => setAvailabilityFilter(f.key)}
                className={`px-2.5 py-1.5 sm:py-1 min-h-[34px] sm:min-h-0 rounded-md text-[11px] font-semibold border transition-colors shrink-0 cursor-pointer ${
                  availabilityFilter === f.key
                    ? "bg-[#14533C] text-white border-[#14533C]"
                    : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:text-[#111312]"
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="lg:col-span-3 flex items-center gap-2 justify-between sm:justify-start lg:justify-end">
            <label
              htmlFor="demo-vehicle-category-filter"
              className="text-[11px] font-semibold text-[#6E7571] shrink-0"
            >
              Type:
            </label>
            <select
              id="demo-vehicle-category-filter"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="input-editorial px-2.5 py-1.5 text-xs font-semibold flex-1 sm:flex-none sm:max-w-[160px]"
            >
              {CATEGORY_FILTERS.map((c) => (
                <option key={c.key} value={c.key}>
                  {c.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>

      {/* Main Split: Mobile Swipe Carousel + Vertical Desktop Directory -> Rich 3D Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 lg:gap-6 items-start">
        {/* Driver Directory Listing */}
        <div className="lg:col-span-5 space-y-2.5 min-w-0">
          {filteredDrivers.length > 1 && (
            <p className="lg:hidden text-[11px] font-medium text-[#6E7571] px-0.5">
              Swipe cards to switch drivers · Tap Inspect to jump to 3D viewer
            </p>
          )}
          <div className="flex flex-row overflow-x-auto snap-x snap-mandatory gap-3 pb-2 -mx-1 px-1 lg:mx-0 lg:px-0 lg:pb-0 lg:block lg:space-y-3 lg:overflow-visible">
          {filteredDrivers.length === 0 ? (
            <div className="surface-card p-6 text-center space-y-3 text-xs w-full">
              <p className="font-semibold text-[#111312]">
                No demo drivers match your current search or filter.
              </p>
              <button
                type="button"
                onClick={() => {
                  setSearchQuery("");
                  setAvailabilityFilter("all");
                  setCategoryFilter("all");
                }}
                className="btn-secondary px-3.5 py-1.5 text-xs"
              >
                Clear Filters
              </button>
            </div>
          ) : (
            filteredDrivers.map((drv) => {
              const selected = selectedDriver?.id === drv.id;
              return (
                <article
                  key={drv.id}
                  className={`surface-card p-4 space-y-3 transition-colors w-[84vw] max-w-[320px] shrink-0 snap-start lg:w-full lg:max-w-none ${
                    selected
                      ? "border-[#14533C] ring-1 ring-[#14533C]/30 bg-[#F7F7F5]"
                      : "hover:border-[#C7CBC4]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className="h-10 w-10 rounded-full bg-[#14533C] text-white font-bold text-xs flex items-center justify-center shrink-0">
                        {drv.initials}
                      </div>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <h3 className="text-sm font-bold text-[#111312] truncate">
                            {drv.full_name}
                          </h3>
                          <span className="font-mono text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#EFEFED] border border-[#E2E4E0] text-[#4B524E]">
                            {drv.id}
                          </span>
                        </div>
                        <p className="text-[11px] text-[#4B524E] truncate">
                          {drv.city} · {drv.operating_area}
                        </p>
                      </div>
                    </div>

                    <StatusPill status={drv.availability_status} />
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-[11px] text-center">
                    <div className="rounded-lg bg-white border border-[#E2E4E0] px-2 py-1.5">
                      <span className="text-[#6E7571] block">Rating</span>
                      <span className="font-bold text-[#111312]">
                        {drv.rating.toFixed(2)} ★
                      </span>
                    </div>
                    <div className="rounded-lg bg-white border border-[#E2E4E0] px-2 py-1.5">
                      <span className="text-[#6E7571] block">Trips</span>
                      <span className="font-bold text-[#111312]">
                        {drv.total_trips.toLocaleString()}
                      </span>
                    </div>
                    <div className="rounded-lg bg-white border border-[#E2E4E0] px-2 py-1.5">
                      <span className="text-[#6E7571] block">Exp.</span>
                      <span className="font-bold text-[#111312]">
                        {drv.experience_years} yrs
                      </span>
                    </div>
                  </div>

                  <div className="rounded-lg bg-white border border-[#E2E4E0] px-3 py-2 text-xs flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="font-semibold text-[#111312] truncate">
                        {drv.vehicle.year} {drv.vehicle.make_model}
                      </p>
                      <p className="text-[11px] text-[#4B524E] truncate">
                        {drv.vehicle.category} · {drv.vehicle.fuel_type} ·{" "}
                        <span className="font-mono">{drv.vehicle.registration_number}</span>
                      </p>
                    </div>
                    <span
                      aria-hidden="true"
                      className="h-4 w-4 rounded-full border border-[#C7CBC4] shrink-0"
                      style={{ backgroundColor: drv.vehicle.paint_hex }}
                      title={drv.vehicle.color}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                    <button
                      type="button"
                      onClick={() => handleSelectDriver(drv.id, "3d")}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                        selected
                          ? "bg-[#14533C] text-white"
                          : "btn-secondary"
                      }`}
                    >
                      Inspect 3D Vehicle
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSelectDriver(drv.id, "profile")}
                      className="text-xs font-semibold text-[#14533C] hover:underline cursor-pointer"
                    >
                      View Driver Profile
                    </button>
                  </div>
                </article>
              );
            })
          )}
          </div>
        </div>

        {/* Selected Driver Profile + Detailed Vehicle + Interactive 3D Car Viewer */}
        {selectedDriver && (
          <div
            ref={inspectorRef}
            className="lg:col-span-7 space-y-5 min-w-0 scroll-mt-20"
          >
            {/* Driver Header Card + View Tabs */}
            <section className="surface-card p-3.5 sm:p-5 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3 border-b border-[#E2E4E0] pb-4">
                <div className="flex items-start gap-3 min-w-0">
                  <div className="h-11 w-11 sm:h-12 sm:w-12 rounded-full bg-[#14533C] text-white font-bold text-sm flex items-center justify-center shrink-0">
                    {selectedDriver.initials}
                  </div>
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-base sm:text-lg font-bold text-[#111312]">
                        {selectedDriver.full_name}
                      </h2>
                      <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded bg-[#EFEFED] border border-[#E2E4E0]">
                        {selectedDriver.id}
                      </span>
                      <StatusPill status={selectedDriver.availability_status} />
                    </div>
                    <p className="text-xs text-[#4B524E] flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span className="inline-flex items-center gap-1 font-semibold text-[#14533C]">
                        <Star className="h-3.5 w-3.5" />
                        {selectedDriver.rating_label}
                      </span>
                      <span>{selectedDriver.total_trips.toLocaleString()} demo trips</span>
                      <span>{selectedDriver.experience_years} years experience</span>
                    </p>
                  </div>
                </div>

                <span className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1 rounded-md bg-[#ECF3F0] text-[#14533C] border border-[#B7D2C6] self-start shrink-0">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  {selectedDriver.verification_label}
                </span>
              </div>

              {/* Inspector Sub-Tabs */}
              <div
                role="tablist"
                aria-label="Selected demo driver detail tabs"
                className="flex items-center gap-2 overflow-x-auto pb-1 sm:pb-0 sm:flex-wrap max-w-full"
              >
                {[
                  { key: "3d" as const, label: "Interactive 3D Vehicle", icon: Compass },
                  { key: "profile" as const, label: "Driver Profile & Safety", icon: User },
                  { key: "vehicle" as const, label: "Vehicle Specs & Photo", icon: Car },
                ].map((tab) => {
                  const Icon = tab.icon;
                  const isActive = detailTab === tab.key;
                  return (
                    <button
                      key={tab.key}
                      type="button"
                      role="tab"
                      aria-selected={isActive}
                      onClick={() => setDetailTab(tab.key)}
                      className={`inline-flex items-center gap-1.5 px-3 sm:px-3.5 py-2 min-h-[40px] rounded-lg text-xs font-semibold border transition-colors shrink-0 cursor-pointer ${
                        isActive
                          ? "bg-[#14533C] text-white border-[#14533C]"
                          : "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0] hover:text-[#111312]"
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5 shrink-0" />
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              {/* TAB 1: INTERACTIVE 3D VEHICLE VIEW */}
              {detailTab === "3d" && (
                <div className="space-y-4">
                  <Vehicle3DViewer
                    key={selectedDriver.vehicle.id}
                    modelUrl={selectedDriver.vehicle.model_3d_url}
                    externalEmbed={selectedDriver.vehicle.external_3d_embed}
                    fallbackImageUrl={selectedDriver.vehicle.image_url}
                    modelName={`${selectedDriver.vehicle.year} ${selectedDriver.vehicle.make_model}`}
                    category={selectedDriver.vehicle.category}
                    paintHex={selectedDriver.vehicle.paint_hex}
                    colorName={selectedDriver.vehicle.color}
                  />

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                    <div className="surface-subtle p-2.5">
                      <span className="text-[11px] text-[#6E7571] block">Demo Reg.</span>
                      <span className="font-mono font-bold text-[#111312]">
                        {selectedDriver.vehicle.registration_number}
                      </span>
                    </div>
                    <div className="surface-subtle p-2.5">
                      <span className="text-[11px] text-[#6E7571] block">Category</span>
                      <span className="font-bold text-[#111312]">
                        {selectedDriver.vehicle.category} · {selectedDriver.vehicle.year}
                      </span>
                    </div>
                    <div className="surface-subtle p-2.5">
                      <span className="text-[11px] text-[#6E7571] block">Fuel Type</span>
                      <span className="font-bold text-[#111312]">
                        {selectedDriver.vehicle.fuel_type}
                      </span>
                    </div>
                    <div className="surface-subtle p-2.5">
                      <span className="text-[11px] text-[#6E7571] block">Seats Avail.</span>
                      <span className="font-bold text-[#14533C]">
                        {selectedDriver.vehicle.available_passenger_seats} / {selectedDriver.vehicle.seating_capacity} Seats
                      </span>
                    </div>
                  </div>
                </div>
              )}

              {/* TAB 2: FULL DRIVER PROFILE & SAFETY */}
              {detailTab === "profile" && (
                <div className="space-y-4 text-xs">
                  <div className="surface-subtle p-4 space-y-2">
                    <span className="font-semibold text-[#14533C] block">
                      Driver Biography (Demo Record)
                    </span>
                    <p className="text-sm text-[#111312] leading-relaxed">
                      {selectedDriver.bio}
                    </p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div className="surface-subtle p-3.5 space-y-2">
                      <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                        <MapPin className="h-3.5 w-3.5 text-[#14533C]" />
                        City &amp; Operating Corridor
                      </p>
                      <p className="text-[#4B524E]">
                        {selectedDriver.city} — {selectedDriver.operating_area}
                      </p>
                    </div>

                    <div className="surface-subtle p-3.5 space-y-2">
                      <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                        <Languages className="h-3.5 w-3.5 text-[#14533C]" />
                        Languages Spoken
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {selectedDriver.languages.map((lang) => (
                          <span
                            key={lang}
                            className="px-2 py-0.5 rounded bg-white border border-[#E2E4E0] font-medium text-[#111312]"
                          >
                            {lang}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="surface-subtle p-3.5 space-y-1.5">
                      <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                        <Phone className="h-3.5 w-3.5 text-[#14533C]" />
                        Fictional Demo Contact
                      </p>
                      <p className="font-mono text-[#4B524E]">
                        {selectedDriver.contact_phone}
                      </p>
                      <p className="font-mono text-[#4B524E] flex items-start gap-1.5 min-w-0">
                        <Mail className="h-3 w-3 shrink-0 mt-0.5" />
                        <span className="break-all">{selectedDriver.contact_email}</span>
                      </p>
                    </div>

                    <div className="surface-subtle p-3.5 space-y-1.5">
                      <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                        <Car className="h-3.5 w-3.5 text-[#14533C]" />
                        Assigned Demo Vehicle
                      </p>
                      <p className="font-semibold text-[#111312]">
                        {selectedDriver.vehicle.year} {selectedDriver.vehicle.make_model}
                      </p>
                      <p className="text-[#4B524E]">
                        {selectedDriver.vehicle.registration_number} · {selectedDriver.vehicle.color}
                      </p>
                    </div>
                  </div>

                  <div className="rounded-lg border border-[#E2E4E0] p-4 space-y-2">
                    <p className="font-semibold text-[#111312] flex items-center gap-1.5">
                      <ShieldCheck className="h-4 w-4 text-[#14533C]" />
                      Safety &amp; Verification Record (Demo Data)
                    </p>
                    <ul className="space-y-1.5">
                      {selectedDriver.safety_info.map((info) => (
                        <li
                          key={info}
                          className="flex items-start gap-2 text-[#4B524E]"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5 text-[#14533C] shrink-0 mt-0.5" />
                          <span>{info}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}

              {/* TAB 3: DETAILED VEHICLE SPECIFICATIONS & PHOTO */}
              {detailTab === "vehicle" && (
                <div className="space-y-4 text-xs">
                  <div className="surface-subtle p-4 flex flex-col sm:flex-row items-center gap-4">
                    <VehiclePhoto
                      src={selectedDriver.vehicle.image_url}
                      modelName={selectedDriver.vehicle.make_model}
                      category={selectedDriver.vehicle.category}
                      size="md"
                    />
                    <div className="space-y-1.5 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-base font-bold text-[#111312]">
                          {selectedDriver.vehicle.year} {selectedDriver.vehicle.make_model}
                        </h3>
                        <StatusPill status={selectedDriver.vehicle.status} />
                      </div>
                      <p className="text-[#4B524E]">
                        Make: <strong>{selectedDriver.vehicle.make}</strong> · Model:{" "}
                        <strong>{selectedDriver.vehicle.model}</strong> · Associated Driver:{" "}
                        <strong>{selectedDriver.full_name}</strong>
                      </p>
                      <p className="font-mono text-[#111312]">
                        Demo Plate: {selectedDriver.vehicle.registration_number} · Color:{" "}
                        {selectedDriver.vehicle.color}
                      </p>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                    <div className="surface-subtle p-3">
                      <span className="text-[11px] text-[#6E7571] flex items-center gap-1">
                        <Fuel className="h-3 w-3" /> Fuel
                      </span>
                      <span className="font-bold text-[#111312] mt-0.5 block">
                        {selectedDriver.vehicle.fuel_type}
                      </span>
                    </div>
                    <div className="surface-subtle p-3">
                      <span className="text-[11px] text-[#6E7571] flex items-center gap-1">
                        <Users className="h-3 w-3" /> Total Seats
                      </span>
                      <span className="font-bold text-[#111312] mt-0.5 block">
                        {selectedDriver.vehicle.seating_capacity} Seats
                      </span>
                    </div>
                    <div className="surface-subtle p-3">
                      <span className="text-[11px] text-[#6E7571] block">
                        Available Seats
                      </span>
                      <span className="font-bold text-[#14533C] mt-0.5 block">
                        {selectedDriver.vehicle.available_passenger_seats} Open
                      </span>
                    </div>
                    <div className="surface-subtle p-3">
                      <span className="text-[11px] text-[#6E7571] block">
                        Luggage Cap.
                      </span>
                      <span className="font-bold text-[#111312] mt-0.5 block">
                        {selectedDriver.vehicle.luggage_capacity} Bags
                      </span>
                    </div>
                  </div>

                  <div className="rounded-lg border border-[#E2E4E0] p-4 space-y-2">
                    <p className="font-semibold text-[#111312]">
                      Vehicle Specifications (Demo Profile)
                    </p>
                    <ul className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {selectedDriver.vehicle.specifications.map((spec) => (
                        <li
                          key={spec}
                          className="flex items-start gap-2 text-[#4B524E]"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5 text-[#14533C] shrink-0 mt-0.5" />
                          <span>{spec}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </section>
          </div>
        )}
      </div>
    </div>
  );
};
