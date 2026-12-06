import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold transition-colors",
  {
    variants: {
      variant: {
        default: "border-cyan-500/40 bg-cyan-500/15 text-cyan-300",
        blue: "border-blue-500/40 bg-blue-500/15 text-blue-300",
        low: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
        medium: "border-amber-500/40 bg-amber-500/15 text-amber-300",
        high: "border-rose-500/40 bg-rose-500/15 text-rose-300",
        slate: "border-slate-700 bg-slate-800/80 text-slate-300",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}
