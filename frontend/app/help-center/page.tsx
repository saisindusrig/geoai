import type { Metadata } from "next";
import PublicHelpCenter from "@/components/help/PublicHelpCenter";
import "./help-center.css";

export const metadata: Metadata = {
  title: "Help Center",
  description:
    "Public guides, supported file formats, readiness statuses, exports, and common questions for StruvoCivil website visitors — no login required.",
};

export default function HelpCenterPage() {
  return <PublicHelpCenter />;
}
