"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Lock, LogIn, UserPlus, ArrowLeft, ShieldAlert } from "lucide-react";
import { useAuth } from "@/context/AuthContext";

interface AuthGuardProps {
  children: React.ReactNode;
  requireAdmin?: boolean;
  title?: string;
  description?: string;
}

export const AuthGuard: React.FC<AuthGuardProps> = ({
  children,
  requireAdmin = false,
  title,
  description,
}) => {
  const pathname = usePathname();
  const { user, isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-[60vh] flex flex-col items-center justify-center p-8 text-center">
        <div className="h-8 w-8 border-2 border-[#14533C] border-t-transparent rounded-full animate-spin mb-3" />
        <p className="text-xs font-medium text-[#4B524E]">Verifying session...</p>
      </div>
    );
  }

  if (!isAuthenticated) {
    const nextUrl = encodeURIComponent(pathname || "/");
    return (
      <div className="min-h-[65vh] flex items-center justify-center p-4">
        <div className="max-w-md w-full rounded-xl bg-white p-7 border border-[#E2E4E0] shadow-xs space-y-5">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-[#ECF3F0] text-[#14533C] flex items-center justify-center shrink-0">
              <Lock className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold text-[#14533C]">Authentication required</p>
              <h2 className="text-lg font-bold text-[#111312]">
                {title || "Sign in to continue"}
              </h2>
            </div>
          </div>

          <p className="text-sm text-[#4B524E] leading-relaxed">
            {description ||
              "Sign in with your verified email account to manage ride requests, bookings, and live trip coordination."}
          </p>

          <div className="grid grid-cols-2 gap-3 pt-1">
            <Link href={`/login?next=${nextUrl}`} className="btn-primary py-2.5 px-4 text-xs">
              <LogIn className="h-3.5 w-3.5" /> Sign In
            </Link>
            <Link href={`/signup?next=${nextUrl}`} className="btn-secondary py-2.5 px-4 text-xs">
              <UserPlus className="h-3.5 w-3.5" /> Register
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (requireAdmin && user?.role !== "admin") {
    return (
      <div className="min-h-[65vh] flex items-center justify-center p-4">
        <div className="max-w-md w-full rounded-xl bg-white p-7 border border-[#F6C8C4] shadow-xs space-y-5">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-lg bg-[#FEF3F2] text-[#B42318] flex items-center justify-center shrink-0">
              <ShieldAlert className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold text-[#B42318]">Restricted access</p>
              <h2 className="text-lg font-bold text-[#111312]">Administrator privileges required</h2>
            </div>
          </div>

          <p className="text-sm text-[#4B524E] leading-relaxed">
            Your signed-in account (<strong className="text-[#111312]">{user?.email}</strong>) has commuter access only. Operational controls require administrator permissions.
          </p>

          <Link href="/" className="btn-secondary inline-flex py-2 px-4 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" /> Return to Overview
          </Link>
        </div>
      </div>
    );
  }

  return <>{children}</>;
};
