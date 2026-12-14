import { cn } from "./cn";

/** The Vakta mark (four voice bars in a violet tile) and the lower-case wordmark "vaktā", whose
 * macron sits in the accent colour. `compact` shows the mark alone. */
export function Wordmark({ className, compact }: { className?: string; compact?: boolean }) {
  const mark = (
    <svg viewBox="0 0 32 32" className="h-[1.05em] w-[1.05em] shrink-0" aria-hidden>
      <defs>
        <linearGradient id="vk-mark" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#8f6bff" />
          <stop offset="1" stopColor="#5a35d8" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="url(#vk-mark)" />
      <g stroke="#fff" strokeWidth="2.6" strokeLinecap="round">
        <path d="M9.5 13.5v5" />
        <path d="M14 9.5v13" />
        <path d="M18.5 12v8" />
        <path d="M23 14.5v3" />
      </g>
    </svg>
  );
  return (
    <span className={cn("inline-flex items-center gap-2 font-semibold tracking-tight text-ink select-none", className)} aria-label="Vakta" role="img">
      {mark}
      {!compact && (
        <span aria-hidden>
          vakt<span className="text-accent">ā</span>
        </span>
      )}
    </span>
  );
}
