import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, ExternalLink, MessageCircle } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { getBookingLink, saveBookingLink } from "../../api/calendar";
import { errorLines } from "../../api/client";
import { Button, Dialog, ErrorState, Field, Input, LoadingBlock, Notice, Switch, buttonClass, useToast } from "../../components/kit";

/** The public page where customers book a free time themselves. Managers switch it on. */
export function BookingLinkDialog({ business, canManage, onClose }: { business: string; canManage: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const q = useQuery({ queryKey: ["calendar", "link"], queryFn: getBookingLink });
  const save = useMutation({
    mutationFn: saveBookingLink,
    onSuccess: (link) => {
      qc.setQueryData(["calendar", "link"], link);
      setAsking(false);
    },
  });
  const url = q.data?.enabled ? q.data.url : null;
  return (
    <Dialog open onClose={onClose} title={t("calendar.link.title")}>
      <div className="flex flex-col gap-4">
        <p className="text-muted">{t("calendar.link.hint")}</p>
        {q.isPending ? (
          <LoadingBlock rows={2} />
        ) : q.isError ? (
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        ) : (
          <>
            <Switch
              label={t("calendar.link.on")}
              checked={q.data.enabled}
              disabled={!canManage || save.isPending}
              onChange={(enabled) => save.mutate({ enabled })}
            />
            {!canManage && !url && <p className="text-xs text-muted">{t("calendar.link.askManager")}</p>}
            {url && (
              <>
                <Field label={t("calendar.link.address")}>
                  {(p) => <Input {...p} readOnly value={url} className="font-mono text-[13px]" onFocus={(e) => e.target.select()} />}
                </Field>
                <div className="flex flex-wrap gap-2">
                  <Button
                    icon={<Copy className="size-4" aria-hidden />}
                    onClick={() => void navigator.clipboard.writeText(url).then(() => toast(t("calendar.link.copied"), "ok"))}
                  >
                    {t("calendar.link.copy")}
                  </Button>
                  <a
                    className={buttonClass("secondary")}
                    href={`https://wa.me/?text=${encodeURIComponent(t("calendar.link.message", { business, url }))}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <MessageCircle className="size-4" aria-hidden />
                    {t("calendar.link.whatsapp")}
                  </a>
                  <a className={buttonClass("ghost")} href={url} target="_blank" rel="noreferrer">
                    <ExternalLink className="size-4" aria-hidden />
                    {t("calendar.link.open")}
                  </a>
                </div>
                {canManage &&
                  (asking ? (
                    <div className="flex flex-col gap-2">
                      <Notice tone="warn">{t("calendar.link.renewWarning")}</Notice>
                      <div className="flex gap-2">
                        <Button size="sm" disabled={save.isPending} onClick={() => save.mutate({ enabled: true, new_address: true })}>
                          {t("calendar.link.renewYes")}
                        </Button>
                        <Button size="sm" variant="secondary" onClick={() => setAsking(false)}>
                          {t("common.cancel")}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <Button size="sm" variant="ghost" className="self-start" onClick={() => setAsking(true)}>
                      {t("calendar.link.renew")}
                    </Button>
                  ))}
              </>
            )}
          </>
        )}
        <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
      </div>
    </Dialog>
  );
}
