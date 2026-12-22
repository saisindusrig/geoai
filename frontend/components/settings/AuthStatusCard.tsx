"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Building2,
  CheckCircle2,
  CloudOff,
  KeyRound,
  Loader2,
  LogIn,
  LogOut,
  ShieldCheck,
  User,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, authRequired, clearAuthToken } from "@/lib/api";
import {
  browserFirebaseConfiguration,
  firebaseMode,
  firebaseRecoverPassword,
  firebaseSessionInfo,
  firebaseSignOut,
} from "@/lib/firebase-auth";
import { toast } from "@/lib/toast";
import { useAuthUser } from "@/lib/useAuthUser";
import { useBillingProfile } from "@/lib/user-preferences";

function providerLabel(providerId: string | null, isFirebase: boolean): string {
  if (!isFirebase) return "Standard account";
  if (providerId === "google.com") return "Google";
  if (providerId === "password") return "Email & password";
  return "Firebase";
}

export default function AuthStatusCard() {
  const router = useRouter();
  const { user, loading, reload } = useAuthUser();
  const { profile, saveProfile, syncState } = useBillingProfile();
  const [companyNameOverride, setCompanyNameOverride] = useState<string | null>(null);
  const [taxIdOverride, setTaxIdOverride] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [revoking, setRevoking] = useState(false);
  const [sendingReset, setSendingReset] = useState(false);
  const [confirmLogoutAll, setConfirmLogoutAll] = useState(false);
  const companyName = companyNameOverride ?? profile.companyName;
  const taxId = taxIdOverride ?? profile.taxId;
  const isFirebase = firebaseMode();
  const sessionInfo = firebaseSessionInfo();
  const canSendReset =
    isFirebase &&
    browserFirebaseConfiguration().recovery &&
    sessionInfo.providerId === "password" &&
    Boolean(sessionInfo.email || user?.email);

  async function logout() {
    if (isFirebase) {
      try {
        await firebaseSignOut();
      } catch {
        toast("Local session cleared.", { variant: "default" });
      }
      router.push("/login");
      return;
    }
    clearAuthToken();
    if (authRequired()) {
      router.push("/login");
    } else {
      reload();
    }
  }

  async function logoutAllDevices() {
    setRevoking(true);
    try {
      await api.post("/api/auth/logout-all", {});
      toast("Signed out of all devices.", { variant: "success" });
    } catch {
      toast("Could not reach server to revoke other devices; clearing this session.", { variant: "error" });
    } finally {
      setRevoking(false);
      setConfirmLogoutAll(false);
      await logout();
    }
  }

  async function sendPasswordReset() {
    const targetEmail = sessionInfo.email || user?.email;
    if (!targetEmail) return;
    setSendingReset(true);
    try {
      await firebaseRecoverPassword(targetEmail);
      toast("If password reset is enabled for this account, check your inbox.", { variant: "success" });
    } catch {
      toast("Password reset is unavailable right now.", { variant: "error" });
    } finally {
      setSendingReset(false);
    }
  }

  async function saveBillingProfile(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    try {
      const result = await saveProfile({
        displayName: user?.name ?? profile.displayName ?? "",
        companyName: companyName.trim(),
        taxId: taxId.trim().toUpperCase(),
      });
      setCompanyNameOverride(null);
      setTaxIdOverride(null);
      toast(
        result.synced ? "Billing profile saved & synced" : "Billing profile saved locally",
        { variant: result.synced ? "success" : undefined },
      );
    } finally {
      setSaving(false);
    }
  }

  const initials = user
    ? user.name
        .split(/\s+/)
        .filter(Boolean)
        .map((w) => w[0])
        .join("")
        .slice(0, 2)
        .toUpperCase()
    : "";

  return (
    <Card className="flex h-full flex-col rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
      <CardHeader className="flex-row items-center gap-3 space-y-0">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full border border-primary/25 bg-primary/10 text-sm font-semibold text-primary">
          {initials || <User className="h-5 w-5" />}
        </div>
        <div className="min-w-0 flex-1">
          <CardTitle className="truncate">{user ? user.name : "Account"}</CardTitle>
          <CardDescription className="truncate">
            {loading
              ? "Checking session…"
              : user
                ? user.email
                : authRequired()
                  ? "Not signed in"
                  : "Dev mode (mock user)"}
          </CardDescription>
        </div>
        {user?.role === "admin" && <Badge variant="primary">Admin</Badge>}
      </CardHeader>

      <CardContent className="flex flex-1 flex-col justify-between gap-4 border-t border-border pt-4">
        <form onSubmit={saveBillingProfile} className="space-y-3">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground-secondary">
            <Building2 className="size-3.5 text-primary" />
            Organization &amp; invoice details
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            <label className="block text-[11px] font-medium text-muted-foreground">
              Firm / Company name
              <input
                type="text"
                maxLength={120}
                placeholder="e.g. Apex Civil Consultants"
                value={companyName}
                onChange={(e) => setCompanyNameOverride(e.target.value)}
                className="mt-1 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 text-xs text-foreground outline-none transition focus:border-primary focus:bg-white dark:bg-[#18191C] dark:focus:bg-[#1E2024]"
              />
            </label>
            <label className="block text-[11px] font-medium text-muted-foreground">
              GSTIN / Tax ID (optional)
              <input
                type="text"
                maxLength={32}
                placeholder="e.g. 29ABCDE1234F1Z5"
                value={taxId}
                onChange={(e) => setTaxIdOverride(e.target.value)}
                className="mt-1 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 font-mono text-xs uppercase text-foreground outline-none transition focus:border-primary focus:bg-white dark:bg-[#18191C] dark:focus:bg-[#1E2024]"
              />
            </label>
          </div>
          <div className="flex items-center justify-between pt-1">
            <span className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
              {syncState === "saving" ? (
                <>
                  <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                  Saving to account…
                </>
              ) : syncState === "synced" ? (
                <>
                  <CheckCircle2 className="size-3 text-emerald-600 dark:text-[#4ADE80]" aria-hidden="true" />
                  Synced · used on future receipts
                </>
              ) : syncState === "error" ? (
                <>
                  <CloudOff className="size-3 text-rose-600 dark:text-[#FCA5A5]" aria-hidden="true" />
                  Sync failed · saved locally
                </>
              ) : (
                "Used on future GST / VAT receipts"
              )}
            </span>
            <Button type="submit" variant="outline" size="sm" disabled={saving} className="h-8 rounded-xl px-3 text-xs">
              {saving ? "Saving…" : "Save details"}
            </Button>
          </div>
        </form>

        {user && (
          <div className="space-y-2.5 border-t border-border pt-3">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-foreground-secondary">
                <ShieldCheck className="size-3.5 text-primary" />
                Account security
              </span>
              <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                <span>{providerLabel(sessionInfo.providerId, isFirebase)}</span>
                {isFirebase && (
                  <Badge variant={sessionInfo.emailVerified ? "default" : "outline"}>
                    {sessionInfo.emailVerified ? "Verified" : "Unverified"}
                  </Badge>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {canSendReset && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={sendingReset}
                  onClick={() => void sendPasswordReset()}
                  className="h-8 rounded-xl text-xs"
                >
                  <KeyRound className="mr-1.5 h-3.5 w-3.5" />
                  {sendingReset ? "Sending…" : "Send password reset"}
                </Button>
              )}

              {confirmLogoutAll ? (
                <div className="flex items-center gap-1.5">
                  <Button
                    type="button"
                    variant="destructive"
                    size="sm"
                    disabled={revoking}
                    onClick={() => void logoutAllDevices()}
                    className="h-8 rounded-xl text-xs"
                  >
                    {revoking ? "Revoking…" : "Confirm sign out all"}
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={revoking}
                    onClick={() => setConfirmLogoutAll(false)}
                    className="h-8 rounded-xl text-xs"
                  >
                    Cancel
                  </Button>
                </div>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => setConfirmLogoutAll(true)}
                  className="h-8 rounded-xl text-xs"
                >
                  Sign out all devices
                </Button>
              )}
            </div>
          </div>
        )}

        <div className="flex items-center justify-between border-t border-border pt-3">
          <span className="text-xs text-muted-foreground">
            {loading
              ? "\u00A0"
              : user
                ? `Signed in as ${user.role}`
                : "Sign in to sync projects and settings"}
          </span>
          {user ? (
            <Button type="button" variant="outline" size="sm" onClick={() => void logout()} className="h-8 rounded-xl text-xs">
              <LogOut className="mr-1.5 h-3.5 w-3.5" />
              Sign out
            </Button>
          ) : (
            <Link
              href="/login"
              className="inline-flex h-8 items-center gap-1.5 rounded-xl border border-border bg-white px-3 text-xs font-medium text-foreground transition-colors hover:bg-surface-hover dark:bg-[#25272B]"
            >
              <LogIn className="h-3.5 w-3.5" />
              Sign in
            </Link>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
