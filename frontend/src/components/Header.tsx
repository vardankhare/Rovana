"use client";

import React from "react";

interface HeaderProps {
  title: string;
  subtitle?: string;
  actionButton?: React.ReactNode;
}

export const Header: React.FC<HeaderProps> = ({ title, subtitle, actionButton }) => {
  return (
    <header className="mb-8 flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 pb-5 border-b border-[#E2E4E0]">
      <div className="space-y-1.5">
        <h1 className="text-2xl sm:text-3xl font-bold text-[#111312] tracking-tight">
          {title}
        </h1>
        {subtitle && (
          <p className="text-sm text-[#4B524E] font-normal leading-relaxed max-w-2xl">
            {subtitle}
          </p>
        )}
      </div>

      {actionButton && <div className="shrink-0">{actionButton}</div>}
    </header>
  );
};
