import { useMutation, useQuery } from "@tanstack/react-query";
import { PhoneCall } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { listTestNumbers, placeTestCall } from "../../api/calls";
import { errorLines } from "../../api/client";
import { Button, Dialog, LoadingBlock, Notice, cn } from "../../components/kit";

/** Agent page: "Ring my phone": a real test call from the published version to one of the
 * org's test numbers, in one click. */
export function RingMeButton({ agentId, published }: { agentId: string; published: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="secondary" icon={<PhoneCall className="size-4" aria-hidden />} onClick={() => setOpen(true)}>
        {t("ringMe.button")}
      </Button>
      {open && <RingMeDialog agentId={agentId} published={published} onClose={() => setOpen(false)} />}
    </>
  );
}

function RingMeDialog({ agentId, published, onClose }: { agentId: string; published: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const numbers = useQuery({ queryKey: ["test-numbers"], queryFn: listTestNumbers });
  const [picked, setPicked] = useState<string | null>(null);
  const call = useMutation({ mutationFn: (to: string) => placeTestCall({ agent_id: agentId, to }) });
  const list = numbers.data ?? [];
  const to = picked ?? list[0]?.e164 ?? null;

  return (
    <Dialog
      open
      onClose={onClose}
      title={t("ringMe.title")}
      footer={
        call.isSuccess ? (
          <Button variant="secondary" onClick={onClose}>
            {t("common.close")}
          </Button>
        ) : (
          <>
            <Button variant="ghost" onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button
              disabled={!published || !to || call.isPending}
              icon={<PhoneCall className="size-4" aria-hidden />}
              onClick={() => to && call.mutate(to)}
            >
              {call.isPending ? t("ringMe.calling") : t("ringMe.call")}
            </Button>
          </>
        )
      }
    >
      {!published ? (
        <Notice tone="warn" lines={[t("ringMe.publishFirst")]} />
      ) : numbers.isPending ? (
        <LoadingBlock rows={2} />
      ) : call.isSuccess ? (
        <div className="flex flex-col gap-2">
          <Notice tone="ok" title={t("ringMe.ringing", { number: to })} lines={[t("ringMe.ringingText")]} />
          <Link to={`/calls/${call.data.id}`} className="text-sm font-medium text-accent hover:underline">
            {t("ringMe.watch")}
          </Link>
        </div>
      ) : list.length === 0 ? (
        <div className="flex flex-col gap-2 text-sm">
          <p className="text-muted">{t("ringMe.noNumbers")}</p>
          <Link to="/calls" className="font-medium text-accent hover:underline">
            {t("ringMe.addNumber")}
          </Link>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          <p className="text-sm text-muted">{t("ringMe.pick")}</p>
          <div role="radiogroup" aria-label={t("ringMe.pick")} className="flex flex-col gap-2">
            {list.map((n) => (
              <button
                key={n.id}
                type="button"
                role="radio"
                aria-checked={to === n.e164}
                onClick={() => setPicked(n.e164)}
                className={cn(
                  "flex items-center justify-between rounded-xl border px-4 py-3 text-left text-sm",
                  to === n.e164 ? "border-accent bg-accent-soft" : "border-line hover:border-accent/50",
                )}
              >
                <span className="font-mono font-medium">{n.e164}</span>
                <span className="text-muted">{n.label}</span>
              </button>
            ))}
          </div>
          <Notice tone="bad" lines={call.isError ? errorLines(call.error) : []} />
        </div>
      )}
    </Dialog>
  );
}
