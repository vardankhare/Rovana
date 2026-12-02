"use client";

import React, { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { copyTextToClipboard } from "@/utils/siteEnhancements";

interface CopyButtonProps {
  value: string;
  label?: string;
  copiedLabel?: string;
  ariaLabel?: string;
  className?: string;
}

export const CopyButton: React.FC<CopyButtonProps> = ({
  value,
  label = "Copy",
  copiedLabel = "Copied",
  ariaLabel,
  className = "",
}) => {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const handleCopy = async () => {
    if (!value) return;
    const ok = await copyTextToClipboard(value);
    if (!ok) return;
    setCopied(true);
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      setCopied(false);
    }, 2000);
  };

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      aria-label={ariaLabel || `${label}: ${value}`}
      className={`no-print inline-flex items-center gap-1 px-2 py-1 rounded-md border border-[#E2E4E0] bg-white hover:bg-[#EFEFED] text-[#4B524E] hover:text-[#111312] text-[11px] font-medium transition-colors cursor-pointer ${className}`}
    >
      {copied ? (
        <>
          <Check className="h-3 w-3 text-[#14533C]" aria-hidden="true" />
          <span className="text-[#14533C] font-semibold" aria-live="polite">
            {copiedLabel}
          </span>
        </>
      ) : (
        <>
          <Copy className="h-3 w-3" aria-hidden="true" />
          <span>{label}</span>
        </>
      )}
    </button>
  );
};
