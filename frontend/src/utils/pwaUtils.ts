export interface BeforeInstallPromptEvent extends Event {
  readonly platforms?: string[];
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
}

export const PWA_INSTALL_DISMISS_KEY = "rovana_pwa_install_dismissed";

export interface ServiceWorkerEligibilityInput {
  isBrowser: boolean;
  isProduction: boolean;
  explicitDevEnable: boolean;
  hasServiceWorkerSupport: boolean;
}

/**
 * Determine whether Service Worker registration should execute.
 * In development mode, registration is skipped by default to avoid interfering
 * with Fast Refresh / HMR bundles unless explicitly opted in for PWA testing.
 */
export function shouldRegisterServiceWorker(
  input: ServiceWorkerEligibilityInput
): boolean {
  if (!input.isBrowser || !input.hasServiceWorkerSupport) {
    return false;
  }
  return input.isProduction || input.explicitDevEnable;
}

export interface SessionStorageLike {
  getItem: (key: string) => string | null;
  setItem: (key: string, value: string) => void;
}

export function isInstallPromptDismissed(
  storage: SessionStorageLike | null | undefined
): boolean {
  if (!storage) return false;
  try {
    return storage.getItem(PWA_INSTALL_DISMISS_KEY) === "1";
  } catch {
    return false;
  }
}

export function markInstallPromptDismissed(
  storage: SessionStorageLike | null | undefined
): void {
  if (!storage) return;
  try {
    storage.setItem(PWA_INSTALL_DISMISS_KEY, "1");
  } catch {
    // Ignore storage unavailability (e.g., private browsing restrictions)
  }
}

export function isStandaloneDisplayMode(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const matchStandalone =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(display-mode: standalone)").matches;
    const iosStandalone = Boolean(
      (window.navigator as Navigator & { standalone?: boolean }).standalone
    );
    return matchStandalone || iosStandalone;
  } catch {
    return false;
  }
}
