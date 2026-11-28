import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/cn";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg font-mono text-[11px] uppercase tracking-[0.08em] transition-colors disabled:pointer-events-none disabled:opacity-40 outline-none focus-visible:ring-2 focus-visible:ring-ink/30",
  {
    variants: {
      variant: {
        primary: "bg-ink text-white hover:bg-ink/85 h-10 px-4",
        secondary: "bg-line text-ink hover:bg-ink/10 h-10 px-4",
        ghost: "bg-transparent text-ink hover:bg-mist h-10 px-3",
        lime: "bg-lime text-ink hover:bg-lime/80 h-10 px-4",
        onImage: "bg-white text-ink h-10 px-4",
      },
      size: {
        default: "",
        sm: "h-8 px-3",
      },
    },
    defaultVariants: { variant: "primary", size: "default" },
  },
);

export function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return <Comp className={cn(buttonVariants({ variant, size }), className)} {...props} />;
}
