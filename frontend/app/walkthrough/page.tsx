import type { Metadata } from "next";
import WalkthroughPageView from "@/components/walkthrough/WalkthroughPageView";
import "./walkthrough.css";

export const metadata: Metadata = {
  title: "Walkthrough",
  description:
    "Watch the StruvoCivil product walkthrough and inspect 3D terrain modeling, Section & X-Ray cutaways, and synchronized preliminary BOQs without signing in.",
};

export default function WalkthroughPage() {
  return <WalkthroughPageView />;
}
