import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { LoaderCircle } from "lucide-react";
import { cn } from "@/lib/utils";

export const buttonVariants = cva(
  "inline-flex min-h-12 select-none items-center justify-center gap-2 text-center rounded-xl px-5 py-3 text-[0.95rem] font-semibold leading-tight transition-[background-color,border-color,color,box-shadow,transform] duration-200 ease-out active:translate-y-px disabled:pointer-events-none disabled:opacity-55 [&_svg]:size-5 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default:
          "bg-role text-role-foreground shadow-[0_2px_6px_rgb(37_99_184_/_0.2)] hover:bg-role-strong hover:shadow-[var(--shadow-primary)] active:bg-role-strong active:shadow-[0_1px_2px_rgb(23_54_93_/_0.2)]",
        secondary:
          "bg-role-soft text-role-soft-foreground border border-role/15 hover:bg-accent hover:border-role/30",
        outline:
          "border border-border bg-card text-foreground shadow-[0_1px_2px_rgb(23_54_93_/_0.04)] hover:border-border-hover hover:bg-role-soft hover:text-role-soft-foreground",
        ghost: "text-foreground hover:bg-role-soft hover:text-role-soft-foreground",
        danger:
          "bg-danger text-destructive-foreground shadow-[0_2px_6px_rgb(185_28_28_/_0.18)] hover:bg-[#991b1b]",
        destructive:
          "bg-danger text-destructive-foreground shadow-[0_2px_6px_rgb(185_28_28_/_0.18)] hover:bg-[#991b1b]",
        "danger-outline":
          "border border-danger/40 bg-card text-danger hover:bg-danger-soft hover:border-danger/60",
        link: "min-h-12 px-2 py-2 text-role underline-offset-4 hover:underline active:translate-y-0",
      },
      size: {
        default: "min-h-12",
        sm: "min-h-11 rounded-lg px-3.5 py-2 text-sm",
        lg: "min-h-14 px-7 py-4 text-base",
        icon: "size-12 min-h-12 px-0",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, loading, children, disabled, type = "button", ...props }, ref) => (
    <button
      ref={ref}
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null}
      {children}
    </button>
  ),
);
Button.displayName = "Button";

export const inputStyles =
  "min-h-12 w-full rounded-xl border border-input/85 bg-card px-4 py-3 text-base text-foreground shadow-[inset_0_1px_2px_rgb(23_54_93_/_0.03)] transition-[border-color,box-shadow] duration-200 placeholder:text-muted-foreground hover:border-role/60 focus:border-role focus:outline-none focus-visible:outline-3 focus-visible:outline-offset-1 focus-visible:outline-ring/35 disabled:opacity-60 aria-[invalid=true]:border-danger";
export const labelStyles = "mb-2 block text-sm font-semibold text-heading";
