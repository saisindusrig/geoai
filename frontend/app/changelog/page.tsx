import type { Metadata } from "next";
import ChangelogPageView from "@/components/changelog/ChangelogPageView";
import "@/components/public/public-pages.css";

export const metadata: Metadata = {
  title: "Release Notes",
  description:
    "Overview of shipped public website capabilities, 3D modeling workflows, multi-format exports, and verification safeguards in StruvoCivil.",
};

export default function ChangelogPage() {
  return <ChangelogPageView />;
}
