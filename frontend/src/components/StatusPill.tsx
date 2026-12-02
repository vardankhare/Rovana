"use client";

import React from "react";

interface StatusPillProps {
  status: string;
  prefix?: string;
}

const STATUS_STYLE_MAP: Record<string, string> = {
  confirmed: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  approved: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  verified: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  active: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  upcoming: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  scheduled: "bg-[#F7F7F5] text-[#111312] border-[#C7CBC4]",
  pending: "bg-[#FDF6EC] text-[#9A5B13] border-[#F0D6B3]",
  pending_verification: "bg-[#FDF6EC] text-[#9A5B13] border-[#F0D6B3]",
  unverified: "bg-[#FDF6EC] text-[#9A5B13] border-[#F0D6B3]",
  maintenance: "bg-[#FDF6EC] text-[#9A5B13] border-[#F0D6B3]",
  boarded: "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/40",
  in_progress: "bg-[#ECF3F0] text-[#14533C] border-[#14533C]/40",
  arrived: "bg-[#ECF3F0] text-[#14533C] border-[#B7D2C6]",
  completed: "bg-[#EFEFED] text-[#111312] border-[#C7CBC4]",
  inactive: "bg-[#EFEFED] text-[#4B524E] border-[#E2E4E0]",
  offline: "bg-[#EFEFED] text-[#4B524E] border-[#E2E4E0]",
  retired: "bg-[#EFEFED] text-[#4B524E] border-[#E2E4E0]",
  rejected: "bg-[#FEF3F2] text-[#B42318] border-[#F6C8C4]",
  suspended: "bg-[#FEF3F2] text-[#B42318] border-[#F6C8C4]",
  cancelled: "bg-[#FEF3F2] text-[#B42318] border-[#F6C8C4]",
  expired: "bg-[#EFEFED] text-[#4B524E] border-[#E2E4E0]",
};

export const StatusPill: React.FC<StatusPillProps> = ({ status, prefix }) => {
  const normalized = status.toLowerCase();
  const classes =
    STATUS_STYLE_MAP[normalized] ||
    "bg-[#F7F7F5] text-[#4B524E] border-[#E2E4E0]";
  const displayLabel = status.replace(/_/g, " ");

  return (
    <span
      className={`inline-flex items-center text-[11px] font-semibold capitalize px-2.5 py-0.5 rounded-md border ${classes}`}
    >
      {prefix ? `${prefix}: ${displayLabel}` : displayLabel}
    </span>
  );
};
