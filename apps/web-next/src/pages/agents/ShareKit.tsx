import { Check, Copy, Download, MessageCircle, QrCode } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { cn } from "../../components/kit";

/** Lead page share kit: QR code (download as PNG), WhatsApp share, a ready line for an
 * Instagram bio or a post. */
export function ShareKit({ url, business }: { url: string; business: string }) {
  const { t } = useTranslation();
  const [qr, setQr] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const line = t("share.bioLine", { business, url });

  useEffect(() => {
    let live = true;
    void import("qrcode").then((QR) =>
      QR.toDataURL(url, { width: 640, margin: 2, errorCorrectionLevel: "M", color: { dark: "#14131a", light: "#ffffff" } }).then(
        (d) => live && setQr(d),
        () => live && setQr(null),
      ),
      () => undefined, // the QR code is an extra: without it the links still work
    );
    return () => {
      live = false;
    };
  }, [url]);

  const whatsapp = `https://wa.me/?text=${encodeURIComponent(t("share.whatsappText", { business, url }))}`;
  const slugName = business.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "lead-page";

  return (
    <div className="rounded-2xl border border-line p-4">
      <p className="flex items-center gap-2 font-semibold">
        <QrCode className="size-4 text-accent" aria-hidden />
        {t("share.title")}
      </p>
      <p className="mt-1 text-[13px] text-muted">{t("share.hint")}</p>
      <div className="mt-3 flex flex-col gap-4 sm:flex-row sm:items-start">
        <div className="grid size-36 shrink-0 place-items-center overflow-hidden rounded-xl border border-line bg-white">
          {qr ? <img src={qr} alt={t("share.qrAlt", { business })} className="size-full" /> : <QrCode className="size-8 text-muted" aria-hidden />}
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <a
            href={qr ?? undefined}
            download={`${slugName}-qr.png`}
            aria-disabled={!qr}
            className={cn(
              "inline-flex h-10 items-center justify-center gap-2 rounded-full border border-line px-4 text-sm font-medium hover:border-accent/50",
              !qr && "pointer-events-none opacity-50",
            )}
          >
            <Download className="size-4" aria-hidden />
            {t("share.downloadQr")}
          </a>
          <a
            href={whatsapp}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-full bg-[#25d366] px-4 text-sm font-semibold text-white hover:brightness-105"
          >
            <MessageCircle className="size-4" aria-hidden />
            {t("share.whatsapp")}
          </a>
          <button
            type="button"
            onClick={() =>
              void navigator.clipboard.writeText(line).then(() => {
                setCopied(true);
                window.setTimeout(() => setCopied(false), 1800);
              })
            }
            className="inline-flex h-10 items-center justify-center gap-2 rounded-full border border-line px-4 text-sm font-medium hover:border-accent/50"
          >
            {copied ? <Check className="size-4 text-ok" aria-hidden /> : <Copy className="size-4" aria-hidden />}
            {copied ? t("share.copied") : t("share.copyBio")}
          </button>
        </div>
      </div>
      <p className="mt-3 rounded-lg bg-surface-2 px-3 py-2 text-xs text-muted">{line}</p>
    </div>
  );
}
