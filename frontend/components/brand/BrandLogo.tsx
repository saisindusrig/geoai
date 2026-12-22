import { BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";
import { cn } from "@/lib/utils";
import { BRAND_EMBLEM_PATHS, BRAND_WORDMARK_PATHS } from "./brand-paths";

export type BrandLogoVariant = "primary" | "horizontal" | "compact" | "icon";
export type BrandLogoAnimate = "hover" | "enter" | "loading" | "none";

function EmblemArtwork({ ringStrokeWidth }: { ringStrokeWidth: number }) {
  return (
    <g strokeLinejoin="round">
      <g className="struvo-emblem-orbit">
        <circle
          className="struvo-ring-circle"
          cx="100"
          cy="100"
          r="88"
          fill="none"
          stroke="var(--logo-ring)"
          strokeWidth={ringStrokeWidth}
          pathLength="100"
        />
        <circle className="struvo-orbit-dot" cx="100" cy="12" r="3.5" fill="var(--logo-dot)" />
        <circle className="struvo-orbit-dot" cx="12" cy="100" r="3.5" fill="var(--logo-dot)" />
        <circle className="struvo-orbit-dot" cx="188" cy="100" r="3.5" fill="var(--logo-dot)" />
      </g>

      <path
        className="struvo-petal-center"
        d={BRAND_EMBLEM_PATHS.centerPetal}
        fill="var(--logo-ink)"
      />

      <g className="struvo-petal-inner-l">
        <path d={BRAND_EMBLEM_PATHS.innerPetal} fill="var(--logo-accent)" />
      </g>
      <g className="struvo-petal-outer-l">
        <path d={BRAND_EMBLEM_PATHS.outerPetal} fill="var(--logo-soft)" />
      </g>

      <g className="struvo-petal-inner-r">
        <g transform="translate(200 0) scale(-1 1)">
          <path d={BRAND_EMBLEM_PATHS.innerPetal} fill="var(--logo-accent)" />
        </g>
      </g>
      <g className="struvo-petal-outer-r">
        <g transform="translate(200 0) scale(-1 1)">
          <path d={BRAND_EMBLEM_PATHS.outerPetal} fill="var(--logo-soft)" />
        </g>
      </g>

      <path
        className="struvo-stem"
        d={BRAND_EMBLEM_PATHS.stemCenter}
        stroke="var(--logo-stem)"
        strokeWidth="4"
        fill="none"
        strokeLinecap="round"
        pathLength="100"
      />
      <path
        className="struvo-stem"
        d={BRAND_EMBLEM_PATHS.stemLeft}
        stroke="var(--logo-stem)"
        strokeWidth="4"
        fill="none"
        strokeLinecap="round"
        pathLength="100"
      />
      <path
        className="struvo-stem"
        d={BRAND_EMBLEM_PATHS.stemRight}
        stroke="var(--logo-stem)"
        strokeWidth="4"
        fill="none"
        strokeLinecap="round"
        pathLength="100"
      />

      <circle
        className="struvo-joint-dot struvo-joint-dot-l"
        cx="69"
        cy="138"
        r="4"
        fill="var(--logo-dot)"
      />
      <circle
        className="struvo-joint-dot struvo-joint-dot-c"
        cx="100"
        cy="137"
        r="4"
        fill="var(--logo-dot)"
      />
      <circle
        className="struvo-joint-dot struvo-joint-dot-r"
        cx="131"
        cy="138"
        r="4"
        fill="var(--logo-dot)"
      />
    </g>
  );
}

function WordmarkArtwork({ includeTagline = false }: { includeTagline?: boolean }) {
  return (
    <>
      <g className="struvo-word-struvo">
        <path
          fill="var(--logo-ink)"
          transform="translate(0 0) scale(1 -1)"
          d={BRAND_WORDMARK_PATHS.struvo}
        />
      </g>
      <g className="struvo-word-civil">
        <path
          fill="var(--logo-accent)"
          transform={`translate(${BRAND_WORDMARK_PATHS.civilOffsetX} 0) scale(1 -1)`}
          d={BRAND_WORDMARK_PATHS.civil}
        />
      </g>
      {includeTagline && (
        <g className="struvo-tagline">
          <text
            x="200.5"
            y="34"
            textAnchor="middle"
            fill="var(--logo-tagline)"
            fontFamily="var(--font-sans), ui-sans-serif, system-ui, sans-serif"
            fontSize="18.5"
            fontWeight="700"
            letterSpacing="0.09em"
          >
            {BRAND_TAGLINE.toUpperCase()}
          </text>
        </g>
      )}
    </>
  );
}

export default function BrandLogo({
  variant,
  className,
  decorative = false,
  animate = "hover",
}: {
  variant: BrandLogoVariant;
  className?: string;
  decorative?: boolean;
  loading?: "eager" | "lazy";
  animate?: BrandLogoAnimate;
}) {
  const label = variant === "icon" ? BRAND_NAME : `${BRAND_NAME} — ${BRAND_TAGLINE}`;
  const svgProps = {
    xmlns: "http://www.w3.org/2000/svg",
    preserveAspectRatio: "xMidYMid meet",
    "data-variant": variant,
    "data-animate": animate,
    role: decorative ? undefined : "img",
    "aria-label": decorative ? undefined : label,
    "aria-hidden": decorative ? true : undefined,
    className: cn("struvo-logo block h-auto max-w-full shrink-0 select-none", className),
  };

  if (variant === "icon") {
    return (
      <svg viewBox="0 0 200 200" width={200} height={200} {...svgProps}>
        <EmblemArtwork ringStrokeWidth={3} />
      </svg>
    );
  }

  if (variant === "compact") {
    return (
      <svg viewBox="0 0 564 136" width={564} height={136} {...svgProps}>
        <svg x="6" y="6" width="124" height="124" viewBox="0 0 200 200" overflow="visible">
          <EmblemArtwork ringStrokeWidth={3} />
        </svg>
        <g transform="translate(142 93) scale(1.02)">
          <WordmarkArtwork />
        </g>
      </svg>
    );
  }

  if (variant === "horizontal") {
    return (
      <svg viewBox="0 0 680 200" width={680} height={200} {...svgProps}>
        <svg x="10" y="10" width="180" height="180" viewBox="0 0 200 200" overflow="visible">
          <EmblemArtwork ringStrokeWidth={2.5} />
        </svg>
        <g transform="translate(218 106) scale(1.06)">
          <WordmarkArtwork includeTagline />
        </g>
      </svg>
    );
  }

  return (
    <svg viewBox="0 0 520 340" width={520} height={340} {...svgProps}>
      <svg x="160" y="8" width="200" height="200" viewBox="0 0 200 200" overflow="visible">
        <EmblemArtwork ringStrokeWidth={2.5} />
      </svg>
      <g
        transform={`translate(56.45283203125001 270) scale(${BRAND_WORDMARK_PATHS.primaryWordmarkScale})`}
      >
        <WordmarkArtwork includeTagline />
      </g>
    </svg>
  );
}
