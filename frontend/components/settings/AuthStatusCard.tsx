"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Building2, LogIn, LogOut, User } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { authRequired, clearAuthToken } from "@/lib/api";
import { toast } from "@/lib/toast";
import { useAuthUser } from "@/lib/useAuthUser";
import { readBillingProfile, writeBillingProfile } from "@/lib/user-preferences";

export default function AuthStatusCard() {
  const router = useRouter();
  const { user, loading, reload } = useAuthUser();
  const [companyName, setCompanyName] = useState("");
  const [taxId, setTaxId] = useState("");

  useEffect(() => {
    const profile = readBillingProfile();
    setCompanyName(profile.companyName);
    setTaxId(profile.taxId);
  }, []);

  function logout() {
    clearAuthToken();
    if (authRequired()) {
      router.push("/login");
    } else {
      reload();
    }
  }

  function saveBillingProfile(event: React.FormEvent) {
    event.preventDefault();
    writeBillingProfile({
      displayName: user?.name ?? "",
      companyName: companyName.trim(),
      taxId: taxId.trim().toUpperCase(),
    });
    toast("Billing profile saved", { variant: "success" });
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
    <Card className="flex h-full flex-col rounded-2xl border-border bg-white shadow-xs">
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
                  : "Dev mode — mock user"}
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
                onChange={(e) => setCompanyName(e.target.value)}
                className="mt-1 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 text-xs text-foreground outline-none transition focus:border-primary focus:bg-white"
              />
            </label>
            <label className="block text-[11px] font-medium text-muted-foreground">
              GSTIN / Tax ID (optional)
              <input
                type="text"
                maxLength={32}
                placeholder="e.g. 29ABCDE1234F1Z5"
                value={taxId}
                onChange={(e) => setTaxId(e.target.value)}
                className="mt-1 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 font-mono text-xs uppercase text-foreground outline-none transition focus:border-primary focus:bg-white"
              />
            </label>
          </div>
          <div className="flex items-center justify-between pt-1">
            <span className="text-[11px] text-muted-foreground">Used on future GST / VAT receipts</span>
            <Button type="submit" variant="outline" size="sm" className="h-8 rounded-xl px-3 text-xs">
              Save details
            </Button>
          </div>
        </form>

        <div className="flex items-center justify-between border-t border-border pt-3">
          <span className="text-xs text-muted-foreground">
            {loading
              ? "\u00A0"
              : user
                ? `Signed in as ${user.role}`
                : "Sign in to sync projects and settings"}
          </span>
          {user ? (
            <Button type="button" variant="outline" size="sm" onClick={logout} className="h-8 rounded-xl text-xs">
              <LogOut className="mr-1.5 h-3.5 w-3.5" />
              Sign out
            </Button>
          ) : (
            <Link
              href="/login"
              className="inline-flex h-8 items-center gap-1.5 rounded-xl border border-border bg-white px-3 text-xs font-medium text-foreground transition-colors hover:bg-surface-hover"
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
