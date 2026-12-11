/*
 * The top bar: the ROIzor logo, the breadcrumb with the use case's name (rename it in place) and its version,
 * the modes, then the Assistant (it opens on the right), Share and Go live. The modes:
 *   Design – the spec and the flow on the canvas · Report – what the flow produces each run ·
 *   Runs – every test, sandbox and live run · Manage – its lifecycle (draft, sandbox, live), readiness and settings.
 * Notifications, light/dark and the account live at the bottom of the icon rail.
 */
import { useState, type ReactNode } from "react";
import { SparklesIcon, AlertIcon, LinkIcon, PencilIcon, CheckIcon } from "@/lib/icons";

import { Badge } from "@/components/ui/badge";
import { Breadcrumb } from "@/components/ui/breadcrumb";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Popover } from "@/components/ui/popover";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { Separator } from "@/components/ui/separator";
import { TextField } from "@/components/ui/text-field";
import { Tooltip } from "@/components/ui/tooltip";
import type { Graph } from "@/lib/flow";
import { blockersOf, stageLabel, type Blocker } from "@/lib/lifecycle";
import type { Spec, Stage } from "@/lib/spec";
import { kindOf } from "@/data/taxonomy";
import { Icon } from "./Icon";
import { Logo } from "./Logo";

export type Mode = "design" | "report" | "runs" | "manage";

export { blockersOf, type Blocker } from "@/lib/lifecycle";

/** A button with a Popover under it */
function PopoverButton({ trigger, label, width, align = "end", children }: {
  trigger: (open: boolean, toggle: () => void) => ReactNode;
  label: string;
  width?: number;
  align?: "start" | "center" | "end";
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <span className="anchor">
      {trigger(open, () => setOpen((o) => !o))}
      <Popover open={open} onClose={() => setOpen(false)} align={align} width={width} aria-label={label}>
        {children(() => setOpen(false))}
      </Popover>
    </span>
  );
}

/** Share: copy a link to this use case */
function SharePanel({ title }: { title: string }) {
  const [copied, setCopied] = useState(false);
  const link = `${window.location.origin}/?use-case=${encodeURIComponent(title.toLowerCase().replace(/\s+/g, "-"))}`;
  return (
    <div className="share">
      <strong>Share “{title}”</strong>
      <p className="muted small">Anyone in your ROIzor workspace with the link can view this draft. They can't change it.</p>
      <TextField size="sm" aria-label="Link" value={link} readOnly />
      <Button
        variant="secondary"
        size="sm"
        icon={<Icon icon={copied ? CheckIcon : LinkIcon} />}
        onClick={() => {
          navigator.clipboard?.writeText(link).catch(() => {});
          setCopied(true);
        }}
      >
        {copied ? "Link copied" : "Copy link"}
      </Button>
    </div>
  );
}

/** Go live: what's still missing (each one goes to the step), or a confirm when nothing is */
function GoLivePanel({ blockers, writes, onGo, onShow, close }: { blockers: Blocker[]; writes: boolean; onGo: () => void; onShow: (stepId: string) => void; close: () => void }) {
  if (blockers.length) {
    return (
      <div className="share">
        <strong className="label-row">
          <Icon icon={AlertIcon} /> Not ready to go live
        </strong>
        <p className="muted small">{blockers.length === 1 ? "One thing is missing:" : `${blockers.length} things are missing:`}</p>
        <ul className="golive__list">
          {blockers.map((b) => (
            <li key={b.id}>
              <Button
                variant="ghost"
                size="sm"
                className="golive__item"
                disabled={!b.stepId}
                onClick={() => {
                  if (b.stepId) onShow(b.stepId);
                  close();
                }}
              >
                {b.text}
              </Button>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className="share">
      <strong>Go live with v1?</strong>
      <p className="muted small">{`It runs on its schedule from now on. ${writes ? "Every change still waits for an approval before anything is written." : "It only reads data; nothing is changed."} Manage can pause it or switch it off.`}</p>
      <Button
        variant="primary"
        size="sm"
        onClick={() => {
          onGo();
          close();
        }}
      >
        Go live
      </Button>
    </div>
  );
}

/** The use case's name in the breadcrumb, with a pencil to rename it in place */
function UseCaseName({ title, onRename }: { title: string; onRename: (t: string) => void }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title);
  const save = () => {
    if (draft.trim()) onRename(draft.trim());
    setEditing(false);
  };
  if (editing) {
    return (
      <span className="usecase-name">
        <Breadcrumb className="app-header__crumbs" separator="slash" items={[{ label: "Optimization studio", href: "/new" }]} />
        <span className="muted" aria-hidden>/</span>
        <TextField
          size="sm"
          aria-label="Use case name"
          className="usecase-name__field"
          value={draft}
          autoFocus
          onChange={(e) => setDraft(e.target.value)}
          onBlur={save}
          onKeyDown={(e) => {
            if (e.key === "Enter") save();
            if (e.key === "Escape") setEditing(false);
          }}
        />
      </span>
    );
  }
  return (
    <span className="usecase-name">
      <Breadcrumb className="app-header__crumbs" separator="slash" items={[{ label: "Optimization studio", href: "/new" }, { label: title || "New use case" }]} />
      <Tooltip content="Rename" side="bottom" delay={400}>
        <IconButton
          variant="ghost"
          size="sm"
          icon={PencilIcon}
          label="Rename the use case"
          onClick={() => {
            setDraft(title);
            setEditing(true);
          }}
        />
      </Tooltip>
    </span>
  );
}

export type TopBarProps = {
  mode: Mode;
  onModeChange: (m: Mode) => void;
  title: string;
  onRename: (t: string) => void;
  owner: string;
  graph: Graph;
  spec: Spec;
  stage: Stage;
  onGoLive: () => void;
  onShowStep: (id: string) => void;
  /** The Assistant opens on the right, where the step properties are */
  assistantOpen: boolean;
  onAssistant: () => void;
};

export function TopBar({ mode, onModeChange, title, onRename, owner, graph, spec, stage, onGoLive, onShowStep, assistantOpen, onAssistant }: TopBarProps) {
  const blockers = blockersOf(graph, owner, spec);
  const live = stage === "live";
  return (
    <header className="app-header">
      <div className="app-header__start">
        <a href="/" className="app-header__brand" aria-label="ROIzor Studio home">
          <Logo height={26} />
          <Badge tone="warning" className="app-header__studio">STUDIO</Badge>
        </a>
        <Separator orientation="vertical" className="app-header__sep" />
        <UseCaseName title={title} onRename={onRename} />
        <Badge tone={live ? "success" : stage === "sandbox" ? "info" : "neutral"} dot>{`${stageLabel[stage]}${live && spec.paused ? " · paused" : ""} · v1`}</Badge>
      </div>

      <SegmentedControl<Mode>
        aria-label="Studio mode"
        kind="tabs"
        size="sm"
        value={mode}
        onChange={onModeChange}
        options={[
          { value: "design", label: "Design" },
          { value: "report", label: "Report" },
          { value: "runs", label: "Runs" },
          { value: "manage", label: "Manage" },
        ]}
      />

      <div className="app-header__end">
        <Tooltip content={assistantOpen ? "Close the assistant" : "Assistant"} side="bottom" delay={400}>
          <IconButton variant="ghost" icon={SparklesIcon} label="Assistant" aria-expanded={assistantOpen} pressed={assistantOpen} onClick={onAssistant} />
        </Tooltip>
        <Separator orientation="vertical" className="app-header__sep" />
        <PopoverButton
          label="Share"
          width={320}
          trigger={(open, toggle) => (
            <Button variant="ghost" size="sm" aria-haspopup="dialog" aria-expanded={open} onClick={toggle}>
              Share
            </Button>
          )}
        >
          {() => <SharePanel title={title} />}
        </PopoverButton>
        <PopoverButton
          label="Go live"
          width={320}
          trigger={(open, toggle) => (
            <Button variant="primary" size="sm" aria-haspopup="dialog" aria-expanded={open} onClick={toggle} disabled={live}>
              {live ? "Live" : "Go live"}
            </Button>
          )}
        >
          {(close) => <GoLivePanel blockers={blockers} writes={kindOf(spec.kind).changesSystem} onGo={onGoLive} onShow={onShowStep} close={close} />}
        </PopoverButton>
      </div>
    </header>
  );
}
