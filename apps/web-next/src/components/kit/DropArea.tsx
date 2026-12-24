import { Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";

import { Button } from "./Button";
import { cn } from "./cn";

/** Drop files here, or choose them: the same box wherever something is uploaded. */
export function DropArea({
  title,
  hint,
  choose,
  busy,
  busyLabel,
  accept,
  multiple = false,
  onFiles,
}: {
  title: string;
  hint: string;
  /** The button's text, and the name of the file field. */
  choose: string;
  busy: boolean;
  busyLabel: string;
  accept: string;
  multiple?: boolean;
  onFiles: (files: File[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const pick = (list: FileList | null) => {
    const files = Array.from(list ?? []);
    if (files.length && !busy) onFiles(multiple ? files : files.slice(0, 1));
  };
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e: DragEvent) => {
        e.preventDefault();
        setOver(false);
        pick(e.dataTransfer.files);
      }}
      className={cn(
        "flex flex-col items-center gap-2 rounded-card border-2 border-dashed px-4 py-6 text-center",
        over ? "border-accent bg-accent-soft" : "border-line bg-surface-2/40",
      )}
    >
      <p className="text-sm font-medium">{title}</p>
      <p className="text-xs text-muted">{hint}</p>
      <input
        ref={input}
        type="file"
        accept={accept}
        multiple={multiple}
        tabIndex={-1}
        className="sr-only"
        aria-label={choose}
        onChange={(e) => {
          pick(e.target.files);
          e.target.value = "";
        }}
      />
      <Button variant="secondary" icon={<Upload className="size-4" aria-hidden />} onClick={() => input.current?.click()} disabled={busy}>
        {busy ? busyLabel : choose}
      </Button>
    </div>
  );
}
