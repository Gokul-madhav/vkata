import type { ButtonHTMLAttributes } from "react";
import { Link, type LinkProps } from "react-router";

import { buttonClass, type Size, type Variant } from "./styles";

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size }) {
  return <button type="button" className={buttonClass(variant, size, className)} {...props} />;
}

/** A router link that looks like a button. */
export function LinkButton({
  variant = "secondary",
  size = "md",
  className = "",
  ...props
}: LinkProps & { variant?: Variant; size?: Size }) {
  return <Link className={buttonClass(variant, size, className)} {...props} />;
}
