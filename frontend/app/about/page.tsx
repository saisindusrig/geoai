import type { Metadata } from "next";
import Link from "next/link";
import BrandLogo from "@/components/brand/BrandLogo";
import BrandWordmark from "@/components/landing/BrandWordmark";
import "./about.css";

export const metadata: Metadata = {
  title: "About",
  description:
    "StruvoCivil brings Architecture, Structural, MEPF, and Civil & Infra into one connected 2D, 3D, and real-site workspace.",
};

export default function AboutPage() {
  return (
    <div className="about-page">
      <header className="about-nav">
        <Link href="/" aria-label="StruvoCivil home">
          <BrandWordmark
            variant="horizontal"
            size="nav"
            className="w-[172px] sm:w-[206px]"
            animate="enter"
            decorative
          />
        </Link>
        <div className="about-nav-right">
          <Link href="/" className="about-nav-link">
            Home
          </Link>
          <Link href="/dashboard" className="about-btn">
            Launch
          </Link>
        </div>
      </header>

      <section className="about-main" aria-labelledby="about-heading">
        <div>
          <h1 id="about-heading">About StruvoCivil</h1>
          <p className="about-lead">
            StruvoCivil unites Architecture, Structural, MEPF, and Civil &amp; Infra inside one connected 2D, 3D, and
            real-site workspace. Move from plain-English briefs, sketches, or CAD/BIM files through Plan, Design,
            Analyze, Review, and Deliver with StruvoCivil Assistant, federated studio sync, live schedules, revision
            history, and GLB, PDF, CSV, GeoJSON, STEP, and IFC4 exports.
          </p>
          <p className="about-meta">
            Architecture &nbsp;·&nbsp; Structural &nbsp;·&nbsp; MEPF &nbsp;·&nbsp; Civil &amp; Infra
          </p>
          <p className="about-flow">
            Plan &nbsp;→&nbsp; Design &nbsp;→&nbsp; Analyze &nbsp;→&nbsp; Review &nbsp;→&nbsp; Deliver
          </p>
        </div>

        <div className="about-logo-wrap">
          <BrandLogo variant="primary" animate="enter" className="w-60 sm:w-72 md:w-80" />
        </div>
      </section>

      <footer className="about-footer">
        <span>© {new Date().getFullYear()} StruvoCivil</span>
      </footer>
    </div>
  );
}
