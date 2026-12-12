import { cva, type VariantProps } from "class-variance-authority";
import { clsx } from "clsx";
import type { ComponentProps } from "react";
import { twMerge } from "tailwind-merge";

const variants = cva("button", {
  variants: { variant: { primary: "button-primary", outline: "button-outline", ghost: "button-ghost" } },
  defaultVariants: { variant: "primary" },
});

export function Button({className, variant, type = "button", ...props}: ComponentProps<"button"> & VariantProps<typeof variants>) {
  return <button type={type} className={twMerge(clsx(variants({variant}), className))} {...props} />;
}
