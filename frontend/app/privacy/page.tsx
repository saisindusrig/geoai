import type { Metadata } from "next";
import PrivacyPolicyView from "@/components/privacy/PrivacyPolicyView";
import "./privacy.css";

export const metadata: Metadata = {
  title: "Privacy",
  description: "How StruvoCivil handles project, map, and planning data.",
};

export default function PrivacyPage() {
  return <PrivacyPolicyView />;
}
