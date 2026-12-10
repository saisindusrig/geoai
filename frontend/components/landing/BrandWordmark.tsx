import BrandLogo from "@/components/brand/BrandLogo";
import { cn } from "@/lib/utils";

const sizes = { sm: "w-[124px]", nav: "w-[150px] sm:w-[182px]" } as const;

export default function BrandWordmark({ className, size = "sm", decorative }: {
  className?: string;
  size?: keyof typeof sizes;
  decorative?: boolean;
}) {
  return <BrandLogo variant="horizontal" className={cn(sizes[size], className)} decorative={decorative} />;
}
