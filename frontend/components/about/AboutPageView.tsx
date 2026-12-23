"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";
import { appEntryPath } from "@/lib/auth-routes";

const DISCIPLINES = [
  {
    num: "01",
    title: "Architecture",
    detail: "Layouts, spaces, envelopes, and live 2D/3D plans.",
  },
  {
    num: "02",
    title: "Structural",
    detail: "Frames, shear-wall cores, foundations, and rebar.",
  },
  {
    num: "03",
    title: "MEPF",
    detail: "Air, water, power, and clash-free routing corridors.",
  },
  {
    num: "04",
    title: "Civil & Infra",
    detail: "Bridges, roads, transmission pipelines, and dams.",
  },
] as const;

export default function AboutPageView() {
  const dashboardHref = appEntryPath("/dashboard");

  return (
    <div className="sc-pub-page about-page">
      <PublicSiteHeader active="about" sectionLabel="About" />

      <main className="about-main">
        <section className="about-hero" aria-labelledby="about-heading">
          <PublicHeroContours viewBox="0 0 1440 380" opacity={0.42} />

          <div className="about-hero-inner">
            <div>
              <p className="sc-pub-kicker">About StruvoCivil</p>
              <h1 id="about-heading">Built for real-world civil and structural engineering.</h1>
              <p className="about-lead">
                StruvoCivil brings Architecture, Structural, MEPF, and Civil &amp; Infra into one
                connected 2D, 3D, and site workspace. Turn project briefs, sketches, or CAD/BIM
                files into inspectable models, live schedules, and export-ready packages.
              </p>
              <div className="about-actions">
                <Link href={dashboardHref} className="sc-btn-primary">
                  Launch StruvoCivil
                </Link>
                <Link href="/help-center" className="about-text-link">
                  <span>Explore Help Center</span>
                  <ArrowRight size={15} strokeWidth={1.85} aria-hidden="true" />
                </Link>
                <Link href="/walkthrough" className="about-text-link">
                  <span>Watch product walkthrough</span>
                  <ArrowRight size={15} strokeWidth={1.85} aria-hidden="true" />
                </Link>
              </div>
            </div>

            <div className="about-logo-wrap">
              <BrandLogo variant="primary" animate="enter" className="w-56 sm:w-64 md:w-72" />
            </div>
          </div>
        </section>

        <section className="about-band" aria-labelledby="about-disciplines-heading">
          <p id="about-disciplines-heading" className="about-band-label">
            Four connected disciplines
          </p>
          <div className="about-disciplines">
            {DISCIPLINES.map((item) => (
              <div key={item.num} className="about-discipline">
                <h2>{item.title}</h2>
                <p>{item.detail}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="about-summary-band" aria-label="Workflow and deliverables">
          <div className="about-summary-inner">
            <div className="about-summary-item">
              <h2>How teams work</h2>
              <p className="about-flow">
                Plan → Design → Analyze → Review → Deliver
              </p>
              <p>
                Move step by step with StruvoCivil Assistant, federated studio sync, non-destructive
                Section &amp; X-Ray inspection, and full revision history.
              </p>
            </div>

            <div className="about-summary-item">
              <h2>Open outputs &amp; clear limits</h2>
              <p className="about-flow">
                GLB · PDF · CSV · GeoJSON · STEP · IFC4
              </p>
              <p>
                Export coordinated models and live BOQ schedules directly to downstream tools. All
                engineering outputs require licensed professional verification before construction.
              </p>
            </div>
          </div>
        </section>
      </main>

      <PublicSiteFooter />
    </div>
  );
}
