export interface CountryDialOption {
  iso: string;
  name: string;
  dialCode: string;
  example: string;
}

export const COUNTRY_DIAL_OPTIONS: CountryDialOption[] = [
  { iso: "IN", name: "India", dialCode: "+91", example: "9876543210" },
  { iso: "US", name: "United States", dialCode: "+1", example: "4155552671" },
  { iso: "GB", name: "United Kingdom", dialCode: "+44", example: "7911123456" },
  { iso: "AE", name: "UAE", dialCode: "+971", example: "501234567" },
  { iso: "SG", name: "Singapore", dialCode: "+65", example: "91234567" },
  { iso: "AU", name: "Australia", dialCode: "+61", example: "412345678" },
  { iso: "DE", name: "Germany", dialCode: "+49", example: "15123456789" },
  { iso: "JP", name: "Japan", dialCode: "+81", example: "9012345678" },
  { iso: "SA", name: "Saudi Arabia", dialCode: "+966", example: "501234567" },
  { iso: "CA", name: "Canada", dialCode: "+1", example: "6045550199" },
];

const DIAL_VALIDATION_RULES: Record<
  string,
  { min: number; max: number; pattern?: RegExp }
> = {
  "+91": { min: 10, max: 10, pattern: /^[6-9]\d{9}$/ },
  "+1": { min: 10, max: 10, pattern: /^[2-9]\d{9}$/ },
  "+44": { min: 9, max: 10, pattern: /^[1-9]\d{8,9}$/ },
  "+971": { min: 9, max: 9, pattern: /^5\d{8}$/ },
  "+65": { min: 8, max: 8, pattern: /^[89]\d{7}$/ },
  "+61": { min: 9, max: 9, pattern: /^4\d{8}$/ },
  "+49": { min: 10, max: 11, pattern: /^1\d{9,10}$/ },
  "+81": { min: 9, max: 10, pattern: /^[789]0\d{7,8}$/ },
  "+966": { min: 9, max: 9, pattern: /^5\d{8}$/ },
};

export interface MobileValidationResult {
  valid: boolean;
  e164: string | null;
  error: string | null;
}

/**
 * Validate and normalize a mobile phone input into canonical E.164 format (`+...`).
 */
export function validateMobileInput(
  countryCode: string,
  rawPhoneNumber: string
): MobileValidationResult {
  const raw = (rawPhoneNumber || "").trim();
  if (!raw) {
    return {
      valid: false,
      e164: null,
      error: "Mobile phone number is required.",
    };
  }
  if (/[a-zA-Z]/.test(raw)) {
    return {
      valid: false,
      e164: null,
      error: "Phone number must contain digits only.",
    };
  }

  const ccDigits = (countryCode || "").replace(/\D/g, "");
  if (!ccDigits || ccDigits.startsWith("0") || ccDigits.length > 3) {
    return {
      valid: false,
      e164: null,
      error: "Select a valid country code.",
    };
  }
  const cleanCc = `+${ccDigits}`;
  const digits = raw.replace(/\D/g, "");
  if (!digits) {
    return {
      valid: false,
      e164: null,
      error: "Please enter a valid mobile number.",
    };
  }

  let national = digits;
  if (raw.startsWith("+")) {
    if (!digits.startsWith(ccDigits)) {
      return {
        valid: false,
        e164: null,
        error: `Entered '+' prefix does not match selected country code (${cleanCc}).`,
      };
    }
    national = digits.slice(ccDigits.length);
  } else if (raw.startsWith("0")) {
    national = digits.replace(/^0+/, "");
  } else if (digits.length > 10 && digits.startsWith(ccDigits)) {
    national = digits.slice(ccDigits.length);
  }

  const e164 = `${cleanCc}${national}`;
  const totalDigits = e164.length - 1;
  if (totalDigits < 8 || totalDigits > 15) {
    return {
      valid: false,
      e164: null,
      error: "Enter a valid international mobile number (8–15 digits).",
    };
  }

  const rule = DIAL_VALIDATION_RULES[cleanCc];
  if (rule) {
    if (national.length < rule.min || national.length > rule.max) {
      return {
        valid: false,
        e164: null,
        error:
          rule.min === rule.max
            ? `Enter a valid ${rule.min}-digit mobile number for ${cleanCc}.`
            : `Enter a valid ${rule.min}-${rule.max} digit mobile number for ${cleanCc}.`,
      };
    }
    if (rule.pattern && !rule.pattern.test(national)) {
      return {
        valid: false,
        e164: null,
        error: `Please enter a valid mobile number for ${cleanCc}.`,
      };
    }
  } else if (national.length < 6 || national.length > 13) {
    return {
      valid: false,
      e164: null,
      error: "Please enter a valid mobile number.",
    };
  }

  return { valid: true, e164, error: null };
}

/**
 * Mask an E.164 phone number safely for display (e.g. `+91 ******3210`).
 */
export function maskPhoneDisplay(phoneE164: string): string {
  const clean = (phoneE164 || "").trim();
  if (!clean) return "***";
  if (clean.length <= 6) return "*".repeat(clean.length);
  const prefix = clean.startsWith("+") ? clean.slice(0, 3) : clean.slice(0, 2);
  const suffix = clean.slice(-4);
  const stars = "*".repeat(Math.max(3, clean.length - prefix.length - suffix.length));
  return `${prefix} ${stars}${suffix}`;
}

export interface SmsOtpDispatchUiState {
  delivered: boolean;
  isSmsSent: boolean;
  deliveryMode: string;
  devOtpCode?: string | null;
  maskedPhone: string;
  providerLabel: string;
  message: string;
  errorMessage: string | null;
}

/**
 * Strictly derive SMS dispatch confirmation from backend HTTP response.
 * Never reports success when `is_sms_sent` is false, except in explicit non-prod `dev_browser` preview.
 */
export function resolveSmsOtpDispatchUiState(
  res:
    | {
        success?: boolean;
        is_sms_sent?: boolean;
        delivery_mode?: string;
        dev_otp_code?: string;
        masked_phone?: string;
        provider?: string;
        message?: string;
      }
    | null
    | undefined,
  fallbackE164: string
): SmsOtpDispatchUiState {
  const maskedPhone = res?.masked_phone || maskPhoneDisplay(fallbackE164);
  const isSmsSent = res?.is_sms_sent === true;
  const deliveryMode = res?.delivery_mode || (isSmsSent ? "sms" : "unconfigured");
  const isBrowserPreview = deliveryMode === "dev_browser";
  const delivered =
    res?.success === true && (isSmsSent || isBrowserPreview);
  const providerLabel = res?.provider
    ? res.provider.toUpperCase()
    : "SMS Gateway";

  if (!delivered) {
    return {
      delivered: false,
      isSmsSent: false,
      deliveryMode,
      devOtpCode: null,
      maskedPhone,
      providerLabel,
      message: "",
      errorMessage:
        res?.message ||
        "SMS verification delivery failed. Please verify the number or gateway settings.",
    };
  }

  return {
    delivered: true,
    isSmsSent,
    deliveryMode,
    devOtpCode:
      isBrowserPreview && res?.dev_otp_code
        ? String(res.dev_otp_code).trim()
        : null,
    maskedPhone,
    providerLabel,
    message:
      res?.message ||
      (isSmsSent
        ? `A 6-digit verification code has been sent via SMS to ${maskedPhone}.`
        : `Local preview active: enter the verification code shown below for ${maskedPhone}.`),
    errorMessage: null,
  };
}
