/*
 * Component reference: every affectUI component the Studio page uses, with each variant and state it uses.
 * It imports the same affectUI files and the same Studio parts, so it stays an accurate reference.
 */
import { useState, type ReactNode } from "react";
import { UndoIcon, PointerIcon, HandIcon, BriefcaseIcon, XIcon, SparklesIcon, ChevronRightIcon, ArrowRightIcon, CalendarIcon, CircleCheckIcon, BellIcon, SearchIcon, TableIcon } from "@/lib/icons";

import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { IconButton } from "@/components/ui/icon-button";
import { NumberInput } from "@/components/ui/number-input";
import { Popover } from "@/components/ui/popover";
import { LogoutIcon, ProfileMenu, SettingsIcon } from "@/components/ui/profile-menu";
import { ScrollArea } from "@/components/ui/scroll-area";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Separator } from "@/components/ui/separator";
import { TextArea } from "@/components/ui/text-area";
import { TextField } from "@/components/ui/text-field";
import { Tooltip } from "@/components/ui/tooltip";
import { CodeBlock } from "@/components/ui/code-block";
import { Switch } from "@/components/ui/switch";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { ToggleGroup } from "@/components/ui/toggle-group";
import { NotificationStack } from "@/components/ui/notification-stack";
import { AccountMenu } from "@/components/studio/IconRail";
import { Icon } from "@/components/studio/Icon";
import { Logo } from "@/components/studio/Logo";
import { Link } from "@/lib/router";

import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/select";
import { TagInput } from "@/components/ui/tag-input";
import { kpis, libraryGroups as palette, user } from "@/data/studio-mock";
import { RailButton } from "@/components/studio/IconRail";
import { BlockDetails, BlockPicker, FlowRow, KpiCard, PaletteItem, PaletteSection, SubjectDetails } from "@/components/studio/LibraryPanel";
import { businessAreas } from "@/data/taxonomy";
import { SpecField } from "@/components/studio/SpecFields";
import { kinds } from "@/data/taxonomy";
import { PanelHead, PanelSection } from "@/components/studio/PropertiesPanel";
import { KindTile, StageHeader, StepNode as StepCard, StepStatus } from "@/components/studio/StepNode";

const step = (type: string, title: string, description: string, needs?: string[]) => ({ type, title, description, needs });
const steps = {
  runs: { ...step("schedule", "Runs", "Monday mornings, unattended"), summary: "Unattended" },
  explains: { ...step("explain", "Explains", "What moved and why. Never decides."), summary: "Finance team · 200" },
  compares: { ...step("compare", "Compares", "Actuals against a baseline", ["Set: Compare with"]), unset: true },
  narrative: step("check-narrative", "Checks the narrative", "Every figure must be in the numbers"),
  exception: step("exception", "If a figure isn't in the numbers", "The narrative is held back and the report goes out with the numbers only."),
  delivers: { ...step("deliver", "Delivers the report", "Email to the Finance team", ["Set: Recipients"]), unset: true },
  dropped: { ...step("approval", "Approval", "A person signs off", ["Connect it to the flow"]) },
};

function ToggleGroupDemo() {
  const [tool, setTool] = useState<"select" | "pan">("select");
  return (
    <>
      <State label="Single · sm · icons (select on)">
        <ToggleGroup<"select" | "pan">
          type="single"
          aria-label="Tool"
          size="sm"
          value={tool}
          onChange={(t) => t && setTool(t)}
          items={[
            { value: "select", icon: <Icon icon={PointerIcon} />, ariaLabel: "Select" },
            { value: "pan", icon: <Icon icon={HandIcon} />, ariaLabel: "Pan" },
          ]}
        />
      </State>
      <State label="Disabled">
        <ToggleGroup type="single" aria-label="Tool" size="sm" value="select" disabled items={[{ value: "select", icon: <Icon icon={PointerIcon} />, ariaLabel: "Select" }, { value: "pan", icon: <Icon icon={HandIcon} />, ariaLabel: "Pan" }]} />
      </State>
    </>
  );
}

function SwitchDemo() {
  const [on, setOn] = useState(true);
  return (
    <>
      <State label="On · off (with description)">
        <div className="ref-w"><Switch label="Step active" description={on ? undefined : "Skipped when the flow runs."} checked={on} onChange={(e) => setOn(e.target.checked)} /></div>
      </State>
      <State label="Disabled">
        <div className="ref-w"><Switch label="Step active" checked disabled readOnly /></div>
      </State>
    </>
  );
}

/* ---------- Page scaffolding ---------- */

type Entry = { id: string; name: string; file?: string; usage: string; render: () => ReactNode };

function State({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="ref-state">
      <span className="ref-state__label">{label}</span>
      <div className="ref-state__demo">{children}</div>
    </div>
  );
}

const HOVER_FOCUS = "Hover · Focus";

/* ---------- Demos that need state ---------- */

function SegmentedDemo() {
  const [mode, setMode] = useState("design");
  const [lib, setLib] = useState("blocks");
  const [tab, setTab] = useState("checks");
  return (
    <>
      <State label="Tray · tabs (header mode switch)">
        <SegmentedControl
          aria-label="Mode"
          kind="tabs"
          value={mode}
          onChange={setMode}
          options={[{ value: "design", label: "Design" }, { value: "build", label: "Build" }, { value: "run", label: "Run" }, { value: "manage", label: "Manage" }]}
        />
      </State>
      <State label="Tray · full width (library tabs)">
        <div style={{ width: 280 }}>
          <SegmentedControl
            aria-label="Library"
            kind="tabs"
            fullWidth
            value={lib}
            onChange={setLib}
            options={[{ value: "blocks", label: "Blocks" }, { value: "data", label: "Data" }, { value: "outline", label: "Outline" }]}
          />
        </div>
      </State>
      <State label="Underline (results tabs)">
        <SegmentedControl
          aria-label="Results"
          kind="tabs"
          variant="underline"
          value={tab}
          onChange={setTab}
          options={[{ value: "checks", label: "Checks" }, { value: "simulation", label: "Simulation" }, { value: "runs", label: "Runs" }, { value: "versions", label: "Versions" }]}
        />
      </State>
      <State label={`Selected · ${HOVER_FOCUS}`}>
        <span className="muted">The raised pill or underline marks the selected option; hover or Tab + arrow keys to move.</span>
      </State>
    </>
  );
}

function TextFieldDemo() {
  const [q, setQ] = useState("compare");
  return (
    <>
      <State label="Default · prefix icon · hint · clearable (block search)">
        <TextField aria-label="Search blocks" placeholder="Search blocks" prefix={<Icon icon={SearchIcon} />} value={q} onChange={(e) => setQ(e.target.value)} clearable hint="Drag a block onto the canvas" />
      </State>
      <State label="Label with Badge (Title)">
        <TextField label={<span className="label-row">Title <Badge dot>proposed</Badge></span>} defaultValue="Weekly gross margin report" />
      </State>
      <State label="Empty · placeholder (Owner)">
        <TextField label={<span className="label-row">Owner <Badge tone="warning" dot>needed</Badge></span>} placeholder="Name or team" />
      </State>
      <State label="Error (Owner after Validate)">
        <TextField label="Owner" placeholder="Name or team" error="Add an owner before this goes live." />
      </State>
      <State label={HOVER_FOCUS}>
        <TextField aria-label="Try focus" placeholder="Hover me, or press Tab to focus" />
      </State>
    </>
  );
}

function NumberInputDemo() {
  const [zoom, setZoom] = useState<number | null>(100);
  const [max, setMax] = useState<number | null>(150);
  return (
    <>
      <State label="Default · unit % (canvas zoom)">
        <NumberInput aria-label="Zoom" size="sm" unit="%" value={zoom} onValueChange={setZoom} min={40} max={150} step={10} className="zoom" />
      </State>
      <State label="At the limit – + is disabled">
        <NumberInput aria-label="Zoom at maximum" size="sm" unit="%" value={max} onValueChange={setMax} min={40} max={150} step={10} className="zoom" />
      </State>
    </>
  );
}

function PopoverDemo() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <State label="Closed → open (click the avatar)">
        <AccountMenu />
      </State>
      <State label="Open, anchored to a Button">
        <span className="anchor">
          <Button variant="secondary" size="sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? "Close popover" : "Open popover"}
          </Button>
          <Popover open={open} onClose={() => setOpen(false)} align="start" unstyled>
            <ProfileMenu name={user.name} email={user.email} items={[{ id: "settings", label: "Settings", icon: <SettingsIcon /> }]} />
          </Popover>
        </span>
      </State>
    </>
  );
}

function RailDemo() {
  const [active, setActive] = useState("table");
  return (
    <State label="Default · Selected (pressed) · Hover · Focus">
      <div className="toolbar__group">
        <RailButton icon={SparklesIcon} label="Assistant" active={active === "ai"} onClick={() => setActive("ai")} />
        <RailButton icon={TableIcon} label="Properties" active={active === "table"} onClick={() => setActive("table")} />
        <RailButton icon={BellIcon} label="Alerts" active={active === "bell"} onClick={() => setActive("bell")} />
      </div>
    </State>
  );
}

function SelectDemo() {
  const [baseline, setBaseline] = useState<string | null>(null);
  const [when, setWhen] = useState<string | null>("Every Monday, 07:00");
  return (
    <>
      <State label="Empty · required (error)">
        <Select
          label="Compare with"
          placeholder="Choose a baseline"
          options={["Plan", "Last year", "Last 4 weeks"].map((o) => ({ value: o, label: o }))}
          value={baseline}
          onChange={setBaseline}
          error={baseline ? undefined : "Needed before this step can run."}
        />
      </State>
      <State label="Chosen">
        <Select label="When it runs" options={["Every Monday, 07:00", "Every weekday, 07:00", "On demand"].map((o) => ({ value: o, label: o }))} value={when} onChange={setWhen} />
      </State>
      <State label="With descriptions (Connect to…)">
        <Select
          aria-label="Connect to another step"
          placeholder="Connect to…"
          value={null}
          options={[
            { value: "a", label: "Renders the report", description: "Automated" },
            { value: "b", label: "Explains", description: "AI step" },
          ]}
        />
      </State>
      <State label="Disabled">
        <Select aria-label="Nothing to connect" placeholder="Connect to…" options={[]} value={null} disabled />
      </State>
    </>
  );
}

function TagInputDemo() {
  const [to, setTo] = useState<string[]>([]);
  const [by, setBy] = useState<string[]>(["site", "device"]);
  return (
    <>
      <State label="With chips (Break down by)">
        <TagInput label="Break down by" value={by} onChange={setBy} placeholder="Add a dimension" hint="Press Enter after each one." />
      </State>
      <State label="Empty · required (error)">
        <TagInput label="Recipients" value={to} onChange={setTo} placeholder="name@company.com" error={to.length ? undefined : "Needed before this step can run."} />
      </State>
    </>
  );
}

/* ---------- affectUI components ---------- */

const affectui: Entry[] = [
  {
    id: "avatar",
    name: "Avatar",
    file: "avatar",
    usage: "The signed-in person's initials in the header account button.",
    render: () => (
      <State label="Default · 32 · circle">
        <Avatar name={user.name} size={32} />
      </State>
    ),
  },
  {
    id: "badge",
    name: "Badge",
    file: "badge",
    usage: "Short status and kind labels: spec progress, step kinds, field provenance, readiness.",
    render: () => (
      <>
        <State label="Tones">
          <div className="toolbar__group">
            <Badge>Neutral</Badge>
            <Badge tone="info">Check</Badge>
            <Badge tone="success">Ready</Badge>
            <Badge tone="warning">Spec 3 of 6</Badge>
            <Badge tone="danger">Exception</Badge>
            <Badge tone="purple">AI step</Badge>
          </div>
        </State>
        <State label="Dot">
          <div className="toolbar__group">
            <Badge dot>Draft · v1</Badge>
            <Badge tone="purple" dot>from your description</Badge>
            <Badge tone="warning" dot>needed</Badge>
            <Badge tone="success" dot>Ready</Badge>
          </div>
        </State>
        <State label="Size md · count · icon">
          <div className="toolbar__group">
            <Badge tone="warning" size="md">STUDIO</Badge>
            <Badge count={1} size="md" />
            <Badge icon={<Icon icon={ArrowRightIcon} size={12} />}>Runs in this order</Badge>
          </div>
        </State>
      </>
    ),
  },
  {
    id: "breadcrumb",
    name: "Breadcrumb",
    file: "breadcrumb",
    usage: "Where the use case sits, in the header.",
    render: () => (
      <State label="Chevron separator · link · current page">
        <Breadcrumb separator="chevron" items={[{ label: "Optimization studio", href: "/" }, { label: "New use case" }]} />
      </State>
    ),
  },
  {
    id: "button",
    name: "Button",
    file: "button",
    usage: "Toolbar actions, block group toggles, “Set: …” fixes on steps, connections, Duplicate and Delete step.",
    render: () => (
      <>
        <State label="Variants · sm">
          <div className="toolbar__group">
            <Button variant="primary" size="sm">Go live</Button>
            <Button variant="secondary" size="sm">Validate</Button>
            <Button variant="ghost" size="sm">Share</Button>
            <Button variant="destructive" size="sm">Delete step</Button>
          </div>
        </State>
        <State label="Icon before · icon after">
          <div className="toolbar__group">
            <Button variant="secondary" size="sm" icon={<Icon icon={CircleCheckIcon} />}>Add a KPI from the registry</Button>
            <Button variant="ghost" size="sm" iconRight={<Icon icon={ChevronRightIcon} />}>Sources</Button>
          </div>
        </State>
        <State label="Loading (while validating)">
          <Button variant="secondary" size="sm" loading>Validate</Button>
        </State>
        <State label="Disabled">
          <Button variant="ghost" size="sm" iconRight={<Icon icon={ChevronRightIcon} />} disabled>Write · Not used for this kind</Button>
        </State>
        <State label={HOVER_FOCUS}>
          <div className="toolbar__group">
            <Button variant="primary" size="sm">Hover or Tab</Button>
            <Button variant="secondary" size="sm">Hover or Tab</Button>
          </div>
        </State>
      </>
    ),
  },
  {
    id: "card",
    name: "Card",
    file: "card",
    usage: "Blocks, steps, KPIs and the “What it will do” summary.",
    render: () => (
      <>
        <State label="Default · header icon + content">
          <div className="ref-w">
            <Card>
              <CardHeader icon={<Icon icon={SparklesIcon} size={18} />} title="What it will do" titleAs="h4" />
              <CardContent>Reads 2 KPIs, compares each with last year and explains what moved.</CardContent>
            </Card>
          </div>
        </State>
        <State label="Interactive (hover lifts) · Selected">
          <div className="ref-pair">
            <StepCard {...steps.runs} />
            <StepCard {...steps.explains} selected />
          </div>
        </State>
        <State label="With footer (unset input)">
          <div className="ref-w">
            <StepCard {...steps.compares} />
          </div>
        </State>
      </>
    ),
  },
  {
    id: "code-block",
    name: "Code Block",
    file: "code-block",
    usage: "A step's output in its properties: the schema, or example data. JSON, wrapped, with copy.",
    render: () => (
      <State label="JSON · wrap · max height · copy">
        <CodeBlock className="ref-w" language="json" wrap maxHeight={200} code={JSON.stringify({ explain: { type: "string", executed_at: "datetime", narrative: "string", figures: "number" } }, null, 2)} />
      </State>
    ),
  },
  {
    id: "empty-state",
    name: "Empty State",
    file: "empty-state",
    usage: "The canvas when every step has been removed, with a first action.",
    render: () => (
      <State label="Default · action">
        <div className="ref-w">
          <EmptyState title="Drag a block here to start" text="Every flow starts with a trigger, then the steps it runs." action={<Button variant="secondary" size="sm">Add a trigger</Button>} />
        </div>
      </State>
    ),
  },
  {
    id: "icon-button",
    name: "Icon Button",
    file: "icon-button",
    usage: "Rails, header actions, a step's + (drag it to connect), undo and redo, fit to view, and close.",
    render: () => (
      <>
        <State label="Ghost · secondary · md · sm">
          <div className="toolbar__group">
            <IconButton variant="ghost" icon={BellIcon} label="Notifications" />
            <IconButton variant="secondary" icon={CalendarIcon} label="Trigger" />
            <IconButton variant="ghost" size="sm" icon={ChevronRightIcon} label="Small ghost" />
          </div>
        </State>
        <State label="Selected (pressed)">
          <IconButton variant="ghost" icon={TableIcon} label="Properties" pressed />
        </State>
        <State label="Disabled">
          <IconButton variant="ghost" size="sm" icon={UndoIcon} label="Undo – nothing to undo yet" disabled />
        </State>
        <State label={HOVER_FOCUS}>
          <IconButton variant="ghost" icon={SparklesIcon} label="Hover or Tab" />
        </State>
      </>
    ),
  },
  { id: "number-input", name: "Number Input", file: "number-input", usage: "Canvas zoom (40–150%) and numeric step settings, e.g. a threshold in %.", render: () => <NumberInputDemo /> },
  { id: "popover", name: "Popover", file: "popover", usage: "Opens the account menu from the header avatar.", render: () => <PopoverDemo /> },
  {
    id: "profile-menu",
    name: "Profile Menu",
    file: "profile-menu",
    usage: "The account card inside the header popover.",
    render: () => (
      <State label="Default">
        <ProfileMenu
          name={user.name}
          email={user.email}
          items={[
            { id: "settings", label: "Settings", icon: <SettingsIcon /> },
            { id: "logout", label: "Log out", icon: <LogoutIcon /> },
          ]}
        />
      </State>
    ),
  },
  {
    id: "scroll-area",
    name: "Scroll Area",
    file: "scroll-area",
    usage: "Scrolls the block library and the properties panels, with soft fades at the edges.",
    render: () => (
      <State label="Vertical · fade">
        <ScrollArea maxHeight={160} fade className="ref-w ref-surface">
          <div className="palette">
            {palette.slice(0, 3).map((g) => (
              <PaletteSection key={g.id} group={g} />
            ))}
          </div>
        </ScrollArea>
      </State>
    ),
  },
  { id: "segmented-control", name: "Segmented Control", file: "segmented-control", usage: "Mode switch, library tabs and results tabs.", render: () => <SegmentedDemo /> },
  { id: "select", name: "Select", file: "select", usage: "Step settings with fixed choices, and “Connect to…” in a step's properties.", render: () => <SelectDemo /> },
  {
    id: "separator",
    name: "Separator",
    file: "separator",
    usage: "Splits groups in the header and toolbar, and sections in a step's properties.",
    render: () => (
      <>
      <State label="Horizontal · label">
        <div className="ref-w"><Separator label="Settings" /></div>
      </State>
      <State label="Vertical">
        <div className="toolbar__group">
          <span>Simulate</span>
          <Separator orientation="vertical" />
          <span>Draft · v1</span>
        </div>
      </State>
      </>
    ),
  },
  {
    id: "notification-stack",
    name: "Notification Stack",
    file: "notification-stack",
    usage: "The bell's Popover in the header: notices stacked, dismiss the front one to see the next.",
    render: () => (
      <State label="Three notices · dismissible">
        <div className="ref-w">
          <NotificationStack
            notices={[
              { id: "a", badge: "KPI", title: "2 KPIs moved to gold", text: "They can be used in live flows.", pattern: "grid" },
              { id: "b", badge: "Spec", title: "Spec 3 of 6 is waiting", text: "Add an owner to this use case.", pattern: "orbit" },
              { id: "c", badge: "Run", title: "Weekly margin report ran", text: "Every figure was checked.", pattern: "rays" },
            ]}
          />
        </div>
      </State>
    ),
  },
  {
    id: "resizable",
    name: "Resizable",
    file: "resizable",
    usage: "The Studio's three panes: drag the line between them, or focus it and use the arrow keys.",
    render: () => (
      <State label="Horizontal · drag or arrow keys · limits">
        <div className="ref-surface ref-resizable">
          <ResizablePanelGroup direction="horizontal">
            <ResizablePanel id="ref-a" defaultSize={35} minSize={20} maxSize={60}>
              <p className="muted small ref-pad">Library</p>
            </ResizablePanel>
            <ResizableHandle aria-label="Resize" />
            <ResizablePanel id="ref-b">
              <p className="muted small ref-pad">Canvas</p>
            </ResizablePanel>
          </ResizablePanelGroup>
        </div>
      </State>
    ),
  },
  {
    id: "toggle-group",
    name: "Toggle Group",
    file: "toggle-group",
    usage: "The canvas toolbar's select and pan tools: one is always on.",
    render: () => <ToggleGroupDemo />,
  },
  {
    id: "switch",
    name: "Switch",
    file: "switch",
    usage: "Turns a step on or off in its properties.",
    render: () => <SwitchDemo />,
  },
  { id: "tag-input", name: "Tag Input", file: "tag-input", usage: "Step settings that take several values: recipients, dimensions.", render: () => <TagInputDemo /> },
  {
    id: "text-area",
    name: "Text Area",
    file: "text-area",
    usage: "The use case goal, growing with the text.",
    render: () => (
      <>
        <State label="Default · label with Badge · auto-grow">
          <TextArea
            className="ref-w"
            label={<span className="label-row">Goal <Badge tone="purple" dot>from your description</Badge></span>}
            defaultValue="Every Monday, explain gross margin by category and channel against plan and last year, for the Finance team."
            minRows={3}
            maxRows={6}
          />
        </State>
        <State label={HOVER_FOCUS}>
          <TextArea className="ref-w" aria-label="Try focus" placeholder="Hover me, or press Tab to focus" minRows={2} />
        </State>
      </>
    ),
  },
  { id: "text-field", name: "Text Field", file: "text-field", usage: "Block search, use case title and owner.", render: () => <TextFieldDemo /> },
  {
    id: "tooltip",
    name: "Tooltip",
    file: "tooltip",
    usage: "A block's description in the library, and the keyboard shortcuts on the canvas toolbar.",
    render: () => (
      <>
        <State label="Side right · 500ms delay (library blocks) · hover or focus">
          <Tooltip content="Reads data already in ROIzor. Changes nothing." side="right" delay={500}>
            <Button variant="ghost" size="sm">Browse existing data</Button>
          </Tooltip>
        </State>
        <State label="Default side (top) · on an IconButton">
          <Tooltip content="Delete · ⌘Z undo · ⇧1 fit">
            <IconButton variant="ghost" size="sm" icon={UndoIcon} label="Keyboard shortcuts" />
          </Tooltip>
        </State>
      </>
    ),
  },
];

/* ---------- Studio parts (compositions of the components above) ---------- */

const parts: Entry[] = [
  {
    id: "palette-item",
    name: "PaletteItem",
    usage: "Ghost Button (sm) with the block's icon: drag it onto the canvas or click to add it after the selected step. A Tooltip gives its description.",
    render: () => (
      <State label={`Default · ${HOVER_FOCUS} (hover shows the Tooltip) · draggable`}>
        <div className="ref-w ref-surface palette">
          <PaletteItem type="browse" />
          <PaletteItem type="explain" />
        </div>
      </State>
    ),
  },
  {
    id: "palette-section",
    name: "PaletteSection",
    usage: "A quiet uppercase heading with its count, then PaletteItems.",
    render: () => (
      <State label="Default">
        <div className="ref-w ref-surface palette"><PaletteSection group={palette[3]} /></div>
      </State>
    ),
  },
  {
    id: "panel-section",
    name: "PanelSection",
    usage: "A section of a side panel: uppercase heading, an optional status Badge, then its fields.",
    render: () => (
      <State label="With status">
        <div className="ref-w ref-surface">
          <PanelSection title="KPIs" aside={<Badge tone="warning" dot>2 in gold</Badge>}>
            <KpiCard {...kpis[0]} />
          </PanelSection>
        </div>
      </State>
    ),
  },
  {
    id: "stage-header",
    name: "StageHeader",
    usage: "Badge count + title + Badge, above each stage column on the canvas.",
    render: () => (
      <State label="Default">
        <div className="ref-w"><StageHeader number={2} title="Understand" steps={3} /></div>
      </State>
    ),
  },
  {
    id: "step-card",
    name: "StepNode",
    usage: "A step on the canvas, laid out like affectUI's Agent Fleet cards: in the Card, the icon beside the title with its kind underneath, the status (StepStatus) pinned in the top-right corner just above the title, so the title runs the full width over up to two lines, then what it does on one line; the footer tray shows its settings in mono, or a “Set: …” Button for what's missing, on the left and the latest run time on the right.",
    render: () => (
      <>
        <State label="Kinds: automated · AI · check · exception">
          <div className="ref-quad">
            <StepCard {...steps.runs} />
            <StepCard {...steps.explains} />
            <StepCard {...steps.narrative} />
            <StepCard {...steps.exception} />
          </div>
        </State>
        <State label="Trigger · not configured · selected (as the Studio opens)">
          <div className="ref-w"><StepCard type="trigger" title="Trigger" description="Starts the flow" needs={["Set: When it runs"]} unset selected /></div>
        </State>
        <State label="Selected">
          <div className="ref-w"><StepCard {...steps.explains} selected /></div>
        </State>
        <State label="Not configured · not connected">
          <div className="ref-pair">
            <StepCard {...steps.delivers} />
            <StepCard {...steps.dropped} />
          </div>
        </State>
        <State label="Off (skipped when the flow runs)">
          <div className="ref-w"><StepCard {...steps.runs} off /></div>
        </State>
      </>
    ),
  },
  {
    id: "kind-tile",
    name: "KindTile",
    usage: "A block's icon on a soft tile in its kind's colour: an icon-only Badge in that kind's tone. On step cards, library rows and the properties header.",
    render: () => (
      <State label="Trigger · automated · AI · check · approval · exception · small (library)">
        <div className="toolbar__group">
          <KindTile type="trigger" />
          <KindTile type="compare" />
          <KindTile type="explain" />
          <KindTile type="check-narrative" />
          <KindTile type="approval" />
          <KindTile type="exception" />
          <KindTile type="explain" small />
        </div>
      </State>
    ),
  },
  {
    id: "step-status",
    name: "StepStatus",
    usage: "The status Badge on a step's card and in its properties.",
    render: () => (
      <State label="Ready · Not configured · Not connected · Off · exception path · while simulating: running, done, skipped">
        <div className="toolbar__group">
          <StepStatus />
          <StepStatus needs={["Set: Approver"]} unset />
          <StepStatus needs={["Connect it to the flow"]} />
          <StepStatus off />
          <StepStatus kind="exception" />
          <StepStatus run="running" />
          <StepStatus run="done" />
          <StepStatus run="skipped" />
        </div>
      </State>
    ),
  },
  {
    id: "block-picker",
    name: "BlockPicker",
    usage: "The + on the canvas toolbar and under a step that leads nowhere: a Text Field search over the grouped library, in a Popover.",
    render: () => (
      <State label="Default (shown inline here; on the canvas it opens in a Popover)">
        <div className="ref-w ref-surface ref-pad"><BlockPicker onPick={() => {}} /></div>
      </State>
    ),
  },
  {
    id: "panel-head",
    name: "PanelHead",
    usage: "Top of a side panel: the step's icon on a tile, its name and kind · stage, then ghost Icon Buttons.",
    render: () => (
      <State label="Step · use case (no actions)">
        <div className="ref-w ref-surface">
          <PanelHead
            icon={SparklesIcon}
            title="Explains"
            subtitle="AI step · Stage 2, Understand"
            actions={<IconButton variant="ghost" size="sm" icon={XIcon} label="Close" />}
          />
          <PanelHead icon={BriefcaseIcon} title="Weekly gross margin report" subtitle="Use case · Draft v1" />
        </div>
      </State>
    ),
  },
  {
    id: "block-details",
    name: "BlockDetails",
    usage: "Docked under the blocks in the left panel for the block last clicked or dragged: on a gray well set apart from the list: its kind, then on a white card how it runs, what it reads, what you set, what it passes on and its test-run time, with Add.",
    render: () => (
      <State label="Check · Approval">
        <div className="ref-w ref-surface">
          <BlockDetails type="cover-threshold" onAdd={() => {}} onClose={() => {}} />
        </div>
        <div className="ref-w ref-surface">
          <BlockDetails type="approval" onAdd={() => {}} />
        </div>
      </State>
    ),
  },
  {
    id: "subject-details",
    name: "SubjectDetails",
    usage: "Docked at the bottom of the left panel while picking the subject area (one at a time), under a full-width divider: its KPIs (each with its icon) and gold tables as short rows, then the full-width button.",
    render: () => (
      <State label="Margin & sales">
        <div className="ref-w ref-surface">
          <SubjectDetails
            area={businessAreas.find((a) => a.id === "finance")!.subjectAreas[0]}
            covered={["Gross margin %"]}
            action={<Button variant="primary" size="sm" className="details__button">Show its blocks</Button>}
          />
        </div>
      </State>
    ),
  },
  {
    id: "spec-field",
    name: "SpecField",
    usage: "A spec field on the start screen and in the Outline: its affectUI control and its state Badge – needed, proposed (with Accept), default or set.",
    render: () => (
      <State label="Needed · Proposed · Default · Set">
        <div className="ref-w onb-list">
          <SpecField field={kinds[0].fields[1]} area={null} status="needed" value={[]} onChange={() => {}} onAccept={() => {}} />
          <SpecField field={kinds[0].fields[2]} area={null} status="proposed" value={["store", "week"]} onChange={() => {}} onAccept={() => {}} />
          <SpecField field={kinds[0].fields[3]} area={null} status="default" value="Period before" onChange={() => {}} onAccept={() => {}} />
          <SpecField field={kinds[0].fields[0]} area={null} status="set" value="Every Monday, explain gross margin to the Finance team" onChange={() => {}} onAccept={() => {}} />
        </div>
      </State>
    ),
  },
  { id: "kpi-card", name: "KpiCard", usage: "Card with the KPI's registry id.", render: () => <State label="Default"><div className="ref-w"><KpiCard {...kpis[0]} /></div></State> },
  {
    id: "flow-row",
    name: "FlowRow",
    usage: "One step of the Outline's run order: a numbered dot on the joining line (green ready, gold needs input, purple selected), the step's name and its state; the whole row selects the step.",
    render: () => (
      <State label="Ready · Selected · Needs input">
        <ol className="flow-list ref-w">
          <FlowRow index={1} label="Runs" ready />
          <FlowRow index={2} label="Reads 2 KPIs" ready current />
          <FlowRow index={3} label="Compares" ready={false} />
        </ol>
      </State>
    ),
  },
  { id: "rail-button", name: "RailButton", usage: "Ghost Icon Button, pressed while its section is open.", render: () => <RailDemo /> },
];

function Section({ entry }: { entry: Entry }) {
  return (
    <section className="ref-item" id={entry.id}>
      <header className="ref-item__head">
        <h3>{entry.name}</h3>
        {entry.file && <code>src/components/ui/{entry.file}.tsx</code>}
      </header>
      <p className="muted">{entry.usage}</p>
      <div className="ref-item__states">{entry.render()}</div>
    </section>
  );
}

export default function ComponentsPage() {
  return (
    <div className="ref">
      <header className="ref__header">
        <Link to="/" aria-label="Back to the Studio">
          <Logo height={24} />
        </Link>
        <Button variant="ghost" size="sm" onClick={() => history.length > 1 ? history.back() : (location.href = "/")}>
          Back to the Studio
        </Button>
      </header>
      <div className="ref__layout">
        <nav className="ref__nav" aria-label="Components">
          <span className="eyebrow">affectUI · {affectui.length}</span>
          {affectui.map((e) => (
            <a key={e.id} href={`#${e.id}`}>{e.name}</a>
          ))}
          <span className="eyebrow">Studio parts · {parts.length}</span>
          {parts.map((e) => (
            <a key={e.id} href={`#${e.id}`}>{e.name}</a>
          ))}
        </nav>
        <main className="ref__main">
          <h1>Component reference</h1>
          <p className="muted">
            Every affectUI component on the Studio page, in affectUI's default style, with each variant and state the Studio uses.
            Hover and focus are live: point at a component or press Tab.
          </p>
          <h2>affectUI components</h2>
          {affectui.map((e) => <Section key={e.id} entry={e} />)}
          <h2>Studio parts</h2>
          <p className="muted">The Studio's own pieces, built only from the components above.</p>
          {parts.map((e) => <Section key={e.id} entry={e} />)}
        </main>
      </div>
    </div>
  );
}
