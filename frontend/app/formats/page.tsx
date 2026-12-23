import type { Metadata } from "next";
import FormatsPageView from "@/components/formats/FormatsPageView";
import "@/components/public/public-pages.css";

export const metadata: Metadata = {
  title: "Formats & Standards",
  description:
    "Reference guide for StruvoCivil's export deliverables (GLB, PDF, CSV, GeoJSON, STEP, IFC4), input file handling, and code-coverage labels.",
};

export default function FormatsPage() {
  return <FormatsPageView />;
}
