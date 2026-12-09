import { Bookmark, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { Button } from "./Button";
import { DropdownMenu, type MenuItem } from "./DropdownMenu";
import { Dialog } from "./Overlay";
import { Field, Input } from "./form";

interface View {
  name: string;
  query: string;
}

function read(id: string): View[] {
  try {
    const v = JSON.parse(localStorage.getItem(`vakta-views-${id}`) ?? "[]") as unknown;
    return Array.isArray(v) ? (v as View[]).filter((x) => typeof x?.name === "string" && typeof x?.query === "string") : [];
  } catch {
    return [];
  }
}

/** Saved views: name the current filters/sort (the URL query) and reopen them later. Kept in
 * this browser only (no server table yet). */
export function SavedViews({ id }: { id: string }) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const [views, setViews] = useState<View[]>(() => read(id));
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");

  function store(next: View[]) {
    setViews(next);
    try {
      localStorage.setItem(`vakta-views-${id}`, JSON.stringify(next));
    } catch {
      // storage blocked
    }
  }

  const current = new URLSearchParams(params);
  current.delete("page");
  const query = current.toString();

  const items: MenuItem[] = [
    ...views.map((v) => ({
      key: `open-${v.name}`,
      label: v.name,
      onSelect: () => setParams(new URLSearchParams(v.query), { replace: true }),
    })),
    {
      key: "save",
      label: t("views.save"),
      icon: <Bookmark className="size-4" aria-hidden />,
      onSelect: () => {
        setName("");
        setNaming(true);
      },
      disabled: !query,
    },
    ...views.map((v) => ({
      key: `del-${v.name}`,
      label: t("views.delete", { name: v.name }),
      icon: <Trash2 className="size-4" aria-hidden />,
      danger: true,
      onSelect: () => store(views.filter((x) => x.name !== v.name)),
    })),
  ];

  return (
    <>
      <DropdownMenu
        label={t("views.title")}
        triggerClassName="inline-flex h-8 items-center gap-2 rounded-control border border-line bg-surface px-3 text-[13px] font-semibold shadow-card hover:bg-surface-2"
        trigger={
          <>
            <Bookmark className="size-4" aria-hidden />
            <span>{t("views.title")}</span>
          </>
        }
        items={items}
      />
      <Dialog
        open={naming}
        onClose={() => setNaming(false)}
        title={t("views.save")}
        footer={
          <>
            <Button variant="secondary" onClick={() => setNaming(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              disabled={!name.trim()}
              onClick={() => {
                store([...views.filter((v) => v.name !== name.trim()), { name: name.trim(), query }]);
                setNaming(false);
              }}
            >
              {t("common.save")}
            </Button>
          </>
        }
      >
        <Field label={t("views.name")} hint={t("views.hint")}>
          {(p) => <Input {...p} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />}
        </Field>
      </Dialog>
    </>
  );
}
