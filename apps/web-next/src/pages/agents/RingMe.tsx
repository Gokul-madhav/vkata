import { PhoneCall } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, Dialog } from "../../components/kit";
import { PhoneCallPanel } from "../calls/PhoneCall";

/** Agent page: "Ring my phone": a real call from the published version, followed live. */
export function RingMeButton({ agentId }: { agentId: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="secondary" icon={<PhoneCall className="size-4" aria-hidden />} onClick={() => setOpen(true)}>
        {t("ringMe.button")}
      </Button>
      {open && (
        <Dialog open onClose={() => setOpen(false)} title={t("ringMe.title")}>
          <PhoneCallPanel agentId={agentId} />
        </Dialog>
      )}
    </>
  );
}
