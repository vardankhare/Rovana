"use client";

import React, { useState, useEffect, useRef, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Mail,
  Phone,
  User,
  ShieldCheck,
  ArrowRight,
  RefreshCw,
  AlertCircle,
  Send,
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

type AuthChannel = "phone" | "email";

function SignUpContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = sanitizeInternalNextPath(searchParams.get("next"));
  const initialChannel: AuthChannel =
    searchParams.get("method") === "email" ? "email" : "phone";
  const { login, isAuthenticated } = useAuth();

  useEffect(() => {
    if (isAuthenticated) {
      router.push(nextPath);
    }
  }, [isAuthenticated, router, nextPath]);

  const [channel, setChannel] = useState<AuthChannel>(initialChannel);
  const [step, setStep] = useState<1 | 2>(1);
  const [fullName, setFullName] = useState("");
  const [countryCode, setCountryCode] = useState("+91");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [email, setEmail] = useState("");
  const [nameError, setNameError] = useState("");
  const [phoneError, setPhoneError] = useState("");
  const [emailError, setEmailError] = useState("");
  const [otp, setOtp] = useState(["", "", "", "", "", ""]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [generalError, setGeneralError] = useState("");
  const [resendCooldown, setResendCooldown] = useState(0);

  const [dispatchedInfo, setDispatchedInfo] = useState<{
    channel: AuthChannel;
    is_delivered_live: boolean;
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

  const validateEmail = (val: string, required: boolean): boolean => {
    const trimmed = val.trim();
    if (!trimmed) {
      if (required) {
        setEmailError("Email address is required.");
        return false;
      }
      setEmailError("");
      return true;
    }
    const pattern = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$/;
    if (!pattern.test(trimmed)) {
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

  const validateName = (val: string): boolean => {
    if (!val.trim()) {
      setNameError("Full name is required.");
      return false;
    }
    if (val.trim().length < 2) {
      setNameError("Name must be at least 2 characters.");
      return false;
    }
    setNameError("");
    return true;
  };

  const handleSwitchChannel = (nextChannel: AuthChannel) => {
    if (nextChannel === channel) return;
    setChannel(nextChannel);
    setStep(1);
    setOtp(["", "", "", "", "", ""]);
    setGeneralError("");
    setPhoneError("");
    setEmailError("");
    setDispatchedInfo(null);
    setResendCooldown(0);
  };

  const handleSendCode = async (e?: React.FormEvent, isResend = false) => {
    if (e) e.preventDefault();
    setGeneralError("");
    if (isResend && resendCooldown > 0) return;

    const isNameValid = validateName(fullName);
    if (channel === "phone") {
      const isPhoneValid = validatePhone(countryCode, phoneNumber);
      const isOptEmailValid = validateEmail(email, false);
      if (!isNameValid || !isPhoneValid || !isOptEmailValid) return;

      const normalized = validateMobileInput(countryCode, phoneNumber);
      setIsSubmitting(true);
      try {
        const res = isResend
          ? await api.resendPhoneAuthCode(countryCode, phoneNumber, "signup")
          : await api.sendPhoneAuthCode(countryCode, phoneNumber, "signup");
        const uiState = resolveSmsOtpDispatchUiState(
          res,
          normalized.e164 || `${countryCode}${phoneNumber}`
        );
        if (uiState.delivered) {
          setDispatchedInfo({
            channel: "phone",
            is_delivered_live: uiState.isSmsSent,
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
            : "Failed to deliver SMS verification code. Please try again."
        );
      } finally {
        setIsSubmitting(false);
      }
      return;
    }

    const isEmailValid = validateEmail(email, true);
    if (!isEmailValid || !isNameValid) return;

    setIsSubmitting(true);
    try {
      const res = isResend
        ? await api.resendAuthCode(email, "signup")
        : await api.sendAuthCode(email, "signup");
      const uiState = resolveOtpDispatchUiState(res, email);
      if (uiState.delivered) {
        setDispatchedInfo({
          channel: "email",
          is_delivered_live: uiState.isSmtpSent,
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
              full_name: fullName,
              email: email.trim() || undefined,
              verification_type: "signup",
            })
          : await api.verifyAuthCode(email, fullCode, fullName);

      if (res.success && res.user && res.token) {
        login(res.user, res.token);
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
              ? "Create your account"
              : channel === "phone"
              ? "Verify mobile number"
              : "Verify email address"}
          </h1>
          <p className="text-sm text-[#4B524E]">
            {step === 1
              ? "Register with your mobile number (real SMS OTP) or email to book shared trips or drive."
              : `Enter the 6-digit PIN code sent to ${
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
              aria-label="Registration verification method"
              className="grid grid-cols-2 gap-1.5 p-1 rounded-lg bg-[#EFEFED] border border-[#E2E4E0]"
            >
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
              <div>
                <label
                  htmlFor="signup-name"
                  className="block text-xs font-semibold text-[#111312] mb-1.5"
                >
                  Full name
                </label>
                <div className="relative">
                  <User className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#6E7571]" />
                  <input
                    id="signup-name"
                    type="text"
                    autoComplete="name"
                    value={fullName}
                    onChange={(e) => {
                      setFullName(e.target.value);
                      if (nameError) validateName(e.target.value);
                    }}
                    onBlur={() => validateName(fullName)}
                    placeholder="Full name"
                    className={`input-editorial pl-9 pr-3 py-2.5 text-sm font-medium ${
                      nameError ? "border-[#B42318]" : ""
                    }`}
                    autoFocus
                    required
                  />
                </div>
                {nameError && (
                  <p className="mt-1 text-xs text-[#B42318] font-medium">
                    {nameError}
                  </p>
                )}
              </div>

              {channel === "phone" ? (
                <>
                  <div>
                    <label
                      htmlFor="signup-phone"
                      className="block text-xs font-semibold text-[#111312] mb-1.5"
                    >
                      Mobile number
                    </label>
                    <div className="flex gap-2 items-stretch">
                      <div className="w-28 sm:w-32 shrink-0">
                        <select
                          id="signup-country-code"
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
                          id="signup-phone"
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
                          required
                        />
                      </div>
                    </div>
                    {phoneError && (
                      <p className="mt-1 text-xs text-[#B42318] font-medium flex items-center gap-1">
                        <AlertCircle className="h-3.5 w-3.5" />
                        {phoneError}
                      </p>
                    )}
                  </div>

                  <div>
                    <label
                      htmlFor="signup-optional-email"
                      className="block text-xs font-semibold text-[#111312] mb-1.5"
                    >
                      Email address <span className="text-[#6E7571] font-normal">(optional)</span>
                    </label>
                    <div className="relative">
                      <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#6E7571]" />
                      <input
                        id="signup-optional-email"
                        type="email"
                        autoComplete="email"
                        value={email}
                        onChange={(e) => {
                          setEmail(e.target.value);
                          if (emailError) validateEmail(e.target.value, false);
                        }}
                        onBlur={() => validateEmail(email, false)}
                        placeholder="name@example.com"
                        className={`input-editorial pl-9 pr-3 py-2.5 text-sm font-medium ${
                          emailError ? "border-[#B42318]" : ""
                        }`}
                      />
                    </div>
                    {emailError && (
                      <p className="mt-1 text-xs text-[#B42318] font-medium flex items-center gap-1">
                        <AlertCircle className="h-3.5 w-3.5" />
                        {emailError}
                      </p>
                    )}
                  </div>
                </>
              ) : (
                <div>
                  <label
                    htmlFor="signup-email"
                    className="block text-xs font-semibold text-[#111312] mb-1.5"
                  >
                    Email address
                  </label>
                  <div className="relative">
                    <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#6E7571]" />
                    <input
                      id="signup-email"
                      type="email"
                      autoComplete="email"
                      value={email}
                      onChange={(e) => {
                        setEmail(e.target.value);
                        if (emailError) validateEmail(e.target.value, true);
                      }}
                      onBlur={() => validateEmail(email, true)}
                      placeholder="name@example.com"
                      className={`input-editorial pl-9 pr-3 py-2.5 text-sm font-medium ${
                        emailError ? "border-[#B42318]" : ""
                      }`}
                      required
                    />
                  </div>
                  {emailError && (
                    <p className="mt-1 text-xs text-[#B42318] font-medium flex items-center gap-1">
                      <AlertCircle className="h-3.5 w-3.5" />
                      {emailError}
                    </p>
                  )}
                </div>
              )}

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
                      : "Sending code to email..."}
                  </>
                ) : (
                  <>
                    Send verification code
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </button>

              <div className="flex items-center justify-between pt-2 text-xs text-[#4B524E]">
                <span>Already registered?</span>
                <Link
                  href={
                    nextPath !== "/"
                      ? `/login?next=${encodeURIComponent(nextPath)}`
                      : "/login"
                  }
                  className="font-semibold text-[#14533C] hover:underline"
                >
                  Sign In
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
                    {channel === "phone" ? "Change mobile number" : "Edit details"}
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
                      ) : dispatchedInfo.is_delivered_live ? (
                        <Send className="h-4 w-4 text-[#14533C]" />
                      ) : (
                        <Terminal className="h-4 w-4 text-[#4B524E]" />
                      )}
                      <span className="text-xs font-semibold text-[#111312]">
                        {dispatchedInfo.title}
                      </span>
                    </div>
                    {dispatchedInfo.channel === "phone" ? (
                      dispatchedInfo.is_delivered_live ? (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#ECF3F0] text-[#14533C] inline-flex items-center gap-1">
                          <ShieldCheck className="h-3 w-3" /> {dispatchedInfo.badge_text}
                        </span>
                      ) : (
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-md bg-[#EFEFED] text-[#4B524E]">
                          {dispatchedInfo.badge_text}
                        </span>
                      )
                    ) : dispatchedInfo.is_delivered_live ? (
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
                    Creating account...
                  </>
                ) : (
                  <>
                    <ShieldCheck className="h-4 w-4" />
                    Verify & Create Account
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
                <Mail className="h-3.5 w-3.5" />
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

export default function SignUpPage() {
  return (
    <Suspense
      fallback={
        <div className="p-10 text-center text-xs text-[#4B524E]">
          Loading registration...
        </div>
      }
    >
      <SignUpContent />
    </Suspense>
  );
}
