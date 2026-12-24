import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { errorLines } from "../../api/client";
import { Button, IconButton } from "./Button";
import { cn } from "./cn";
import { Notice } from "./Notice";

/** Native <dialog> in modal mode: the browser handles the focus trap, Esc and the backdrop
 * inertness. `open` drives showModal()/close(); closing by Esc calls onClose. */
function useModal(open: boolean, onClose: () => void) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!open) {
      if (el.open) el.close();
      return;
    }
    const before = document.activeElement;
    if (!el.open) el.showModal();
    // Start in the first field to fill in; without one the browser picks the first button.
    el.querySelector<HTMLElement>("input:not([type=hidden],[type=file],[type=checkbox],[type=radio],:disabled), textarea:not(:disabled), select:not(:disabled)")?.focus();
    // Back to the button that opened it, also when the dialog is taken off the page.
    return () => {
      if (before instanceof HTMLElement && before.isConnected) setTimeout(() => before.focus(), 0);
    };
  }, [open]);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const handler = (e: Event) => {
      e.preventDefault();
      onClose();
    };
    el.addEventListener("cancel", handler);
    return () => el.removeEventListener("cancel", handler);
  }, [onClose]);
  return ref;
}

/** Click on the backdrop (outside the panel) closes. */
function onBackdrop(onClose: () => void) {
  return (e: React.MouseEvent<HTMLDialogElement>) => {
    if (e.target === e.currentTarget) onClose();
  };
}

export function Dialog({
  open,
  onClose,
  title,
  children,
  footer,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useModal(open, onClose);
  const { t } = useTranslation();
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClick={onBackdrop(onClose)}
      className="m-auto w-[min(32rem,calc(100vw-2rem))] rounded-card border border-line bg-surface p-0 text-ink shadow-xl backdrop:bg-black/40"
    >
      <div className="flex items-start justify-between gap-4 px-5 pt-5">
        <h2 className="font-display text-lg font-semibold">{title}</h2>
        <IconButton label={t("common.close")} onClick={onClose} className="-mt-1 -mr-2">
          <X className="size-4" aria-hidden />
        </IconButton>
      </div>
      <div className="px-5 py-3 text-sm">{children}</div>
      {footer && <div className="flex justify-end gap-2 border-t border-line px-5 py-3">{footer}</div>}
    </dialog>
  );
}

/** Dialog that asks for a yes/no; the confirm button can be "danger". */
export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  children,
  confirmLabel,
  danger,
  busy,
  error,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  children: ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
  /** Why the action failed: shown here, where the person is looking. */
  error?: unknown;
}) {
  const { t } = useTranslation();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant={danger ? "danger" : "primary"} disabled={busy} onClick={onConfirm}>
            {confirmLabel ?? t("common.confirm")}
          </Button>
        </>
      }
    >
      {children}
      {error ? <Notice tone="bad" className="mt-3" lines={errorLines(error)} /> : null}
    </Dialog>
  );
}

/** Right-side detail panel (call, lead, contact). Full width on phones. */
export function Drawer({
  open,
  onClose,
  title,
  children,
  width = "36rem",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  width?: string;
}) {
  const ref = useModal(open, onClose);
  const { t } = useTranslation();
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClick={onBackdrop(onClose)}
      style={{ "--drawer-w": width } as React.CSSProperties}
      className={cn(
        "m-0 ml-auto h-dvh max-h-dvh w-full max-w-full border-l border-line bg-surface p-0 text-ink shadow-2xl backdrop:bg-black/30 sm:w-[var(--drawer-w)]",
      )}
    >
      <div className="flex h-full flex-col">
        <div className="flex items-center justify-between gap-4 border-b border-line px-5 py-3.5">
          <h2 className="font-display text-lg font-semibold">{title}</h2>
          <IconButton label={t("common.close")} onClick={onClose}>
            <X className="size-4" aria-hidden />
          </IconButton>
        </div>
        <div className="flex-1 overflow-y-auto p-5 text-sm">{children}</div>
      </div>
    </dialog>
  );
}
