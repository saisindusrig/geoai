import type { Metadata } from "next";
import BrandLogo from "@/components/brand/BrandLogo";

export const metadata: Metadata = {
  title: "About",
  description: "Learn how StruvoCivil supports early-stage civil and structural design on real terrain.",
};

export default function AboutPage() {
  return (
    <article className="mx-auto grid w-full max-w-5xl items-center gap-8 px-6 py-12 md:grid-cols-[1fr_18rem] md:gap-12 md:px-10 md:py-20">
      <div className="space-y-5">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">About StruvoCivil</h1>
        <p className="text-base leading-7 text-muted-foreground">
          StruvoCivil is a 3D workspace for early-stage civil and structural design. Use real terrain to model
          infrastructure concepts, review site constraints, and estimate preliminary quantities and costs.
        </p>
        <p className="text-base leading-7 text-muted-foreground">
          The workspace supports concepts for roads, bridges, pipelines, and dams. A licensed engineer must
          verify engineering outputs before they are used for construction.
        </p>
      </div>
      <BrandLogo variant="primary" className="w-56 md:w-72" />
    </article>
  );
}
