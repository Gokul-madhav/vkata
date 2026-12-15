/** Lead page pictures: the owner's logo and up to 6 photos (the first is the big top picture),
 * and a small live picture of the page while the brief is filled in. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ImagePlus, Loader2, Phone, Star, Trash2, Upload } from "lucide-react";
import { useRef, useState, type ChangeEvent } from "react";
import { useTranslation } from "react-i18next";

import { API_BASE_URL, errorLines } from "../../api/client";
import {
  coverPageMedia,
  removePageMedia,
  uploadPageMedia,
  type InstantSetup,
  type PageMedia,
  type PageStyle,
} from "../../api/instant";
import { Notice, cn } from "../../components/kit";

export const MAX_PHOTOS = 6;
const ACCEPT = "image/jpeg,image/png,image/webp";

export function imgUrl(pagePath: string, id: string): string {
  return `${API_BASE_URL}${pagePath}/img/${id}`;
}

export function MediaPicker({ setup, agentId, disabled }: { setup: InstantSetup; agentId: string; disabled?: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const logoInput = useRef<HTMLInputElement>(null);
  const photoInput = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState(0);
  const [error, setError] = useState<string[]>([]);
  const done = (s: InstantSetup) => qc.setQueryData(["instant", agentId], s);
  const { media, page_path: path } = setup;
  const room = MAX_PHOTOS - media.photos.length;

  const upload = async (files: File[], kind: "logo" | "photo") => {
    setError([]);
    setPending((n) => n + files.length);
    for (const f of files) {
      try {
        done(await uploadPageMedia(agentId, f, kind));
      } catch (e) {
        setError((x) => [...x, `${f.name}: ${errorLines(e).join(" ")}`]);
      } finally {
        setPending((n) => n - 1);
      }
    }
  };
  const pick = (kind: "logo" | "photo") => (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = "";
    void upload(kind === "logo" ? files.slice(0, 1) : files.slice(0, room), kind);
  };
  const remove = useMutation({ mutationFn: (id: string) => removePageMedia(agentId, id), onSuccess: done });
  const cover = useMutation({ mutationFn: (id: string) => coverPageMedia(agentId, id), onSuccess: done });
  const busy = pending > 0 || remove.isPending || cover.isPending;

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        <div className="shrink-0">
          <p className="mb-2 text-sm font-semibold">{t("pagemedia.logo")}</p>
          <div className="group relative size-28 overflow-hidden rounded-2xl border-2 border-dashed border-line bg-surface-2">
            {media.logo ? (
              <>
                <img src={imgUrl(path, media.logo)} alt={t("pagemedia.logoAlt")} className="size-full bg-white object-contain p-2" />
                {!disabled && (
                  <button
                    type="button"
                    aria-label={t("pagemedia.removeLogo")}
                    title={t("pagemedia.removeLogo")}
                    disabled={busy}
                    onClick={() => remove.mutate(media.logo as string)}
                    className="absolute top-1.5 right-1.5 grid size-7 place-items-center rounded-full bg-black/60 text-white opacity-0 transition group-hover:opacity-100 focus-visible:opacity-100"
                  >
                    <Trash2 className="size-3.5" aria-hidden />
                  </button>
                )}
              </>
            ) : (
              <button
                type="button"
                disabled={disabled || busy}
                onClick={() => logoInput.current?.click()}
                className="flex size-full flex-col items-center justify-center gap-1 text-xs font-medium text-muted hover:text-accent"
              >
                <Upload className="size-5" aria-hidden />
                {t("pagemedia.addLogo")}
              </button>
            )}
          </div>
          {media.logo && !disabled && (
            <button type="button" disabled={busy} onClick={() => logoInput.current?.click()} className="mt-1.5 text-xs font-medium text-accent hover:underline">
              {t("pagemedia.changeLogo")}
            </button>
          )}
          <input ref={logoInput} type="file" accept={ACCEPT} className="hidden" onChange={pick("logo")} />
        </div>

        <div className="min-w-0 flex-1">
          <p className="mb-2 flex items-baseline justify-between gap-2 text-sm font-semibold">
            {t("pagemedia.photos")}
            <span className="text-xs font-normal text-muted">{t("pagemedia.count", { n: media.photos.length, max: MAX_PHOTOS })}</span>
          </p>
          <div className="grid grid-cols-3 gap-2">
            {media.photos.map((id, i) => (
              <div key={id} className={cn("group relative overflow-hidden rounded-xl bg-surface-2", i === 0 ? "col-span-2 row-span-2 aspect-[4/3]" : "aspect-[4/3]")}>
                <img src={imgUrl(path, id)} alt={t("pagemedia.photoAlt", { n: i + 1 })} className="size-full object-cover" />
                {i === 0 && (
                  <span className="absolute bottom-2 left-2 rounded-full bg-black/60 px-2 py-0.5 text-[11px] font-semibold text-white">
                    {t("pagemedia.cover")}
                  </span>
                )}
                {!disabled && (
                  <span className="absolute top-1.5 right-1.5 flex gap-1 opacity-0 transition group-hover:opacity-100 focus-within:opacity-100">
                    {i > 0 && (
                      <button
                        type="button"
                        aria-label={t("pagemedia.makeCover")}
                        title={t("pagemedia.makeCover")}
                        disabled={busy}
                        onClick={() => cover.mutate(id)}
                        className="grid size-7 place-items-center rounded-full bg-black/60 text-white"
                      >
                        <Star className="size-3.5" aria-hidden />
                      </button>
                    )}
                    <button
                      type="button"
                      aria-label={t("pagemedia.remove")}
                      title={t("pagemedia.remove")}
                      disabled={busy}
                      onClick={() => remove.mutate(id)}
                      className="grid size-7 place-items-center rounded-full bg-black/60 text-white"
                    >
                      <Trash2 className="size-3.5" aria-hidden />
                    </button>
                  </span>
                )}
              </div>
            ))}
            {room > 0 && !disabled && (
              <button
                type="button"
                disabled={busy}
                onClick={() => photoInput.current?.click()}
                className={cn(
                  "flex flex-col items-center justify-center gap-1.5 rounded-xl border-2 border-dashed border-line text-xs font-medium text-muted transition hover:border-accent/60 hover:text-accent",
                  media.photos.length === 0 ? "col-span-3 aspect-[3/1]" : "aspect-[4/3]",
                )}
              >
                {pending > 0 ? <Loader2 className="size-5 animate-spin" aria-hidden /> : <ImagePlus className="size-5" aria-hidden />}
                {pending > 0 ? t("pagemedia.uploading") : media.photos.length === 0 ? t("pagemedia.addFirst") : t("pagemedia.add")}
              </button>
            )}
          </div>
          <input ref={photoInput} type="file" accept={ACCEPT} multiple className="hidden" onChange={pick("photo")} />
        </div>
      </div>
      <p className="text-xs text-muted">{t("pagemedia.hint")}</p>
      <Notice tone="bad" lines={[...error, ...(remove.isError ? errorLines(remove.error) : []), ...(cover.isError ? errorLines(cover.error) : [])]} />
    </div>
  );
}

const MOCK: Record<PageStyle, { bg: string; ink: string; muted: string; card: string; serif?: boolean; r: number }> = {
  fresh: { bg: "linear-gradient(160deg,color-mix(in srgb,var(--m) 18%,#fff),#fff 60%)", ink: "#14131a", muted: "#5b5966", card: "#fff", r: 14 },
  bold: { bg: "radial-gradient(circle at 85% 0%,color-mix(in srgb,var(--m) 60%,transparent),#0c0b10 65%)", ink: "#fff", muted: "#c9c6d4", card: "#16151d", r: 12 },
  elegant: { bg: "linear-gradient(180deg,#f3ece2,#faf7f2)", ink: "#1f1b16", muted: "#5d554b", card: "#fffdf9", serif: true, r: 4 },
  warm: { bg: "radial-gradient(circle at 0 0,#ffe1c7,#fff3e6 70%)", ink: "#2a1d14", muted: "#6c5444", card: "#fff", r: 16 },
  minimal: { bg: "#fff", ink: "#111", muted: "#4f4f56", card: "#fff", r: 6 },
};

/** A small picture of the page as the brief is filled in (not the real page: that comes after building). */
export function PageMock({
  name,
  line,
  style,
  accent,
  media,
  pagePath,
  fields,
}: {
  name: string;
  line: string;
  style: PageStyle;
  accent: string;
  media?: PageMedia;
  pagePath: string;
  fields: number;
}) {
  const { t } = useTranslation();
  const m = MOCK[style];
  const cover = media?.photos[0];
  const photo = Boolean(cover);
  const ink = photo ? "#fff" : m.ink;
  return (
    <div
      aria-hidden
      className="overflow-hidden rounded-2xl border border-line bg-white text-left shadow-[0_30px_60px_-30px_rgba(20,10,40,.45)]"
      style={{ ["--m" as string]: accent }}
    >
      <div className="flex items-center gap-1.5 border-b border-black/5 bg-white/90 px-3 py-2">
        {media?.logo ? (
          <img src={imgUrl(pagePath, media.logo)} alt="" className="size-5 rounded bg-white object-contain" />
        ) : (
          <span className="grid size-5 place-items-center rounded text-[10px] font-bold text-white" style={{ background: accent }}>
            {(name || "A").slice(0, 1).toUpperCase()}
          </span>
        )}
        <span className="truncate text-[11px] font-bold text-[#14131a]">{name || t("pagemedia.mockName")}</span>
        <span className="ml-auto rounded-full px-2 py-0.5 text-[9px] font-bold text-white" style={{ background: accent }}>
          {t("pagemedia.mockCall")}
        </span>
      </div>
      <div
        className="grid grid-cols-[1.15fr_.85fr] gap-3 p-4"
        style={{
          background: photo
            ? `linear-gradient(100deg,rgba(9,8,16,.88),rgba(9,8,16,.35)),url('${imgUrl(pagePath, cover as string)}') center/cover`
            : m.bg,
        }}
      >
        <div className="min-w-0">
          <span
            className="inline-block max-w-full truncate rounded-full px-2 py-0.5 text-[8px] font-bold tracking-wide uppercase"
            style={{ color: photo ? "#fff" : accent, background: photo ? "rgba(255,255,255,.15)" : `color-mix(in srgb,${accent} 14%,transparent)` }}
          >
            {line || t("pagemedia.mockLine")}
          </span>
          <p className="mt-2 line-clamp-3 text-[15px] leading-[1.1] font-extrabold" style={{ color: ink, fontFamily: m.serif ? "Georgia,serif" : undefined }}>
            {name ? t("pagemedia.mockHeadline", { name }) : t("pagemedia.mockHeadlineEmpty")}
          </p>
          <span className="mt-2 block h-1.5 w-11/12 rounded-full" style={{ background: photo ? "rgba(255,255,255,.35)" : m.muted, opacity: 0.35 }} />
          <span className="mt-1 block h-1.5 w-2/3 rounded-full" style={{ background: photo ? "rgba(255,255,255,.35)" : m.muted, opacity: 0.35 }} />
          <span className="mt-3 flex flex-col gap-1">
            {[0, 1].map((i) => (
              <span key={i} className="flex items-center gap-1">
                <span className="size-2.5 rounded-full" style={{ background: accent }} />
                <span className="h-1.5 w-16 rounded-full" style={{ background: ink, opacity: 0.4 }} />
              </span>
            ))}
          </span>
        </div>
        <div className="relative rounded-lg p-2 shadow-lg" style={{ background: m.card, borderRadius: m.r * 0.6 }}>
          <span className="absolute -top-2 left-2 flex items-center gap-1 rounded-full bg-white px-1.5 py-0.5 text-[7px] font-bold text-[#14131a] shadow">
            <Phone className="size-2 text-green-600" aria-hidden />
            {t("pagemedia.mockBubble")}
          </span>
          {Array.from({ length: 2 + Math.min(fields, 3) }, (_, i) => (
            <span key={i} className="mt-1.5 block h-3 rounded border border-black/10" style={{ background: style === "bold" ? "#0c0b10" : "#f6f6f8" }} />
          ))}
          <span className="mt-2 block h-3.5 rounded-full" style={{ background: accent }} />
        </div>
      </div>
      <div className="grid grid-cols-4 gap-1.5 bg-white p-3">
        {[0, 1, 2, 3].map((i) => (
          <span
            key={i}
            className="h-9 rounded-md border border-black/5"
            style={
              i === 0
                ? { background: `linear-gradient(140deg,${accent},color-mix(in srgb,${accent} 55%,#000))` }
                : media?.photos[i]
                  ? { background: `url('${imgUrl(pagePath, media.photos[i])}') center/cover` }
                  : { background: "#f4f4f6" }
            }
          />
        ))}
      </div>
    </div>
  );
}
