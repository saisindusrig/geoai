import { BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";
import { cn } from "@/lib/utils";

const logos = {
  primary: { file: "primary-logo", width: 520, height: 340 },
  horizontal: { file: "horizontal-logo", width: 680, height: 200 },
  icon: { file: "brand-icon", width: 200, height: 200 },
} as const;

export default function BrandLogo({ variant, className, decorative = false, loading }: {
  variant: keyof typeof logos;
  className?: string;
  decorative?: boolean;
  loading?: "eager" | "lazy";
}) {
  const { file, width, height } = logos[variant];
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={`/brand/${file}.svg`}
      width={width}
      height={height}
      alt={decorative ? "" : variant === "icon" ? BRAND_NAME : `${BRAND_NAME} — ${BRAND_TAGLINE}`}
      className={cn("struvo-logo block h-auto max-w-full rounded-md dark:bg-white", className)}
      draggable={false}
      decoding="async"
      loading={loading}
    />
  );
}
