import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router";

import {
  Badge,
  Button,
  Card,
  Checkbox,
  ConfirmDialog,
  Drawer,
  EmptyState,
  ErrorState,
  Field,
  IconButton,
  Input,
  LoadingBlock,
  PageHeader,
  SegmentedControl,
  Select,
  StatTile,
  StatusPill,
  Switch,
  Tabs,
  Textarea,
  Tooltip,
  useToast,
} from "../components/kit";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthProvider";

function Section({ title, note, children }: { title: string; note?: string; children: React.ReactNode }) {
  return (
    <Card title={title}>
      {note && <p className="-mt-1 mb-4 text-sm text-muted">{note}</p>}
      {children}
    </Card>
  );
}

/** Gallery of the component kit (Phase 11, Step 3). Fixed sample content, not data: this page
 * exists to review the building blocks in both themes and three languages. Platform admin only. */
export function KitPage() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const toast = useToast();
  const [sw, setSw] = useState(true);
  const [seg, setSeg] = useState<"flexible" | "balanced" | "strict">("balanced");
  const [tab, setTab] = useState<"overview" | "script" | "voice">("overview");
  const [dialog, setDialog] = useState(false);
  const [drawer, setDrawer] = useState(false);
  if (!me?.platform_admin) return <Navigate to="/" replace />;

  return (
    <>
      <PageHeader title={t("kit.title")} subtitle={t("kit.subtitle")} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title={t("kit.buttons")}>
          <div className="flex flex-wrap items-center gap-2">
            <Button icon={<Plus className="size-4" aria-hidden />}>Primary</Button>
            <Button variant="secondary">Secondary</Button>
            <Button variant="ghost">Ghost</Button>
            <Button variant="danger" icon={<Trash2 className="size-4" aria-hidden />}>
              Danger
            </Button>
            <Button disabled>Disabled</Button>
            <Button size="sm" variant="secondary">
              Small
            </Button>
            <Tooltip text="Icon buttons always have a label">
              <IconButton label="Delete">
                <Trash2 className="size-4" aria-hidden />
              </IconButton>
            </Tooltip>
          </div>
        </Section>

        <Section title={t("kit.inputs")}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Agent name" hint="Shown to your team, not to callers.">
              {(p) => <Input {...p} defaultValue="Priya – site visits" />}
            </Field>
            <Field label="Language">
              {(p) => (
                <Select {...p} defaultValue="te-en">
                  <option value="en">English</option>
                  <option value="te">తెలుగు</option>
                  <option value="te-en">Telugu + English</option>
                  <option value="hi">हिन्दी</option>
                </Select>
              )}
            </Field>
            <Field label="Budget (₹)" error="Enter a number, e.g. 45,00,000">
              {(p) => <Input {...p} defaultValue="about 45 lakh" />}
            </Field>
            <Field label="Opening line">
              {(p) => <Textarea {...p} defaultValue="నమస్తే {Lead Name} గారు, నేను Vakta నుండి మాట్లాడుతున్నాను." />}
            </Field>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-5">
            <Switch label="Published" checked={sw} onChange={setSw} />
            <Checkbox label="I understand this is an AI" defaultChecked />
            <SegmentedControl
              label="Script strictness"
              value={seg}
              onChange={setSeg}
              options={[
                { value: "flexible", label: "Flexible" },
                { value: "balanced", label: "Balanced" },
                { value: "strict", label: "Word for word" },
              ]}
            />
          </div>
        </Section>

        <Section title={t("kit.status")} note={t("kit.statusNote")}>
          <div className="flex flex-wrap gap-2">
            <StatusPill tone="hot">Hot lead</StatusPill>
            <StatusPill tone="ok">Consent valid</StatusPill>
            <StatusPill tone="warn">Consent expires in 4 days</StatusPill>
            <StatusPill tone="bad">On DND list</StatusPill>
            <StatusPill tone="neutral">No answer</StatusPill>
            <Badge>Draft</Badge>
            <Badge>v3</Badge>
          </div>
        </Section>

        <Section title={t("kit.cards")}>
          <div className="grid grid-cols-3 gap-3">
            <StatTile label="Calls today" value="412" />
            <StatTile label="Answer rate" value="61%" note="+4% vs last week" />
            <StatTile label="Interested" value="38" />
          </div>
        </Section>

        <Section title={t("kit.tabs")}>
          <Tabs
            label="Agent"
            value={tab}
            onChange={setTab}
            tabs={[
              { value: "overview", label: "Overview" },
              { value: "script", label: "Call script" },
              { value: "voice", label: "Voice" },
            ]}
          >
            <p className="text-sm text-muted">Panel: {tab}. Use ← → to move between tabs.</p>
          </Tabs>
        </Section>

        <Section title={t("kit.overlays")}>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => setDialog(true)}>
              {t("kit.openDialog")}
            </Button>
            <Button variant="secondary" onClick={() => setDrawer(true)}>
              {t("kit.openDrawer")}
            </Button>
            <Button variant="secondary" onClick={() => toast(t("kit.toastText"))}>
              {t("kit.showToast")}
            </Button>
          </div>
          <ConfirmDialog
            open={dialog}
            onClose={() => setDialog(false)}
            onConfirm={() => setDialog(false)}
            title={t("kit.dialogTitle")}
            confirmLabel="Stop campaign"
            danger
          >
            {t("kit.dialogBody")}
          </ConfirmDialog>
          <Drawer open={drawer} onClose={() => setDrawer(false)} title={t("kit.drawerTitle")}>
            <div className="space-y-3">
              <div className="flex gap-2">
                <StatusPill tone="hot">Hot lead</StatusPill>
                <StatusPill tone="ok">Consent valid</StatusPill>
              </div>
              <p className="text-muted">{t("kit.drawerBody")}</p>
            </div>
          </Drawer>
        </Section>

        <Section title={t("kit.states")}>
          <div className="space-y-4">
            <LoadingBlock rows={2} />
            <EmptyState title="No follow-ups due" body="When a call needs a callback, it shows up here." />
            <ErrorState
              error={new ApiError(502, "provider_down", "The phone provider did not answer.", "a1b2c3d4")}
              onRetry={() => undefined}
            />
          </div>
        </Section>
      </div>
    </>
  );
}
