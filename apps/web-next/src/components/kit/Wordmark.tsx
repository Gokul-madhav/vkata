import { cn } from "./cn";

/** The Vakta wordmark (direction A): lower-case serif "vaktā", the macron in the accent colour. */
export function Wordmark({ className, compact }: { className?: string; compact?: boolean }) {
  return (
    <span
      className={cn("font-display font-semibold tracking-tight text-ink", className)}
      aria-label="Vakta"
      role="img"
    >
      {compact ? (
        <span aria-hidden>
          v<span className="text-accent">ā</span>
        </span>
      ) : (
        <span aria-hidden>
          vakt<span className="text-accent">ā</span>
        </span>
      )}
    </span>
  );
}
