import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Phone } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { errorLines } from "../../api/client";
import { createFollowUp, type NewFollowUp } from "../../api/followups";
import { Button, Dialog, Field, Input, Notice, Select, Textarea, useToast } from "../../components/kit";

/** A phone number to tap and ring from this phone or computer. */
export function PhoneLink({ phone, className = "" }: { phone: string; className?: string }) {
  const { t } = useTranslation();
  return (
    <a
      href={`tel:${phone}`}
      aria-label={t("followups.ring", { phone })}
      className={`inline-flex items-center gap-1.5 font-medium whitespace-nowrap text-accent tabular-nums hover:underline ${className}`}
    >
      <Phone className="size-3.5" aria-hidden />
      {phone}
    </a>
  );
}

/** Add a follow-up by hand: from a call or from a contact. */
export function AddFollowUp({ from, onClose }: { from: { call_id: string } | { contact_id: string }; onClose: () => void }) {
  const { t } = useTranslation();
  const toast = useToast();
  const qc = useQueryClient();
  const [kind, setKind] = useState<NewFollowUp["kind"]>("callback");
  const [details, setDetails] = useState("");
  const [due, setDue] = useState("");
  const save = useMutation({
    mutationFn: () => createFollowUp({ ...from, kind, details, due_at: due ? new Date(due).toISOString() : null }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["followups"] });
      void qc.invalidateQueries({ queryKey: ["calls"] });
      toast(t("followups.addedOne"), "ok");
      onClose();
    },
  });
  return (
    <Dialog open onClose={onClose} title={t("followups.add")}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <Field label={t("followups.what")}>
          {(p) => (
            <Select {...p} value={kind} onChange={(e) => setKind(e.target.value as NewFollowUp["kind"])}>
              {(["callback", "send_information", "book_slot"] as const).map((k) => (
                <option key={k} value={k}>
                  {t(`followups.kinds.${k}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("followups.detailsLabel")}>
          {(p) => <Textarea {...p} rows={3} maxLength={2000} value={details} onChange={(e) => setDetails(e.target.value)} />}
        </Field>
        <Field label={t("followups.dueOptional")}>{(p) => <Input {...p} type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />}</Field>
        <Notice tone="bad" lines={save.isError ? errorLines(save.error) : []} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? t("common.saving") : t("common.save")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
