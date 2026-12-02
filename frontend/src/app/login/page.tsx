"use client";

import React, { useState, useEffect, useRef, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Mail,
  Phone,
  ShieldCheck,
  ArrowRight,
  RefreshCw,
  AlertCircle,
  Send,
  KeyRound,
  ArrowLeft,
  Terminal,
  MessageSquare,
} from "lucide-react";
import { api } from "@/services/api";
import { useAuth } from "@/context/AuthContext";
import { SmsStatus, SmtpStatus } from "@/types";
import { DevOtpPreviewBox, OtpCodeInputGrid } from "@/components/OtpCodeInputGrid";
import {
  maskEmailAddress,
  resolveOtpDispatchUiState,
  sanitizeInternalNextPath,
} from "@/utils/normalizedUtils";
import {
  COUNTRY_DIAL_OPTIONS,
  maskPhoneDisplay,
  resolveSmsOtpDispatchUiState,
  validateMobileInput,
} from "@/utils/phoneUtils";

type AuthChannel = "email" | "phone";

function LoginContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = sanitizeInternalNextPath(searchParams.get("next"));
  const initialChannel: AuthChannel =
    searchParams.get("method") === "phone" ? "phone" : "email";
  const { login, isAuthenticated } = useAuth();

  useEffect(() => {
    if (isAuthenticated) {
      router.push(nextPath);
    }
  }, [isAuthenticated, router, nextPath]);

  const [channel, setChannel] = useState<AuthChannel>(initialChannel);
  const [step, setStep] = useState<1 | 2>(1);
  const [email, setEmail] = useState("");
  const [emailError, setEmailError] = useState("");
  const [countryCode, setCountryCode] = useState("+91");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [keepSignedIn, setKeepSignedIn] = useState(true);
  const [phoneError, setPhoneError] = useState("");
  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [generalError, setGeneralError] = useState("");
  const [resendCooldown, setResendCooldown] = useState(0);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("rovana_remembered_login");
      if (!saved) return;
      const remembered = JSON.parse(saved) as {
        channel?: AuthChannel;
        email?: string;
        phoneNumber?: string;
        countryCode?: string;
      };
      if (remembered.email) setEmail(remembered.email);
      if (remembered.phoneNumber) setPhoneNumber(remembered.phoneNumber);
      if (remembered.countryCode) setCountryCode(remembered.countryCode);
      if (!searchParams.get("method") && remembered.channel) setChannel(remembered.channel);
    } catch {
      localStorage.removeItem("rovana_remembered_login");
    }
  }, [searchParams]);

  const [dispatchedInfo, setDispatchedInfo] = useState<{
    channel: AuthChannel;
    is_smtp_sent: boolean;
    delivery_mode: string;
    dev_otp_code?: string | null;
    masked_target: string;
    title: string;
    badge_text: string;
    message: string;
  } | null>(null);

  const [smtpStatus, setSmtpStatus] = useState<SmtpStatus | null>(null);
  const [smsStatus, setSmsStatus] = useState<SmsStatus | null>(null);
  const otpInputRefs = useRef<(HTMLInputElement | null)[]>([]);

  useEffect(() => {
    api.getSmtpStatus().then(setSmtpStatus).catch(() => {});
    api.getSmsStatus().then(setSmsStatus).catch(() => {});
  }, []);

  useEffect(() => {
    if (resendCooldown <= 0) return;
    const timer = setInterval(() => {
      setResendCooldown((prev) => Math.max(0, prev - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [resendCooldown]);

  const validateEmail = (val: string): boolean => {
    const pattern = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;
    if (!val) {
      setEmailError("Email address is required.");
      return false;
    }
    if (!pattern.test(val.trim())) {
      setEmailError("Please enter a valid email address (e.g. name@domain.com).");
      return false;
    }
    setEmailError("");
    return true;
  };

  const validatePhone = (cc: string, val: string): boolean => {
    const check = validateMobileInput(cc, val);
    if (!check.valid) {
      setPhoneError(check.error || "Please enter a valid mobile number.");
      return false;
    }
    setPhoneError("");
    return true;
  };

  const handleSwitchChannel = (nextChannel: AuthChannel) => {
    if (nextChannel === channel) return;
    setChannel(nextChannel);
    setStep(1);
    setOtp(["", "", "", "", "", ""]);
    setGeneralError("");
    setEmailError("");
    setPhoneError("");
    setDispatchedInfo(null);
    setResendCooldown(0);
  };

  const handleSendCode = async (e?: React.FormEvent, isResend = false) => {
    if (e) e.preventDefault();
    setGeneralError("");
    if (isResend && resendCooldown > 0) return;

    if (channel === "phone") {
      if (!validatePhone(countryCode, phoneNumber)) return;
      const normalized = validateMobileInput(countryCode, phoneNumber);
      setIsSubmitting(true);
      try {
        const res = isResend
          ? await api.resendPhoneAuthCode(countryCode, phoneNumber, "login")
          : await api.sendPhoneAuthCode(countryCode, phoneNumber, "login");
        const uiState = resolveSmsOtpDispatchUiState(
          res,
          normalized.e164 || `${countryCode}${phoneNumber}`
        );
        if (uiState.delivered) {
          setDispatchedInfo({
            channel: "phone",
            is_smtp_sent: false,
            delivery_mode: uiState.deliveryMode,
            dev_otp_code: uiState.devOtpCode || null,
            masked_target: uiState.maskedPhone,
            title: uiState.isSmsSent ? "SMS Verification" : "Browser OTP Preview",
            badge_text: uiState.isSmsSent ? "OTP Sent via SMS" : "Local Dev OTP",
            message: uiState.message,
          });
          if (isResend) {
            setOtp(["", "", "", "", "", ""]);
          }
          setStep(2);
          setResendCooldown(60);
          setTimeout(() => {
            otpInputRefs.current[0]?.focus();
          }, 100);
        } else {
          setDispatchedInfo(null);
          setGeneralError(
            uiState.errorMessage || "SMS verification delivery failed. Please try again."
          );
        }
      } catch (err: unknown) {
        setDispatchedInfo(null);
        setGeneralError(
          err instanceof Error
            ? err.message
            : "Failed to deliver verification SMS. Please try again."
        );
      } finally {
        setIsSubmitting(false);
      }
      return;
    }

    if (!validateEmail(email)) return;

    setIsSubmitting(true);
    try {
      const res = isResend
        ? await api.resendAuthCode(email, "login")
        : await api.sendAuthCode(email, "login");
      const uiState = resolveOtpDispatchUiState(res, email);
      if (uiState.delivered) {
        setDispatchedInfo({
          channel: "email",
          is_smtp_sent: uiState.isSmtpSent,
          delivery_mode: uiState.deliveryMode,
          dev_otp_code: uiState.devOtpCode || null,
          masked_target: uiState.maskedEmail,
          title: uiState.title || "Email Verification",
          badge_text: uiState.badgeText,
          message: uiState.message,
        });
        if (isResend) {
          setOtp(["", "", "", "", "", ""]);
        }
        setStep(2);
        setResendCooldown(60);
        setTimeout(() => {
          otpInputRefs.current[0]?.focus();
        }, 100);
      } else {
        setDispatchedInfo(null);
        setGeneralError(
          uiState.errorMessage ||
            "Email verification delivery could not be completed. Please try again."
        );
      }
    } catch (err: unknown) {
      setDispatchedInfo(null);
      setGeneralError(
        err instanceof Error
          ? err.message
          : "Failed to deliver verification email. Please try again."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleOtpChange = (index: number, value: string) => {
    const cleanDigits = value.replace(/\D/g, "");
    if (cleanDigits.length > 1) {
      const pastedDigits = cleanDigits.slice(0, 6).split("");
      const nextOtp = [...otp];
      pastedDigits.forEach((digit, i) => {
        if (index + i < 6) nextOtp[index + i] = digit;
      });
      setOtp(nextOtp);
      const nextFocus = Math.min(5, index + pastedDigits.length);
      otpInputRefs.current[nextFocus]?.focus();
      return;
    }

    const nextOtp = [...otp];
    nextOtp[index] = cleanDigits;
    setOtp(nextOtp);

    if (cleanDigits && index < 5) {
      otpInputRefs.current[index + 1]?.focus();
    }
  };

  const handleOtpKeyDown = (
    index: number,
    e: React.KeyboardEvent<HTMLInputElement>
  ) => {
    if (e.key === "Backspace" && !otp[index] && index > 0) {
      otpInputRefs.current[index - 1]?.focus();
    }
  };

  const handleVerifyCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setGeneralError("");

    const fullCode = otp.join("").trim();
    if (fullCode.length !== 6) {
      setGeneralError("Please enter all 6 digits of your verification code.");
      return;
    }

    setIsSubmitting(true);
    try {
      const res =
        channel === "phone"
          ? await api.verifyPhoneAuthCode({
              country_code: countryCode,
              phone_number: phoneNumber,
              code: fullCode,
              verification_type: "login",
            })
          : await api.verifyAuthCode(email, fullCode);

      if (res.success && res.user && res.token) {
        login(res.user, res.token, keepSignedIn);
        try {
          if (keepSignedIn) {
            localStorage.setItem("rovana_remembered_login", JSON.stringify({
              channel,
              email: channel === "email" ? email.trim() : "",
              phoneNumber: channel === "phone" ? phoneNumber : "",
              countryCode,
            }));
          } else {
            localStorage.removeItem("rovana_remembered_login");
          }
        } catch {
          // Sign-in still succeeds if browser storage is unavailable.
        }
        router.push(nextPath);
      } else {
        setGeneralError("Authentication response missing signed token.");
      }
    } catch (err: unknown) {
      setGeneralError(
        err instanceof Error
          ? err.message
          : "Invalid or expired verification code. Please check and try again."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const activePhoneExample =
    COUNTRY_DIAL_OPTIONS.find((c) => c.dialCode === countryCode)?.example ||
    "9876543210";

  return (
    <div className="min-h-[75vh] flex flex-col justify-center items-center py-8 text-[#111312]">
      <div className="w-full max-w-md space-y-6">
        <div className="space-y-2">
          <Link
            href="/"
            className="inline-flex items-center gap-2 text-sm font-bold text-[#111312]"
          >
            <span className="h-8 w-8 rounded-lg overflow-hidden bg-[#030507] border border-[#28302C]/40 flex items-center justify-center shrink-0">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/icons/brand-mark.png"
                alt=""
                aria-hidden="true"
                className="h-full w-full object-cover"
              />
            </span>
            <span>Rovana</span>
          </Link>

          <h1 className="text-2xl sm:text-3xl font-bold text-[#111312] pt-2">
            {step === 1
              ? "Sign in to your account"
              : channel === "phone"
              ? "Verify your mobile"
              : "Verify your email"}
          </h1>
          <p className="text-sm text-[#4B524E]">
            {step === 1
              ? "Use your email address or registered mobile number to receive a one-time verification code."
              : `Enter the 6-digit verification PIN sent to ${
                  dispatchedInfo?.masked_target ||
                  (channel === "phone"
                    ? maskPhoneDisplay(`${countryCode}${phoneNumber}`)
                    : maskEmailAddress(email))
                }`}
          </p>
        </div>

        <div className="surface-card p-6 sm:p-8 space-y-5">
          {step === 1 && (
            <div
              role="tablist"
              aria-label="Sign-in verification method"
              className="grid grid-cols-2 gap-1.5 p-1 rounded-lg bg-[#EFEFED] border border-[#E2E4E0]"
            >
              <button
                type="button"
                role="tab"
                aria-selected={channel === "email"}
                onClick={() => handleSwitchChannel("email")}
                className={`py-2 px-3 rounded-md text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                  channel === "email"
                    ? "bg-white text-[#111312] border border-[#C7CBC4]"
                    : "text-[#4B524E] hover:text-[#111312]"
                }`}
              >
                <Mail className="h-3.5 w-3.5" />
                Email OTP
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={channel === "phone"}
                onClick={() => handleSwitchChannel("phone")}
                className={`py-2 px-3 rounded-md text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                  channel === "phone"
                    ? "bg-white text-[#111312] border border-[#C7CBC4]"
                    : "text-[#4B524E] hover:text-[#111312]"
                }`}
              >
                <Phone className="h-3.5 w-3.5" />
                Mobile SMS
              </button>
            </div>
          )}

          {generalError && (
            <div
              role="alert"
              className="p-3.5 rounded-lg bg-[#FEF3F2] border border-[#F6C8C4] text-[#B42318] text-xs sm:text-sm flex items-start gap-2.5"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{generalError}</span>
            </div>
          )}

          {step === 1 ? (
            <form onSubmit={handleSendCode} className="space-y-4">
              {channel === "phone" ? (
                <div>
                  <label
                    htmlFor="login-phone"
                    className="block text-xs font-semibold text-[#111312] mb-1.5"
                  >
                    Mobile number
                  </label>
                  <div className="flex gap-2 items-stretch">
                    <div className="w-28 sm:w-32 shrink-0">
                      <select
                        id="login-country-code"
                        aria-label="Country dialing code"
                        value={countryCode}
                        onChange={(e) => {
                          setCountryCode(e.target.value);
                          if (phoneError) validatePhone(e.target.value, phoneNumber);
                        }}
                        className="input-editorial px-2.5 py-2.5 text-xs sm:text-sm font-semibold h-full"
                      >
                        {COUNTRY_DIAL_OPTIONS.map((c) => (
                          <option key={c.iso} value={c.dialCode}>
                            {c.iso} ({c.dialCode})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="relative flex-1 min-w-0">
                      <Phone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#6E7571]" />
                      <input
                        id="login-phone"
                        type="tel"
                        inputMode="tel"
                        autoComplete="tel-national"
                        value={phoneNumber}
                        onChange={(e) => {
                          setPhoneNumber(e.target.value);
                          if (phoneError) validatePhone(countryCode, e.target.value);
                        }}
                        onBlur={() => validatePhone(countryCode, phoneNumber)}
                        placeholder={activePhoneExample}
                        className={`input-editorial pl-9 pr-3 py-2.5 text-sm font-medium ${
                          phoneError ? "border-[#B42318]" : ""
                        }`}
                        autoFocus
                        required
                      />
                    </div>
                  </div>
                  {phoneError && (
                    <p className="mt-1.5 text-xs text-[#B42318] font-medium flex items-center gap-1">
                      <AlertCircle className="h-3.5 w-3.5" />
                      {phoneError}
                    </p>
                  )}
                </div>
              ) : (
                <div>
                  <label
                    htmlFor="login-email"
                    className="block text-xs font-semibold text-[#111312] mb-1.5"
                  >
                    Email address
                  </label>
                  <div className="relative">
                    <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#6E7571]" />
                    <input
                      id="login-email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (emailError) validateEmail(e.target.value);
                      }}
                      onBlur={() => validateEmail(email)}
                      placeholder="name@example.com"
                      className={`input-editorial pl-9 pr-3 py-2.5 text-sm font-medium ${
                        emailError ? "border-[#B42318]" : ""
                      }`}
                      autoFocus
                      required
                    />
                  </div>
                  {emailError && (
                    <p className="mt-1.5 text-xs text-[#B42318] font-medium flex items-center gap-1">
                      <AlertCircle className="h-3.5 w-3.5" />
                      {emailError}
                    </p>
                  )}
                </div>
              )}

              <label className="flex items-start gap-2.5 text-xs text-[#4B524E] cursor-pointer">
                <input
                  type="checkbox"
                  checked={keepSignedIn}
                  onChange={(event) => setKeepSignedIn(event.target.checked)}
                  className="mt-0.5 accent-[#14533C]"
                />
                <span>
                  <span className="block font-semibold text-[#111312]">Keep me signed in</span>
                  Remember this account and stay signed in on this device.
                </span>
              </label>

              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full btn-primary py-2.5 px-4 text-sm"
              >
                {isSubmitting ? (
                  <>
                    <RefreshCw className="h-4 w-4 animate-spin" />
                    {channel === "phone"
                      ? "Sending SMS verification code..."
                      : "Sending verification code..."}
                  </>
                ) : (
                  <>
                    Send verification code
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>

              <div className="flex items-center justify-between pt-2 text-xs text-[#4B524E]">
                <span>New to Rovana?</span>
                <Link
                  href={
                    nextPath !== "/"
                      ? `/signup?next=${encodeURIComponent(nextPath)}`
                      : "/signup"
                  }
                  className="font-semibold text-[#14533C] hover:underline"
                >
                  Create account
                </Link>
              </div>
            </form>
          ) : (
            <form onSubmit={handleVerifyCode} className="space-y-5">
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="text-xs font-semibold text-[#111312]">
                    6-digit verification PIN
                  </label>
                  <button
                    type="button"
                    onClick={() => {
                      setStep(1);
                      setOtp(["", "", "", "", "", ""]);
                      setGeneralError("");
                    }}
                    className="text-xs text-[#14533C] hover:underline inline-flex items-center gap-1 font-medium cursor-pointer"
                  >
                    <ArrowLeft className="h-3 w-3" />{" "}
                    {channel === "phone" ? "Change mobile number" : "Change email"}
                  </button>
                </div>

                <OtpCodeInputGrid
                  digits={otp}
                  onChangeDigit={handleOtpChange}
                  onKeyDownDigit={handleOtpKeyDown}
                  setInputRef={(idx, el) => {
                    otpInputRefs.current[idx] = el;
                  }}
                />
              </div>

              {dispatchedInfo && (
                <div className="rounded-lg bg-[#F7F7F5] text-[#111312] p-3.5 border border-[#E2E4E0] space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {dispatchedInfo.channel === "phone" ? (
                        <MessageSquare className="h-4 w-4 text-[#14533C]" />
                      ) : dispatchedInfo.is_smtp_sent ? (
                        <Send className="h-4 w-4 text-[#14533C]" />
                      ) : (
                        <Terminal className="h-4 w-4 text-[#4B524E]" />
                      )}
                      <span className="text-xs font-semibold text-[#111312]">
                        {dispatchedInfo.title}
                      </span>
                    </div>
                    {dispatchedInfo.channel === "phone" ? (
                      dispatchedInfo.delivery_mode === "sms" ? (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C] inline-flex items-center gap-1">
                          <ShieldCheck className="h-3 w-3" /> {dispatchedInfo.badge_text}
                        </span>
                      ) : (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#EFEFED] text-[#4B524E]">
                          {dispatchedInfo.badge_text}
                        </span>
                      )
                    ) : dispatchedInfo.is_smtp_sent ? (
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C] inline-flex items-center gap-1">
                        <ShieldCheck className="h-3 w-3" /> OTP Sent to Email
                      </span>
                    ) : (
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#EFEFED] text-[#4B524E]">
                        {dispatchedInfo.badge_text || "Dev Console Opt-In"}
                      </span>
                    )}
                  </div>

                  <p className="text-xs text-[#4B524E] leading-relaxed">
                    {dispatchedInfo.message}
                  </p>
                  {dispatchedInfo.delivery_mode === "dev_browser" &&
                    dispatchedInfo.dev_otp_code && (
                      <DevOtpPreviewBox
                        code={dispatchedInfo.dev_otp_code}
                        onFillCode={(codeVal) =>
                          setOtp(codeVal.replace(/\D/g, "").slice(0, 6).split(""))
                        }
                      />
                    )}
                </div>
              )}

              <button
                type="submit"
                disabled={isSubmitting || otp.join("").length !== 6}
                className="w-full btn-primary py-2.5 px-4 text-sm"
              >
                {isSubmitting ? (
                  <>
                    <RefreshCw className="h-4 w-4 animate-spin" />
                    Verifying PIN...
                  </>
                ) : (
                  <>
                    <ShieldCheck className="h-4 w-4" />
                    Verify & Sign In
                  </>
                )}
              </button>

              <div className="flex items-center justify-between pt-1 text-xs text-[#4B524E]">
                <span>Didn’t receive the code?</span>
                <button
                  type="button"
                  disabled={resendCooldown > 0 || isSubmitting}
                  onClick={() => handleSendCode(undefined, true)}
                  className="font-semibold text-[#14533C] hover:underline disabled:text-[#6E7571]"
                >
                  {resendCooldown > 0
                    ? `Resend in ${resendCooldown}s`
                    : "Resend Code"}
                </button>
              </div>
            </form>
          )}

          <div className="pt-4 border-t border-[#E2E4E0] flex items-center justify-between text-xs text-[#6E7571]">
            <span className="flex items-center gap-1.5">
              {channel === "phone" ? (
                <Phone className="h-3.5 w-3.5" />
              ) : (
                <KeyRound className="h-3.5 w-3.5" />
              )}
              Delivery:{" "}
              <strong className="text-[#111312] font-semibold">
                {channel === "phone"
                  ? smsStatus?.is_configured
                    ? `SMS (${smsStatus.provider.toUpperCase()}) Active`
                    : smsStatus?.delivery_mode === "dev_browser"
                    ? "Local Browser OTP Preview"
                    : smsStatus?.delivery_mode === "disabled"
                    ? "SMS Delivery Disabled"
                    : `SMS (${(smsStatus?.provider || "msg91").toUpperCase()}) Not Configured`
                  : smtpStatus?.is_configured
                  ? "Email Delivery Active"
                  : smtpStatus?.delivery_mode === "dev_browser"
                  ? "Local Browser OTP Preview"
                  : smtpStatus?.delivery_mode === "console_dev"
                  ? "Dev Console Opt-In"
                  : "SMTP Not Configured"}
              </strong>
            </span>
            <span>10m OTP expiry</span>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="p-10 text-center text-xs text-[#4B524E]">
          Loading sign-in...
        </div>
      }
    >
      <LoginContent />
    </Suspense>
  );
}
