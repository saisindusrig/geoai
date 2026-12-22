"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { getAuthToken } from "@/lib/api";
import { loginPath } from "@/lib/auth-routes";
import { downloadFile } from "@/lib/download";
import { firebaseMode, firebaseSignedIn } from "@/lib/firebase-auth";

export default function WindowsDownloadPage() {
  const router = useRouter();
  const [status, setStatus] = useState<"pending" | "ready" | "failed">("pending");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (process.env.NODE_ENV === "production") {
      router.replace("/");
      return;
    }
    if (!(firebaseMode() ? firebaseSignedIn() : getAuthToken())) {
      router.replace(loginPath("/download/windows"));
      return;
    }

    const controller = new AbortController();
    const { signal } = controller;
    void downloadFile("/download/windows/file", "StruvoCivil-Setup.exe", signal).then(
      () => { if (!signal.aborted) setStatus("ready"); },
      () => { if (!signal.aborted) setStatus("failed"); },
    );
    return () => controller.abort();
  }, [attempt, router]);

  return (
    <section className="flex min-h-dvh flex-col items-center justify-center gap-5 px-6 text-center">
      <Download className="text-primary" size={36} aria-hidden="true" />
      <h1 className="text-2xl font-semibold">StruvoCivil for Windows</h1>
      <p role="status" className="text-muted-foreground">
        {status === "pending" ? "Preparing your installer…" : status === "ready"
          ? "Your download has started. Open the installer from your browser’s downloads."
          : "Your download couldn’t start. Please try again."}
      </p>
      {status !== "pending" && (
        <button className="rounded-lg bg-primary px-5 py-3 font-semibold text-primary-foreground"
          onClick={() => { setStatus("pending"); setAttempt(value => value + 1); }}>
          {status === "failed" ? "Try again" : "Download again"}
        </button>
      )}
      <Link href="/dashboard" className="text-primary underline">Go to projects</Link>
    </section>
  );
}
