"use client";

import React from "react";
import { CopyButton } from "@/components/CopyButton";

interface OtpCodeInputGridProps {
  digits: string[];
  onChangeDigit: (index: number, value: string) => void;
  onKeyDownDigit: (index: number, e: React.KeyboardEvent<HTMLInputElement>) => void;
  setInputRef: (index: number, el: HTMLInputElement | null) => void;
}

export const OtpCodeInputGrid: React.FC<OtpCodeInputGridProps> = ({
  digits,
  onChangeDigit,
  onKeyDownDigit,
  setInputRef,
}) => {
  return (
    <div className="grid grid-cols-6 gap-2">
      {digits.map((digit, idx) => (
        <input
          key={idx}
          ref={(el) => setInputRef(idx, el)}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          autoComplete={idx === 0 ? "one-time-code" : "off"}
          aria-label={`Verification digit ${idx + 1} of 6`}
          maxLength={idx === 0 ? 6 : 1}
          value={digit}
          onChange={(e) => onChangeDigit(idx, e.target.value)}
          onKeyDown={(e) => onKeyDownDigit(idx, e)}
          className="input-editorial h-12 text-center text-lg font-bold font-mono"
        />
      ))}
    </div>
  );
};

interface DevOtpPreviewBoxProps {
  code: string;
  onFillCode: (code: string) => void;
}

export const DevOtpPreviewBox: React.FC<DevOtpPreviewBoxProps> = ({
  code,
  onFillCode,
}) => {
  return (
    <div className="mt-2 pt-2.5 border-t border-[#E2E4E0] flex flex-wrap items-center justify-between gap-2">
      <div className="space-y-0.5">
        <span className="text-[11px] font-medium text-[#6E7571] block">
          Your browser verification PIN
        </span>
        <span
          data-testid="dev-browser-otp-code"
          className="text-base font-bold font-mono tracking-[0.22em] text-[#111312]"
        >
          {code}
        </span>
      </div>
      <div className="flex items-center gap-1.5">
        <CopyButton value={code} label="Copy" />
        <button
          type="button"
          onClick={() => onFillCode(code)}
          className="btn-secondary px-2.5 py-1 text-xs"
        >
          Fill code
        </button>
      </div>
    </div>
  );
};
