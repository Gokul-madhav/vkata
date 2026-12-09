import { useId, useState } from "react";

import { Button } from "./Button";
import { controlClass } from "./Field";

/** Edit a short list of strings: add with Enter or the button, remove per item. */
export function ListEditor({
  label,
  hint,
  items,
  onChange,
  placeholder,
  disabled,
  max = 30,
}: {
  label: string;
  hint?: string;
  items: string[];
  onChange: (items: string[]) => void;
  placeholder?: string;
  disabled?: boolean;
  max?: number;
}) {
  const id = useId();
  const [draft, setDraft] = useState("");
  const add = () => {
    const value = draft.trim();
    if (!value || items.includes(value) || items.length >= max) return;
    onChange([...items, value]);
    setDraft("");
  };
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-sm font-medium">{label}</legend>
      {hint && <p className="-mt-1 text-xs text-muted">{hint}</p>}
      {items.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {items.map((item, i) => (
            <li key={item} className="flex items-start gap-2 rounded-lg bg-surface-2 px-3 py-2 text-sm">
              <span className="min-w-0 flex-1 break-words">{item}</span>
              {!disabled && (
                <button
                  type="button"
                  className="text-xs font-medium text-muted hover:text-bad"
                  aria-label={`Remove: ${item}`}
                  onClick={() => onChange(items.filter((_, j) => j !== i))}
                >
                  Remove
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      {!disabled && items.length < max && (
        <div className="flex gap-2">
          <input
            id={id}
            aria-label={`Add to ${label}`}
            className={controlClass}
            value={draft}
            maxLength={500}
            placeholder={placeholder}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                add();
              }
            }}
          />
          <Button onClick={add} disabled={!draft.trim()}>
            Add
          </Button>
        </div>
      )}
    </fieldset>
  );
}
