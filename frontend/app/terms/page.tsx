import type { Metadata } from "next";
import TermsPageView from "@/components/terms/TermsPageView";
import "@/components/public/public-pages.css";

export const metadata: Metadata = {
  title: "Terms of Use",
  description:
    "Terms covering StruvoCivil's public website, signed-in workspace, uploaded files, and engineering review requirements.",
};

export default function TermsPage() {
  return <TermsPageView />;
}
