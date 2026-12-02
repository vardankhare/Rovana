"use client";

import React, { useEffect, useState } from "react";
import { Download, X } from "lucide-react";
import {
  BeforeInstallPromptEvent,
  isInstallPromptDismissed,
  isStandaloneDisplayMode,
  markInstallPromptDismissed,
  shouldRegisterServiceWorker,
} from "@/utils/pwaUtils";

let swRegistrationStarted = false;

export function resetServiceWorkerRegistrationGuardForTest(): void {
  swRegistrationStarted = false;
}

interface PwaShellControlsProps {
  /** Optional prop used exclusively by isolated SSR tests to verify banner rendering */
  previewInstallable?: boolean;
}

export const PwaShellControls: React.FC<PwaShellControlsProps> = ({
  previewInstallable = false,
}) => {
  const [deferredPrompt, setDeferredPrompt] =
    useState<BeforeInstallPromptEvent | null>(null);
  const [dismissed, setDismissed] = useState<boolean>(false);
  const [installing, setInstalling] = useState<boolean>(false);

  useEffect(() => {
    const canRegister = shouldRegisterServiceWorker({
      isBrowser: typeof window !== "undefined",
      isProduction: process.env.NODE_ENV === "production",
      explicitDevEnable: process.env.NEXT_PUBLIC_ENABLE_PWA_DEV === "true",
      hasServiceWorkerSupport:
        typeof navigator !== "undefined" && "serviceWorker" in navigator,
    });

    if (canRegister && !swRegistrationStarted) {
      swRegistrationStarted = true;
      const registerWorker = () => {
        navigator.serviceWorker
          .register("/sw.js", { scope: "/", updateViaCache: "none" })
          .catch(() => {
            // Non-blocking: SW failure must never affect app rendering or auth
          });
      };

      if (document.readyState === "complete") {
        void Promise.resolve().then(registerWorker);
      } else {
        window.addEventListener("load", registerWorker, { once: true });
      }
    }

    const handleBeforeInstallPrompt = (event: Event) => {
      const promptEvent = event as BeforeInstallPromptEvent;
      if (typeof promptEvent.prompt !== "function") return;
      if (isStandaloneDisplayMode()) return;
      const storage =
        typeof sessionStorage !== "undefined" ? sessionStorage : null;
      if (isInstallPromptDismissed(storage)) return;

      event.preventDefault();
      setDeferredPrompt(promptEvent);
      setDismissed(false);
    };

    const handleAppInstalled = () => {
      setDeferredPrompt(null);
      setDismissed(true);
    };

    window.addEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
    window.addEventListener("appinstalled", handleAppInstalled);

    return () => {
      window.removeEventListener(
        "beforeinstallprompt",
        handleBeforeInstallPrompt
      );
      window.removeEventListener("appinstalled", handleAppInstalled);
    };
  }, []);

  const showBanner = (previewInstallable || deferredPrompt !== null) && !dismissed;
  if (!showBanner) {
    return null;
  }

  const handleInstallClick = async () => {
    if (!deferredPrompt || installing) return;
    setInstalling(true);
    try {
      await deferredPrompt.prompt();
      const choice = await deferredPrompt.userChoice;
      if (choice?.outcome === "dismissed") {
        const storage =
          typeof sessionStorage !== "undefined" ? sessionStorage : null;
        markInstallPromptDismissed(storage);
        setDismissed(true);
      }
    } catch {
      // Ignore browser-aborted prompt errors safely
    } finally {
      setDeferredPrompt(null);
      setInstalling(false);
    }
  };

  const handleDismiss = () => {
    const storage =
      typeof sessionStorage !== "undefined" ? sessionStorage : null;
    markInstallPromptDismissed(storage);
    setDismissed(true);
    setDeferredPrompt(null);
  };

  return (
    <aside
      aria-label="Install Rovana application"
      className="no-print fixed bottom-32 lg:bottom-20 right-4 left-4 sm:left-auto sm:w-88 z-35 rounded-xl bg-white border border-[#E2E4E0] shadow-md p-3.5 text-[#111312]"
    >
      <div className="flex items-start gap-3">
        <span className="h-9 w-9 rounded-lg overflow-hidden bg-[#030507] border border-[#28302C]/40 flex items-center justify-center shrink-0">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/icons/brand-mark.png"
            alt=""
            aria-hidden="true"
            className="h-full w-full object-cover"
          />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-bold text-[#111312]">
            Install Rovana App
          </p>
          <p className="text-[11px] text-[#4B524E] leading-snug mt-0.5">
            Add Rovana to your home screen or desktop for faster standalone access.
          </p>
          <div className="mt-2.5 flex items-center gap-2">
            <button
              type="button"
              onClick={() => void handleInstallClick()}
              disabled={installing}
              className="btn-primary px-3 py-1.5 text-xs"
            >
              <Download className="h-3.5 w-3.5" />
              {installing ? "Opening..." : "Install"}
            </button>
            <button
              type="button"
              onClick={handleDismiss}
              className="px-2.5 py-1.5 rounded-lg text-xs font-semibold text-[#4B524E] hover:bg-[#EFEFED] transition-colors"
            >
              Not now
            </button>
          </div>
        </div>
        <button
          type="button"
          onClick={handleDismiss}
          aria-label="Dismiss install prompt"
          className="p-1 rounded-lg text-[#6E7571] hover:text-[#111312] hover:bg-[#EFEFED] transition-colors"
        >
          <X className="h-4 w-4" />
        </button>
      </div>
    </aside>
  );
};
