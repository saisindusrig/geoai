"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import "./login.css";
import { ArrowLeft, ArrowUpRight, Download, Eye, EyeOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FormField } from "@/components/ui/form-field";
import BrandWordmark from "@/components/landing/BrandWordmark";
import { api, authRequired, clearAuthToken, formatApiErrorMessage, setAuthToken } from "@/lib/api";
import {
  isEmailVerificationError,
  isValidEmail,
  passwordStrength,
  validateRegistration,
} from "@/lib/auth-validation";
import { toast } from "@/lib/toast";
import { safeAuthReturnPath } from "@/lib/auth-routes";
import {
  assertSession,
  browserFirebaseConfiguration,
  firebaseGoogleSignIn,
  firebaseGoogleSignInAllowed,
  firebasePasswordSignInAllowed,
  firebaseRecoverPassword,
  firebaseRegister,
  firebaseResendVerification,
  firebaseSignIn,
  firebaseSignInAllowed,
  firebaseSignOut,
  isAuthConfiguration,
  passwordSignInAllowed,
  sessionRevision,
  signInPreparation,
  type AuthConfiguration,
} from "@/lib/firebase-auth";

type AuthResponse = {
  access_token: string;
};

type ViewMode = "login" | "register" | "forgot";

function errorMessageFrom(err: unknown): string {
  if (err && typeof err === "object") {
    const record = err as { message?: unknown; detail?: unknown };
    if (typeof record.detail === "string" && record.detail.trim()) return record.detail;
    if (typeof record.message === "string" && record.message.trim()) return record.message;
  }
  return "";
}

async function fetchConfiguration(): Promise<AuthConfiguration> {
  const value = await api.get<unknown>("/api/auth/config");
  if (!isAuthConfiguration(value)) throw new Error("Invalid authentication configuration");
  return value;
}

export default function LoginPageInner() {
  const reducedMotion = useReducedMotion();
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextPath = safeAuthReturnPath(searchParams.get("next"));
  const forWindows = nextPath === "/download/windows";
  const [mode, setMode] = useState<ViewMode>(
    searchParams.get("mode") === "register" ? "register" : "login",
  );
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [resending, setResending] = useState(false);
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const formErrorId = "login-form-error";
  const [configuration, setConfiguration] = useState<AuthConfiguration | null>(null);
  const [configurationError, setConfigurationError] = useState(false);

  const loadConfiguration = async () => {
    try {
      const value = await fetchConfiguration();
      setConfigurationError(false);
      setConfiguration(value);
    } catch {
      setConfiguration(null);
      setConfigurationError(true);
    }
  };

  useEffect(() => {
    let active = true;
    void fetchConfiguration()
      .then((value) => {
        if (active) {
          setConfiguration(value);
          setConfigurationError(false);
        }
      })
      .catch(() => {
        if (active) setConfigurationError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const passwordAllowed = passwordSignInAllowed(configuration);
  const firebaseAllowed = firebaseSignInAllowed(configuration);
  const googleAllowed = firebaseGoogleSignInAllowed(configuration);
  const firebasePasswordAllowed = firebasePasswordSignInAllowed(configuration);
  const registrationAllowed = configuration?.registration_allowed !== false;
  const recoveryEnabled = firebaseAllowed && firebasePasswordAllowed && browserFirebaseConfiguration().recovery;
  const effectiveMode: ViewMode =
    mode === "forgot" && recoveryEnabled
      ? "forgot"
      : mode === "register" && registrationAllowed && (passwordAllowed || firebasePasswordAllowed)
        ? "register"
        : "login";
  const showTabs = effectiveMode !== "forgot" && (passwordAllowed || firebasePasswordAllowed) && registrationAllowed;
  const strength = passwordStrength(password);
  const passwordMismatch = effectiveMode === "register" && confirmPassword.length > 0 && password !== confirmPassword;
  const passwordHint =
    firebasePasswordAllowed && !registrationAllowed
      ? "Use your administrator-approved account password"
      : effectiveMode === "register" && password.length === 0
        ? "Minimum 8 characters"
        : undefined;

  function switchMode(next: ViewMode) {
    setMode(next);
    setError(null);
    setNotice(null);
    setNeedsVerification(false);
    if (next !== "register") {
      setConfirmPassword("");
    }
  }

  async function signInFirebase(provider: "google" | "password") {
    setError(null);
    setNotice(null);
    setNeedsVerification(false);
    setLoading(true);
    let backendCheck = false;
    let expected: number | undefined;
    try {
      if (provider === "google") await firebaseGoogleSignIn();
      else await firebaseSignIn(email, password);
      backendCheck = true;
      expected = sessionRevision();
      await api.get("/api/auth/me");
      assertSession(expected);
      router.replace(nextPath);
    } catch (err) {
      if (expected !== undefined && expected === sessionRevision()) {
        try {
          await firebaseSignOut();
        } catch {
          /* Local authority is already cleared. */
        }
      }
      const status = err && typeof err === "object" && "status" in err ? err.status : undefined;
      const rawMsg = errorMessageFrom(err);
      if (backendCheck && status === 403 && isEmailVerificationError(rawMsg)) {
        setNeedsVerification(provider === "password");
        setError("Please verify your email address before signing in. Check your inbox for the verification link.");
      } else {
        setError(
          backendCheck
            ? status === 403
              ? "Access denied. This Firebase account is not approved for StruvoCivil. Contact your administrator."
              : "Workspace access could not be verified. Sign in again or contact your administrator."
            : err instanceof Error
              ? err.message
              : "Sign-in unavailable. Try again later.",
        );
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleResendVerification() {
    if (!email.trim() || !password) {
      setError("Enter your email and password, then click Resend verification email.");
      return;
    }
    setError(null);
    setNotice(null);
    setResending(true);
    try {
      await firebaseResendVerification(email, password);
      setNeedsVerification(false);
      setNotice("Verification email sent. Open the link in your inbox, then sign in.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resend verification email. Try again later.");
    } finally {
      setResending(false);
    }
  }

  async function handleForgotSubmit(e: FormEvent) {
    e.preventDefault();
    if (!isValidEmail(email)) {
      setError("Enter a valid email address.");
      return;
    }
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      await firebaseRecoverPassword(email.trim());
      setNotice("If an account exists for that email, a password reset link has been sent.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Account recovery is unavailable.");
    } finally {
      setLoading(false);
    }
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!passwordAllowed && !firebasePasswordAllowed) return;
    if (effectiveMode === "register") {
      const validationError = validateRegistration({ name, email, password, confirmPassword });
      if (validationError) {
        setError(validationError);
        return;
      }
    }
    if (firebasePasswordAllowed) {
      if (effectiveMode === "register") {
        setError(null);
        setNotice(null);
        setNeedsVerification(false);
        setLoading(true);
        try {
          const result = await firebaseRegister(email, password, name);
          setMode("login");
          setPassword("");
          setConfirmPassword("");
          setNotice(
            result.verificationSent
              ? "Account created. Check your inbox to verify your email address, then sign in."
              : "Account created, though we could not send the verification email yet. Try signing in or request a new link.",
          );
        } catch (err) {
          setError(err instanceof Error ? err.message : "Registration unavailable. Try again later.");
        } finally {
          setLoading(false);
        }
        return;
      }
      await signInFirebase("password");
      return;
    }
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      const path = effectiveMode === "login" ? "/api/auth/login" : "/api/auth/register";
      const body =
        effectiveMode === "login"
          ? { email: email.trim(), password }
          : { name: name.trim(), email: email.trim(), password };
      const res = await api.post<AuthResponse>(path, body);
      setAuthToken(res.access_token);
      toast(effectiveMode === "login" ? "Signed in successfully" : "Account created successfully", { variant: "success" });
      router.replace(nextPath);
    } catch (err) {
      setError(formatApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="auth-page">
      <main className="auth-center-stage">
        <motion.div
          initial={reducedMotion ? false : { opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={reducedMotion ? { duration: 0 } : { duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
          className="auth-rail-body"
        >
          <div className="auth-brand-wrap">
            <Link href="/" aria-label="StruvoCivil home" className="auth-brand-link">
              <BrandWordmark variant="compact" size="nav" animate="enter" />
            </Link>
          </div>
          {effectiveMode === "forgot" ? (
            <>
              <button type="button" className="auth-back-link" onClick={() => switchMode("login")}>
                <ArrowLeft size={14} aria-hidden="true" />
                Back to sign in
              </button>
              <div className="auth-form-heading">
                <h1 className="auth-title">Reset password</h1>
                <p className="auth-subtitle">Enter your account email and we will send a password reset link.</p>
              </div>
              {notice && (
                <div role="status" className="auth-notice-box">
                  {notice}
                </div>
              )}
              {error && (
                <div id={formErrorId} role="alert" className="auth-error-box">
                  {error}
                </div>
              )}
              <form onSubmit={handleForgotSubmit} className="auth-form" aria-describedby={error ? formErrorId : undefined}>
                <FormField label="Email" htmlFor="reset-email">
                  <input
                    id="reset-email"
                    type="email"
                    required
                    className="auth-input"
                    placeholder="name@company.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    autoComplete="email"
                  />
                </FormField>
                <Button type="submit" size="lg" className="auth-submit-button" disabled={loading}>
                  {loading ? "Please wait…" : "Send reset link"}
                </Button>
              </form>
            </>
          ) : (
            <>
              <div className="auth-form-heading">
                <h1 className="auth-title">
                  {effectiveMode === "register" ? "Create your account" : forWindows ? "StruvoCivil for Windows" : "Welcome back"}
                </h1>
                <p className="auth-subtitle">
                  {forWindows
                    ? effectiveMode === "register"
                      ? "Create an account to download StruvoCivil for Windows."
                      : "Sign in and your download will start automatically."
                    : effectiveMode === "register"
                      ? "Start designing site-aware 3D infrastructure and BOQs."
                      : authRequired()
                        ? "Sign in to access your projects and 3D workspace."
                        : "Sign in to return to your saved workspaces."}
                </p>
              </div>

              {showTabs && (
                <div className="auth-underline-tabs" role="tablist" aria-label="Authentication mode">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={effectiveMode === "login"}
                    className={effectiveMode === "login" ? "is-active" : ""}
                    onClick={() => switchMode("login")}
                  >
                    Sign in
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={effectiveMode === "register"}
                    className={effectiveMode === "register" ? "is-active" : ""}
                    onClick={() => switchMode("register")}
                  >
                    Create account
                  </button>
                </div>
              )}

              {((!passwordAllowed && !firebaseAllowed) || configurationError) && (
                <div className="auth-status-box" role="status" aria-label="Authentication mode">
                  {configurationError
                    ? "Authentication configuration unavailable. No sign-in was attempted."
                    : firebaseAllowed
                      ? "Firebase sign-in · in-memory session. Access requires a verified, linked backend identity."
                      : signInPreparation(configuration)}
                  {configurationError && (
                    <button type="button" className="auth-inline-retry" onClick={() => void loadConfiguration()}>
                      Retry configuration
                    </button>
                  )}
                </div>
              )}

              {passwordAllowed && !registrationAllowed && (
                <p className="auth-reg-note">Account registration is unavailable. Existing account sign-in remains available.</p>
              )}

              {googleAllowed && (
                <div className="auth-google-block">
                  <Button
                    type="button"
                    variant="outline"
                    size="lg"
                    className="auth-provider-button"
                    disabled={loading || resending}
                    onClick={() => void signInFirebase("google")}
                  >
                    <svg viewBox="0 0 24 24" className="size-4 shrink-0" aria-hidden="true">
                      <path fill="#4285F4" d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47a5.53 5.53 0 0 1-2.4 3.63v3.02h3.88c2.27-2.09 3.54-5.17 3.54-8.89Z" />
                      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.94-2.91l-3.88-3.02c-1.08.72-2.45 1.16-4.06 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.11A12 12 0 0 0 12 24Z" />
                      <path fill="#FBBC05" d="M5.28 14.27A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.55.38-2.27V6.62H1.29A12 12 0 0 0 0 12c0 1.94.46 3.77 1.29 5.38l3.99-3.11Z" />
                      <path fill="#EA4335" d="M12 4.77c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.29 6.62l3.99 3.11c.95-2.85 3.6-4.96 6.72-4.96Z" />
                    </svg>
                    {loading ? "Please wait…" : "Continue with Google"}
                  </Button>
                  {firebasePasswordAllowed && (
                    <div className="auth-divider" aria-hidden="true">
                      <span>or</span>
                    </div>
                  )}
                </div>
              )}

              {notice && (
                <div role="status" className="auth-notice-box">
                  {notice}
                </div>
              )}

              {error && (
                <div id={formErrorId} role="alert" className="auth-error-box">
                  <p>{error}</p>
                  {needsVerification && firebasePasswordAllowed && (
                    <button
                      type="button"
                      className="auth-inline-action"
                      disabled={resending}
                      onClick={() => void handleResendVerification()}
                    >
                      {resending ? "Sending…" : "Resend verification email"}
                    </button>
                  )}
                </div>
              )}

              {configuration?.mode === "fresh_preview" && (
                <div className="auth-form" aria-label="Inactive preview sign-in">
                  <Button type="button" variant="outline" size="lg" className="auth-provider-button" disabled>
                    Continue with Google
                  </Button>
                  <div className="auth-divider">
                    <span>unavailable in this preview</span>
                  </div>
                  <FormField label="Email" htmlFor="preview-email">
                    <input id="preview-email" type="email" disabled className="auth-input" />
                  </FormField>
                  <FormField label="Password" htmlFor="preview-password">
                    <input id="preview-password" type="password" disabled className="auth-input" />
                  </FormField>
                  <Button type="button" size="lg" className="auth-submit-button" disabled>
                    Sign in
                  </Button>
                </div>
              )}

              {(passwordAllowed || firebasePasswordAllowed) && (
                <form
                  onSubmit={onSubmit}
                  className="auth-form"
                  aria-describedby={error ? formErrorId : undefined}
                >
                  {effectiveMode === "register" && (
                    <FormField label="Name" htmlFor="name">
                      <input
                        id="name"
                        className="auth-input"
                        placeholder="Your full name"
                        required
                        minLength={2}
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        autoComplete="name"
                      />
                    </FormField>
                  )}

                  <FormField label="Email" htmlFor="email">
                    <input
                      id="email"
                      type="email"
                      required
                      className="auth-input"
                      placeholder="name@company.com"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      autoComplete="email"
                    />
                  </FormField>

                  <div className="auth-field-group">
                    <div className="auth-label-row">
                      <label htmlFor="password">Password</label>
                      {effectiveMode === "login" && recoveryEnabled && (
                        <button
                          type="button"
                          className="auth-forgot-link"
                          onClick={() => switchMode("forgot")}
                        >
                          Forgot password?
                        </button>
                      )}
                    </div>
                    <div className="relative">
                      <input
                        id="password"
                        type={showPassword ? "text" : "password"}
                        required
                        minLength={8}
                        className="auth-input auth-input-password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        autoComplete={effectiveMode === "login" ? "current-password" : "new-password"}
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((value) => !value)}
                        className="auth-password-toggle"
                        aria-label={showPassword ? "Hide password" : "Show password"}
                        title={showPassword ? "Hide password" : "Show password"}
                      >
                        {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                      </button>
                    </div>
                    {passwordHint && <p className="auth-hint">{passwordHint}</p>}
                    {effectiveMode === "register" && password.length > 0 && (
                      <div className="auth-strength" aria-live="polite">
                        <div className="auth-strength-bars" aria-hidden="true">
                          {[1, 2, 3, 4].map((step) => (
                            <span
                              key={step}
                              className={step <= strength.score ? `is-filled is-level-${strength.score}` : ""}
                            />
                          ))}
                        </div>
                        <span className={`auth-strength-label is-level-${strength.score}`}>
                          {strength.label}
                        </span>
                      </div>
                    )}
                  </div>

                  {effectiveMode === "register" && (
                    <FormField
                      label="Confirm password"
                      htmlFor="confirm-password"
                      error={passwordMismatch ? "Passwords do not match." : undefined}
                    >
                      <div className="relative">
                        <input
                          id="confirm-password"
                          type={showConfirmPassword ? "text" : "password"}
                          required
                          minLength={8}
                          className="auth-input auth-input-password"
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          autoComplete="new-password"
                        />
                        <button
                          type="button"
                          onClick={() => setShowConfirmPassword((value) => !value)}
                          className="auth-password-toggle"
                          aria-label={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                          title={showConfirmPassword ? "Hide confirm password" : "Show confirm password"}
                        >
                          {showConfirmPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                        </button>
                      </div>
                    </FormField>
                  )}

                  <Button type="submit" size="lg" className="auth-submit-button" disabled={loading || resending}>
                    {loading ? "Please wait…" : effectiveMode === "register" ? "Register" : forWindows ? (
                      <><Download size={16} aria-hidden="true" /> Sign in and download</>
                    ) : "Sign in"}
                  </Button>
                </form>
              )}

              {!forWindows && !authRequired() && configuration?.mode === "local_development" && (
                <p className="auth-dev-skip">
                  <Link href="/dashboard" onClick={() => clearAuthToken()}>
                    Continue to dashboard
                  </Link>
                </p>
              )}
            </>
          )}
        </motion.div>

        <footer className="auth-rail-footer">
          <Link href="/privacy">
            Privacy &amp; data use <ArrowUpRight size={12} aria-hidden="true" />
          </Link>
        </footer>
      </main>
    </div>
  );
}
