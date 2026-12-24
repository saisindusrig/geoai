"use client";

import { ArrowUp } from "lucide-react";
import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";

export default function SiteUtilities() {
  const pathname = usePathname();
  const [progress, setProgress] = useState(0);
  useEffect(() => {
    const update = () => {
      const root = document.documentElement;
      const max = Math.max(1, root.scrollHeight - root.clientHeight);
      setProgress(Math.round((window.scrollY / max) * 100));
    };
    update();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => { window.removeEventListener("scroll", update); window.removeEventListener("resize", update); };
  }, []);
  if (pathname === "/projects/new" || pathname?.includes("/workspace") || pathname?.includes("/studios/")) return null;
  return <><div className="site-scroll-progress" style={{ transform: `scaleX(${progress / 100})` }} aria-hidden="true" />
    {progress > 8 && (
      <div className="site-utilities" aria-label="Page utilities">
        <button type="button" onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })} title="Back to top" aria-label="Back to top"><ArrowUp size={16} /></button>
      </div>
    )}
  </>;
}
