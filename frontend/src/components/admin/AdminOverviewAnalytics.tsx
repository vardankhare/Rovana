"use client";

import React from "react";
import { AdminPlatformAnalytics } from "@/types";
import { formatLocalDateTime } from "@/utils/normalizedUtils";
import {
  Users,
  ShieldCheck,
  Car,
  Compass,
  CheckCircle2,
  XCircle,
  Clock,
  Activity,
  Sparkles,
  IndianRupee,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";

interface AdminOverviewAnalyticsProps {
  analytics: AdminPlatformAnalytics | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

export const AdminOverviewAnalytics: React.FC<AdminOverviewAnalyticsProps> = ({
  analytics,
  loading,
  error,
  onRetry,
}) => {
  if (error) {
    return (
      <div
        role="alert"
        className="surface-card border-[#B42318]/25 bg-[#FEF3F2] p-6 text-xs text-[#B42318] flex flex-col sm:flex-row sm:items-center justify-between gap-4"
      >
        <div>
          <p className="font-semibold text-sm">
            Unable to Load Live Platform Metrics
          </p>
          <p className="mt-0.5">{error}</p>
        </div>
        <button
          type="button"
          onClick={onRetry}
          className="btn-secondary border-[#B42318]/30 text-[#B42318] hover:bg-white px-4 py-2 text-xs self-start sm:self-auto"
        >
          Retry Analytics
        </button>
      </div>
    );
  }

  if (loading || !analytics) {
    return (
      <div className="space-y-4">
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
          {Array.from({ length: 10 }).map((_, idx) => (
            <div
              key={idx}
              className="h-28 rounded-xl bg-[#EFEFED] border border-[#E2E4E0] animate-pulse"
            />
          ))}
        </div>
      </div>
    );
  }

  const metricGroups = [
    {
      title: "Users & Passengers",
      cards: [
        {
          label: "Total Users",
          value: analytics.total_users,
          sub: `${analytics.active_users} active · ${analytics.suspended_users} suspended`,
          icon: Users,
        },
        {
          label: "Passenger Accounts",
          value: analytics.total_passenger_accounts,
          sub: `${analytics.total_driver_accounts} driver role · ${analytics.total_admin_accounts} admin`,
          icon: Users,
        },
      ],
    },
    {
      title: "Drivers & Fleet Verification",
      cards: [
        {
          label: "Driver Profiles",
          value: analytics.total_driver_profiles,
          sub: `${analytics.approved_drivers} approved`,
          icon: ShieldCheck,
        },
        {
          label: "Pending Driver Reviews",
          value: analytics.pending_driver_approvals,
          sub: `${analytics.rejected_or_suspended_drivers} rejected/suspended`,
          icon: Clock,
        },
        {
          label: "Registered Vehicles",
          value: analytics.total_vehicles,
          sub: `${analytics.approved_vehicles} approved · ${analytics.pending_vehicle_verifications} pending`,
          icon: Car,
        },
      ],
    },
    {
      title: "Shared Trips Lifecycle",
      cards: [
        {
          label: "Published Trips",
          value: analytics.total_published_trips,
          sub: `${analytics.upcoming_trips} upcoming · ${analytics.active_trips} active`,
          icon: Compass,
        },
        {
          label: "Completed / Cancelled Trips",
          value: analytics.completed_trips,
          sub: `${analytics.cancelled_trips} cancelled trips`,
          icon: CheckCircle2,
        },
        {
          label: "Live Seat Occupancy",
          value: `${analytics.occupancy_rate_pct}%`,
          sub: `${analytics.total_seats_booked} / ${analytics.total_seats_capacity} offered seats`,
          icon: Activity,
        },
      ],
    },
    {
      title: "Bookings, Offers & Savings",
      cards: [
        {
          label: "Total Bookings",
          value: analytics.total_bookings,
          sub: `${analytics.confirmed_bookings} confirmed · ${analytics.cancelled_bookings} cancelled`,
          icon: Sparkles,
        },
        {
          label: "Match Offers",
          value: analytics.pending_match_offers,
          sub: `pending · ${analytics.expired_match_offers} expired · ${analytics.accepted_match_offers} accepted`,
          icon: XCircle,
        },
        {
          label: "Passenger Savings",
          value: `₹${analytics.total_passenger_savings_inr}`,
          sub: `₹${analytics.total_pooled_fare_inr} pooled volume`,
          icon: IndianRupee,
        },
      ],
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#6E7571]">
        <span>
          Source: Live operational aggregations.
        </span>
        <span className="font-mono text-xs">
          Snapshot: {formatLocalDateTime(analytics.generated_at)}
        </span>
      </div>

      <div className="space-y-5">
        {metricGroups.map((group) => (
          <div key={group.title} className="space-y-2.5">
            <h3 className="text-xs font-semibold text-[#4B524E]">
              {group.title}
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {group.cards.map((card) => {
                const Icon = card.icon;
                return (
                  <div
                    key={card.label}
                    className="surface-card p-5"
                  >
                    <div className="flex items-center justify-between text-[#4B524E] mb-2">
                      <span className="text-xs font-semibold">
                        {card.label}
                      </span>
                      <Icon className="h-4 w-4 text-[#14533C]" />
                    </div>
                    <div className="text-2xl font-semibold text-[#111312]">
                      {card.value}
                    </div>
                    <p className="text-xs text-[#6E7571] mt-1">{card.sub}</p>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="surface-card p-5 space-y-3">
          <div>
            <h3 className="text-sm font-semibold text-[#111312]">
              Trips by Lifecycle State
            </h3>
            <p className="text-xs text-[#6E7571]">
              Live count of all normalized trips ({analytics.total_published_trips} total)
            </p>
          </div>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analytics.trips_by_status}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="#E2E4E0"
                />
                <XAxis
                  dataKey="status"
                  tick={{ fontSize: 11, fill: "#4B524E" }}
                  stroke="#C7CBC4"
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fontSize: 11, fill: "#4B524E" }}
                  stroke="#C7CBC4"
                />
                <Tooltip />
                <Bar
                  dataKey="count"
                  name="Trips"
                  fill="#14533C"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="surface-card p-5 space-y-3">
          <div>
            <h3 className="text-sm font-semibold text-[#111312]">
              Bookings by Status
            </h3>
            <p className="text-xs text-[#6E7571]">
              Live count of normalized passenger bookings ({analytics.total_bookings} total)
            </p>
          </div>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={analytics.bookings_by_status}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="#E2E4E0"
                />
                <XAxis
                  dataKey="status"
                  tick={{ fontSize: 11, fill: "#4B524E" }}
                  stroke="#C7CBC4"
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fontSize: 11, fill: "#4B524E" }}
                  stroke="#C7CBC4"
                />
                <Tooltip />
                <Bar
                  dataKey="count"
                  name="Bookings"
                  fill="#4B524E"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
};
