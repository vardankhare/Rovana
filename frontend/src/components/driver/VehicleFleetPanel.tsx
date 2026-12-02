"use client";

import React, { useState } from "react";
import {
  VehicleCategory,
  VehicleCreate,
  VehicleOwner,
  VehicleStatus,
  VehicleUpdate,
} from "@/types";
import { ApiError } from "@/services/api";
import { validateVehicleForm } from "@/utils/normalizedUtils";
import { StatusPill } from "@/components/StatusPill";
import {
  Car,
  AlertCircle,
  CheckCircle2,
  Accessibility,
  Edit3,
  PlusCircle,
} from "lucide-react";

interface VehicleFleetPanelProps {
  hasDriverProfile: boolean;
  vehicles: VehicleOwner[];
  onRegisterVehicle: (payload: VehicleCreate) => Promise<void>;
  onUpdateVehicle: (vehicleId: string, payload: VehicleUpdate) => Promise<void>;
}

export const VehicleFleetPanel: React.FC<VehicleFleetPanelProps> = ({
  hasDriverProfile,
  vehicles,
  onRegisterVehicle,
  onUpdateVehicle,
}) => {
  const [editingVehicleId, setEditingVehicleId] = useState<string | null>(null);
  const [category, setCategory] = useState<VehicleCategory>("Sedan");
  const [makeModel, setMakeModel] = useState("");
  const [plateNumber, setPlateNumber] = useState("");
  const [color, setColor] = useState("");
  const [fuelType, setFuelType] = useState("Petrol");
  const [totalSeatCapacity, setTotalSeatCapacity] = useState(5);
  const [passengerSeatCapacity, setPassengerSeatCapacity] = useState(4);
  const [luggageCapacity, setLuggageCapacity] = useState(2);
  const [wheelchairAccessible, setWheelchairAccessible] = useState(false);
  const [vehicleStatus, setVehicleStatus] = useState<VehicleStatus>("active");

  const [isSaving, setIsSaving] = useState(false);
  const [validationErrors, setValidationErrors] = useState<string[]>([]);
  const [apiError, setApiError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const resetForm = () => {
    setEditingVehicleId(null);
    setCategory("Sedan");
    setMakeModel("");
    setPlateNumber("");
    setColor("");
    setFuelType("Petrol");
    setTotalSeatCapacity(5);
    setPassengerSeatCapacity(4);
    setLuggageCapacity(2);
    setWheelchairAccessible(false);
    setVehicleStatus("active");
    setValidationErrors([]);
  };

  const startEdit = (v: VehicleOwner) => {
    setEditingVehicleId(v.id);
    setCategory((v.category as VehicleCategory) || "Sedan");
    setMakeModel(v.make_model);
    setPlateNumber(v.plate_number);
    setColor(v.color || "");
    setFuelType(v.fuel_type);
    setTotalSeatCapacity(v.total_seat_capacity);
    setPassengerSeatCapacity(v.passenger_seat_capacity);
    setLuggageCapacity(v.luggage_capacity);
    setWheelchairAccessible(v.wheelchair_accessible);
    setVehicleStatus((v.status as VehicleStatus) || "active");
    setValidationErrors([]);
    setApiError(null);
    setSuccessMsg(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSaving || !hasDriverProfile) return;

    setApiError(null);
    setSuccessMsg(null);

    const check = validateVehicleForm({
      category,
      makeModel,
      plateNumber,
      fuelType,
      totalSeatCapacity,
      passengerSeatCapacity,
      luggageCapacity,
    });
    if (!check.valid) {
      setValidationErrors(check.errors);
      return;
    }

    setValidationErrors([]);
    setIsSaving(true);
    try {
      if (editingVehicleId) {
        await onUpdateVehicle(editingVehicleId, {
          category,
          make_model: makeModel.trim(),
          plate_number: check.normalizedPlate,
          color: color.trim() || null,
          fuel_type: fuelType.trim(),
          total_seat_capacity: totalSeatCapacity,
          passenger_seat_capacity: passengerSeatCapacity,
          luggage_capacity: luggageCapacity,
          wheelchair_accessible: wheelchairAccessible,
          status: vehicleStatus,
        });
        setSuccessMsg("Vehicle details updated.");
        resetForm();
      } else {
        await onRegisterVehicle({
          category,
          make_model: makeModel.trim(),
          plate_number: check.normalizedPlate,
          color: color.trim() || null,
          fuel_type: fuelType.trim(),
          total_seat_capacity: totalSeatCapacity,
          passenger_seat_capacity: passengerSeatCapacity,
          luggage_capacity: luggageCapacity,
          wheelchair_accessible: wheelchairAccessible,
        });
        setSuccessMsg(
          "Vehicle registered cleanly! Awaiting manual administrator verification."
        );
        resetForm();
      }
    } catch (err) {
      setApiError(
        err instanceof ApiError
          ? err.message
          : "Unable to save vehicle record."
      );
    } finally {
      setIsSaving(false);
    }
  };

  if (!hasDriverProfile) {
    return (
      <div className="surface-card p-8 text-center space-y-2 text-[#111312]">
        <Car className="h-8 w-8 text-[#14533C] mx-auto" />
        <h2 className="text-base font-semibold text-[#111312]">
          Complete Driver Onboarding First
        </h2>
        <p className="text-xs text-[#6E7571] max-w-md mx-auto">
          Create your driver profile under the Driver Profile tab before
          registering vehicles for verification.
        </p>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 text-[#111312]">
      {/* Register / Update Vehicle Form */}
      <form
        onSubmit={(e) => void handleSubmit(e)}
        noValidate
        className="lg:col-span-5 surface-card p-6 space-y-4 h-fit"
      >
        <div className="flex items-center justify-between border-b border-[#E2E4E0] pb-3">
          <div>
            <h2 className="text-base font-semibold text-[#111312] flex items-center gap-1.5">
              <PlusCircle className="h-4 w-4 text-[#14533C]" />
              {editingVehicleId ? "Edit Vehicle" : "Register Vehicle"}
            </h2>
            <p className="text-xs text-[#6E7571]">
              Structural edits reset verification to pending review.
            </p>
          </div>
          {editingVehicleId && (
            <button
              type="button"
              onClick={resetForm}
              className="text-xs font-semibold text-[#14533C] underline"
            >
              Cancel Edit
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label
              htmlFor="veh-category"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Category *
            </label>
            <select
              id="veh-category"
              value={category}
              onChange={(e) => setCategory(e.target.value as VehicleCategory)}
              className="input-editorial p-2.5 text-xs font-medium"
            >
              <option value="Mini">Mini</option>
              <option value="Sedan">Sedan</option>
              <option value="SUV">SUV</option>
              <option value="EV">EV</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="veh-fuel"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Fuel Type *
            </label>
            <input
              id="veh-fuel"
              type="text"
              value={fuelType}
              onChange={(e) => setFuelType(e.target.value)}
              placeholder="Petrol / EV / CNG"
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          <div className="sm:col-span-2">
            <label
              htmlFor="veh-make-model"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Make &amp; Model *
            </label>
            <input
              id="veh-make-model"
              type="text"
              value={makeModel}
              onChange={(e) => setMakeModel(e.target.value)}
              placeholder="e.g. Tata Nexon EV Max"
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="veh-plate"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Plate Number *
            </label>
            <input
              id="veh-plate"
              type="text"
              value={plateNumber}
              onChange={(e) => setPlateNumber(e.target.value)}
              placeholder="MH01AB1234"
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="veh-color"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Color
            </label>
            <input
              id="veh-color"
              type="text"
              value={color}
              onChange={(e) => setColor(e.target.value)}
              placeholder="Graphite White"
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="veh-total-seats"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Total Seats (incl. driver)
            </label>
            <input
              id="veh-total-seats"
              type="number"
              min={2}
              max={9}
              value={totalSeatCapacity}
              onChange={(e) => setTotalSeatCapacity(Number(e.target.value) || 2)}
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="veh-pax-seats"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Bookable Passenger Seats
            </label>
            <input
              id="veh-pax-seats"
              type="number"
              min={1}
              max={8}
              value={passengerSeatCapacity}
              onChange={(e) => setPassengerSeatCapacity(Number(e.target.value) || 1)}
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          <div>
            <label
              htmlFor="veh-luggage"
              className="block text-xs font-semibold text-[#111312] mb-1"
            >
              Luggage Capacity (Units)
            </label>
            <input
              id="veh-luggage"
              type="number"
              min={0}
              max={10}
              value={luggageCapacity}
              onChange={(e) => setLuggageCapacity(Number(e.target.value) || 0)}
              className="input-editorial p-2.5 text-xs font-medium"
            />
          </div>

          {editingVehicleId && (
            <div>
              <label
                htmlFor="veh-status"
                className="block text-xs font-semibold text-[#111312] mb-1"
              >
                Operational Status
              </label>
              <select
                id="veh-status"
                value={vehicleStatus}
                onChange={(e) => setVehicleStatus(e.target.value as VehicleStatus)}
                className="input-editorial p-2.5 text-xs font-medium"
              >
                <option value="active">Active</option>
                <option value="maintenance">Maintenance</option>
                <option value="inactive">Inactive</option>
                <option value="retired">Retired</option>
              </select>
            </div>
          )}
        </div>

        <label className="flex items-center gap-2 text-xs font-medium text-[#111312] cursor-pointer">
          <input
            type="checkbox"
            checked={wheelchairAccessible}
            onChange={(e) => setWheelchairAccessible(e.target.checked)}
            className="h-4 w-4 rounded accent-[#14533C]"
          />
          <Accessibility className="h-4 w-4 text-[#14533C]" />
          Wheelchair accessible / step-free boarding
        </label>

        {validationErrors.length > 0 && (
          <div
            role="alert"
            className="rounded-lg bg-[#FDF6EC] border border-[#9A5B13]/25 p-3 text-xs text-[#9A5B13] space-y-1"
          >
            {validationErrors.map((err) => (
              <p key={err} className="font-medium">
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

        <button
          type="submit"
          disabled={isSaving}
          className="w-full btn-primary py-2.5 text-xs disabled:opacity-60"
        >
          {isSaving
            ? "Saving..."
            : editingVehicleId
            ? "Save Vehicle Changes"
            : "Register Vehicle"}
        </button>
      </form>

      {/* Registered Vehicles List */}
      <div className="lg:col-span-7 space-y-4">
        {vehicles.length === 0 ? (
          <div className="surface-card p-8 text-center space-y-2">
            <Car className="h-8 w-8 text-[#14533C] mx-auto" />
            <h3 className="text-sm font-semibold text-[#111312]">
              No vehicles registered yet
            </h3>
            <p className="text-xs text-[#6E7571]">
              Register your vehicle on the left so an administrator can verify
              capacity and safety details.
            </p>
          </div>
        ) : (
          vehicles.map((veh) => (
            <article
              key={veh.id}
              className="surface-card p-5 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-[#111312]">
                      {veh.make_model} ({veh.category})
                    </h3>
                    <StatusPill status={veh.verification_status} prefix="Review" />
                    <StatusPill status={veh.status} />
                  </div>
                  <p className="text-xs font-mono font-medium text-[#4B524E] mt-0.5">
                    Plate: {veh.plate_number} &middot; {veh.fuel_type}
                    {veh.color ? ` · ${veh.color}` : ""}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => startEdit(veh)}
                  className="btn-secondary px-3 py-1.5 text-xs flex items-center gap-1"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  Edit
                </button>
              </div>

              <div className="flex flex-wrap gap-2 text-xs text-[#4B524E]">
                <span className="px-2.5 py-1 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] font-medium">
                  {veh.passenger_seat_capacity} passenger / {veh.total_seat_capacity} total seats
                </span>
                <span className="px-2.5 py-1 rounded-md bg-[#F7F7F5] border border-[#E2E4E0] font-medium">
                  {veh.luggage_capacity} luggage units
                </span>
                {veh.wheelchair_accessible && (
                  <span className="px-2.5 py-1 rounded-md bg-[#ECF3F0] text-[#14533C] border border-[#14533C]/25 font-medium">
                    Wheelchair Accessible
                  </span>
                )}
              </div>

              {veh.review_notes && (
                <p className="text-xs text-[#4B524E] bg-[#F7F7F5] p-2.5 rounded-lg border border-[#E2E4E0]">
                  <strong>Admin Review Note:</strong> {veh.review_notes}
                </p>
              )}

              <p className="text-xs font-medium text-[#6E7571]">
                {veh.is_eligible_for_trips
                  ? "Eligible to publish rides and receive bookings."
                  : "Not eligible for ride publishing until active and verified by an administrator."}
              </p>
            </article>
          ))
        )}
      </div>
    </div>
  );
};
