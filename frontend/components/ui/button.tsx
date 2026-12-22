import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef } from "react";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  "inline-flex cursor-pointer items-center justify-center gap-2 rounded-lg text-sm font-medium transition-all duration-[150ms] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-primary/45 focus-visible:ring-offset-1 focus-visible:ring-offset-background disabled:pointer-events-none disabled:opacity-40",
  {
    variants: {
      variant: {
        default: "btn-primary-gradient text-primary-foreground shadow-sm hover:shadow-md",
        secondary: "btn-glass",
        outline: "bg-card border border-border text-foreground hover:bg-surface-hover hover:border-border-strong",
        ghost: "btn-ghost",
        accent: "bg-info-muted text-info-text border border-primary/20 hover:bg-primary/15",
        marketing: "btn-marketing text-primary-foreground shadow-[var(--shadow-glow-cyan)] hover:brightness-110",
        destructive: "btn-danger",
      },
      size: {
        default: "h-9 px-4 py-2",
        sm: "h-8 px-3 text-xs",
        lg: "h-10 px-6 text-base",
        icon: "h-9 w-9",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, ...props },
  ref,
) {
  return <button ref={ref} className={cn(buttonVariants({ variant, size, className }))} {...props} />;
});

export { buttonVariants };
