import type { Metadata } from "next";
import AboutPageView from "@/components/about/AboutPageView";
import "./about.css";

export const metadata: Metadata = {
  title: "About",
  description:
    "StruvoCivil brings Architecture, Structural, MEPF, and Civil & Infra into one connected 2D, 3D, and real-site workspace.",
};

export default function AboutPage() {
  return <AboutPageView />;
}
