import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "secondary" | "outline" | "destructive" | "ghost" | "link";
  size?: "default" | "sm" | "lg" | "icon" | "icon-lg";
}

const VARIANT_CLASSES: Record<NonNullable<ButtonProps["variant"]>, string> = {
  default: "btn-primary border-transparent font-semibold text-[#03070A]",
  secondary:
    "border-[#14b8a6]/20 bg-secondary text-secondary-foreground hover:border-[#14b8a6]/40 hover:bg-secondary/80",
  outline:
    "border-border bg-background/60 text-foreground backdrop-blur-sm hover:border-[#14b8a6]/45 hover:bg-[#14b8a6]/10 hover:text-foreground dark:border-[#1e3a42] dark:bg-[#0A1A22]/60 dark:hover:border-[#14b8a6]/50 dark:hover:bg-[#0F3A42]/60",
  destructive:
    "border-transparent bg-destructive text-destructive-foreground hover:bg-destructive/90",
  ghost:
    "border-transparent hover:bg-accent/50 hover:text-foreground",
  link: "border-transparent text-primary underline-offset-4 hover:underline",
};

const SIZE_CLASSES: Record<NonNullable<ButtonProps["size"]>, string> = {
  default: "h-9 gap-1.5 rounded-xl px-3.5 text-sm [&_svg:not([class*='size-'])]:size-4",
  sm: "h-8 gap-1.5 rounded-xl px-3 text-[0.8rem] [&_svg:not([class*='size-'])]:size-3.5",
  lg: "h-10 gap-2 rounded-xl px-5 text-sm [&_svg:not([class*='size-'])]:size-4",
  icon: "size-9 rounded-xl [&_svg:not([class*='size-'])]:size-4",
  "icon-lg": "size-10 rounded-xl [&_svg:not([class*='size-'])]:size-4",
};

export function Button({
  className,
  variant = "default",
  size = "default",
  ...props
}: ButtonProps) {
  return (
    <button
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(
        "inline-flex shrink-0 cursor-pointer items-center justify-center border bg-clip-padding font-medium whitespace-nowrap transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] outline-none select-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 active:translate-y-px disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:shrink-0",
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        className,
      )}
      {...props}
    />
  );
}
