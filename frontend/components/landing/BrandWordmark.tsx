import BrandLogo, { type BrandLogoAnimate } from "@/components/brand/BrandLogo";
import { cn } from "@/lib/utils";

const sizes = {
  sm: "w-[126px]",
  md: "w-[138px]",
  nav: "w-[150px] sm:w-[182px]",
} as const;

export default function BrandWordmark({
  className,
  size = "sm",
  variant = "horizontal",
  animate = "hover",
  decorative,
}: {
  className?: string;
  size?: keyof typeof sizes;
  variant?: "horizontal" | "compact";
  animate?: BrandLogoAnimate;
  decorative?: boolean;
}) {
  return (
    <BrandLogo
      variant={variant}
      animate={animate}
      className={cn(sizes[size], className)}
      decorative={decorative}
    />
  );
}
