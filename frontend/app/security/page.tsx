import type { Metadata } from "next";
import SecurityPageView from "@/components/security/SecurityPageView";
import "@/components/public/public-pages.css";

export const metadata: Metadata = {
  title: "Security & Trust",
  description:
    "How StruvoCivil handles authentication, validated file ingestion, browser storage, and transparent engineering readiness checks.",
};

export default function SecurityPage() {
  return <SecurityPageView />;
}
