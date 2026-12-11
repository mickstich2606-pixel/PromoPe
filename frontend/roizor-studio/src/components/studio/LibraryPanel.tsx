/*
 * The library on the left: Blocks, Data and Outline.
 *
 * Blocks starts with the business area and its subject areas: pick the one data domain the use case draws on (its
 * KPIs and gold tables show in the details at the bottom), then its blocks show with the core blocks that are
 * always there. The scope line (← Finance / Margin & sales) goes back to change it. Click a block to read what it
 * does and how it runs, in the details at the bottom of the panel (add it from there, or double-click); drag it onto
 * the canvas to place it.
 */
import { useRef, useState, type DragEvent, type ReactNode } from "react";
import { ArrowLeftIcon, ChevronDownIcon, ChevronRightIcon, ArrowRightIcon, GripIcon, PlusIcon, SearchIcon, TableIcon, XIcon } from "@/lib/icons";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { IconButton } from "@/components/ui/icon-button";
import { Select } from "@/components/ui/select";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { ScrollArea } from "@/components/ui/scroll-area";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { TextField } from "@/components/ui/text-field";
import { TextArea } from "@/components/ui/text-area";
import { Tooltip } from "@/components/ui/tooltip";
import { blockTypes, paletteDescription, type PaletteGroup } from "@/data/studio-mock";
import { businessAreas, type SubjectArea } from "@/data/taxonomy";
import { blockInfo } from "@/lib/blockInfo";
import { DRAG_MIME, isStep, kindLabel, needsOf, runOrder } from "@/lib/flow";
import { countStates, covers, groupFields, kpisOf, statusOf, useScope, valueOf, type ScopeGroup } from "@/lib/intake";
import type { Spec } from "@/lib/spec";
import type { Flow } from "@/lib/useFlow";
import { kpiIcon } from "@/lib/kpiIcon";
import { Icon } from "./Icon";
import { PanelSection } from "./PropertiesPanel";
import { KindTile } from "./StepNode";
import { FieldHead, SpecField } from "./SpecFields";

/**
 * One block in the library: a bordered row (affectUI's secondary Button) with the block's icon, its name and a
 * drag handle. Drag it onto the canvas. In the left panel a click shows its details (and a double-click adds it
 * after the selected step); `compact` is the plain one-line version for the block picker, where a click adds it.
 */
export function PaletteItem({ type, onAdd, onInspect, inspected, compact }: {
  type: string;
  onAdd?: (type: string) => void;
  /** Shows the block's details instead of adding it on a click */
  onInspect?: (type: string) => void;
  inspected?: boolean;
  compact?: boolean;
}) {
  const def = blockTypes[type];
  const onDragStart = (e: DragEvent<HTMLButtonElement>) => {
    e.dataTransfer.setData(DRAG_MIME, type);
    e.dataTransfer.setData("text/plain", def.title);
    e.dataTransfer.effectAllowed = "copy";
    onInspect?.(type);
  };
  const what = paletteDescription[type] ?? def.description;
  const button = (
    <Button
      variant={compact ? "ghost" : "secondary"}
      size={compact ? "sm" : "md"}
      className="palette-item"
      data-compact={compact || undefined}
      data-inspected={inspected || undefined}
      aria-pressed={onInspect ? !!inspected : undefined}
      iconRight={compact ? undefined : <Icon icon={GripIcon} />}
      draggable
      onDragStart={onDragStart}
      onClick={() => (onInspect ? onInspect(type) : onAdd?.(type))}
      onDoubleClick={() => onInspect && onAdd?.(type)}
      aria-label={
        onInspect
          ? `${def.title}: ${what}. Click for details, double-click to add after the selected step, or drag onto the canvas.`
          : `${def.title}: ${what}. Click to add after the selected step, or drag onto the canvas.`
      }
    >
      {/* The tile goes in the label: the Button's icon slot is icon-sized and would clip it */}
      <span className="palette-item__who">
        <KindTile type={type} small />
        {def.title}
      </span>
    </Button>
  );
  // In the panel the details say it all; in the picker, the description shows on hover
  return onInspect ? (
    button
  ) : (
    <Tooltip content={what} side="right" delay={500}>
      {button}
    </Tooltip>
  );
}

/** A group of blocks under a quiet heading with its count; a subject area's group also lists its gold tables.
 *  A collapsible group (the core blocks) starts folded unless `open` */
export function PaletteSection({ group, onAdd, onInspect, inspected, compact, open: openProp }: {
  group: ScopeGroup | PaletteGroup;
  onAdd?: (type: string) => void;
  onInspect?: (type: string) => void;
  inspected?: string | null;
  compact?: boolean;
  open?: boolean;
}) {
  const g = group as ScopeGroup;
  const [open, setOpen] = useState(false);
  const shown = !g.collapsible || compact || openProp || open;
  return (
    <section className="palette-group" aria-label={group.title}>
      {g.collapsible && !compact ? (
        <button type="button" className="eyebrow palette-group__title palette-group__toggle" aria-expanded={shown} onClick={() => setOpen((o) => !o)}>
          <Icon icon={shown ? ChevronDownIcon : ChevronRightIcon} size={12} />
          {group.title} <span className="eyebrow__count">{group.types.length}</span>
          {!shown && <span className="muted palette-group__hint">Always available</span>}
        </button>
      ) : (
        <h3 className="eyebrow palette-group__title">
          {g.icon && !compact && <Icon icon={g.icon} size={12} />}
          {group.title} <span className="eyebrow__count">{group.types.length}</span>
        </h3>
      )}
      {g.tables && !compact && (
        <ul className="palette-group__tables" aria-label={`Tables in ${group.title}`}>
          {g.tables.map((t) => <li key={t}>{t}</li>)}
        </ul>
      )}
      {shown && (
        <div className="palette-group__list">
          {group.types.map((t) => (
            <PaletteItem key={t} type={t} onAdd={onAdd} onInspect={onInspect} inspected={inspected === t} compact={compact} />
          ))}
        </div>
      )}
    </section>
  );
}

/** The details docked at the bottom of the left panel, set apart from the list on a gray well (as a canvas card's
 *  tray): the head on the well, the description and facts on a white card, then a line of text over a full-width
 *  button on the well again */
export function DetailsPanel({ label, head, children, note, action, onClose }: {
  label: string;
  head: ReactNode;
  children: ReactNode;
  note?: ReactNode;
  action?: ReactNode;
  onClose?: () => void;
}) {
  return (
    <section className="details" aria-label={label} aria-live="polite">
      <header className="details__head">
        {head}
        {onClose && <IconButton variant="ghost" size="sm" icon={XIcon} label={`Close: ${label}`} onClick={onClose} />}
      </header>
      <div className="details__body">
        <div className="details__card">{children}</div>
      </div>
      {(note || action) && (
        <footer className="details__foot">
          {note && <p className="muted small">{note}</p>}
          {action}
        </footer>
      )}
    </section>
  );
}

/** One fact in the details: its label over its value */
function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="details__fact">
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** Table or field names, each as a small code chip */
function Chips({ items }: { items: string[] }) {
  return (
    <span className="details__chips">
      {items.map((t) => (
        <code key={t} className="details__chip">{t}</code>
      ))}
    </span>
  );
}

/** What a block does and how it runs: in the left panel, under the blocks, for the block last clicked or dragged */
export function BlockDetails({ type, onAdd, addLabel, onClose }: { type: string; onAdd?: () => void; addLabel?: string; onClose?: () => void }) {
  const def = blockTypes[type];
  const info = blockInfo(type);
  return (
    <DetailsPanel
      label={`About ${def.title}`}
      onClose={onClose}
      head={
        <>
          <KindTile type={type} />
          <span className="details__name">
            <span className="details__title" title={def.title}>{def.title}</span>
            <span className="details__sub">{info.from ? `${kindLabel[def.kind]} · ${info.from.name}` : kindLabel[def.kind]}</span>
          </span>
        </>
      }
      note={onAdd ? "Double-click it in the list, or drag it onto the canvas to place it." : undefined}
      action={
        onAdd && (
          <Button variant="primary" size="sm" className="details__button" icon={<Icon icon={PlusIcon} />} onClick={onAdd}>
            {addLabel ?? "Add to the flow"}
          </Button>
        )
      }
    >
      <p className="details__desc">{paletteDescription[type] ?? def.description}</p>
      <dl className="details__facts">
        <Fact label="How it runs">{info.how}</Fact>
        {info.from && (
          <Fact label="Reads">
            <Chips items={info.from.tables} />
          </Fact>
        )}
        <Fact label="You set">
          {info.settings.length ? (
            <ul className="details__settings">
              {info.settings.map((f) => (
                <li key={f.label}>
                  <span>{f.label}</span>
                  {f.required && <Badge tone="warning">needed</Badge>}
                </li>
              ))}
            </ul>
          ) : (
            "Nothing – it works as is"
          )}
        </Fact>
        <Fact label="Passes on">
          <Chips items={info.output} />
        </Fact>
        <Fact label="In a test run">{info.runTime}</Fact>
      </dl>
    </DetailsPanel>
  );
}

/** A subject area's KPIs (each with its icon; the ones you asked for say so) and gold tables, at the bottom of the left
 *  panel while picking, then Show its blocks. Kept short: its blocks are one click away, so they aren't listed here */
export function SubjectDetails({ area, areaName, covered, action, onClose }: {
  area: SubjectArea;
  /** The business area it belongs to, shown over its name */
  areaName?: string;
  covered: string[];
  action?: ReactNode;
  onClose?: () => void;
}) {
  return (
    <DetailsPanel
      label={`About ${area.name}`}
      onClose={onClose}
      head={
        <>
          <span className="subject__tile">
            <Icon icon={area.icon} size={16} />
          </span>
          <span className="details__name">
            {areaName && <span className="details__eyebrow muted">{areaName}</span>}
            <span className="details__title" title={area.name}>{area.name}</span>
          </span>
        </>
      }
      action={action}
    >
      <section className="details__group" aria-label="KPIs">
        <h4 className="details__label">KPIs</h4>
        <ul className="details__list">
          {area.kpis.map((k) => {
            const asked = covers({ ...area, kpis: [k] }, covered).length > 0;
            return (
              <li key={k} className="details__row">
                <Icon icon={kpiIcon(k)} size={15} className="details__dim" />
                <span>{k}</span>
                {asked && <Badge tone="success" className="details__aside">Asked for</Badge>}
              </li>
            );
          })}
        </ul>
      </section>
      <section className="details__group" aria-label="Gold tables">
        <h4 className="details__label">Gold tables</h4>
        <ul className="details__list">
          {area.goldTables.map((t) => (
            <li key={t} className="details__row">
              <Icon icon={TableIcon} size={15} className="details__dim" />
              <span className="mono details__mono">{t}</span>
            </li>
          ))}
        </ul>
      </section>
    </DetailsPanel>
  );
}

/**
 * Pick a block to add: a search field over the grouped library, in a Popover.
 * Used by the canvas toolbar's + and by the + under a step that leads nowhere yet.
 */
export function BlockPicker({ onPick }: { onPick: (type: string) => void }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  // Only what the use case's subject areas unlock, plus the blocks that are always there
  const groups = useScope().groups
    .map((g) => ({ ...g, types: g.types.filter((t) => !q || `${blockTypes[t].title} ${blockTypes[t].description}`.toLowerCase().includes(q)) }))
    .filter((g) => g.types.length);
  return (
    <div className="picker">
      <TextField
        aria-label="Search blocks"
        placeholder="Search blocks…"
        size="sm"
        prefix={<Icon icon={SearchIcon} />}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        autoFocus
      />
      <ScrollArea className="picker__list" fade>
        <div className="palette">
          {groups.map((g) => (
            <PaletteSection key={g.id} group={g} onAdd={onPick} compact />
          ))}
          {!groups.length && <p className="muted small panel__empty">No blocks match “{query}”.</p>}
        </div>
      </ScrollArea>
    </div>
  );
}

/** A KPI picked from the registry */
export function KpiCard({ title, id, name = title }: { title: string; id: string; /** The KPI's own name, for its icon */ name?: string }) {
  return (
    <Card>
      <CardHeader icon={<Icon icon={kpiIcon(name)} size={18} />} title={title} description={<code>{id}</code>} titleAs="h4" />
    </Card>
  );
}

/** One step of the Outline's run order: a numbered dot on the line that joins the steps (green when ready, gold
 *  when it needs input, purple while it's selected), its name, and its state in words */
export function FlowRow({ index, label, ready, current, onSelect }: { index: number; label: string; ready: boolean; current?: boolean; onSelect?: () => void }) {
  return (
    <li className="flow-row" data-state={ready ? "ready" : "needs"} data-current={current || undefined}>
      <button type="button" className="flow-row__label" onClick={onSelect} aria-current={current ? "step" : undefined}>
        {/* The number comes from data-n, so the button's text starts with the step's name */}
        <span className="flow-row__n" data-n={index} aria-hidden="true" />
        <span className="flow-row__text">
          <span className="flow-row__title">{label}</span>
          <span className="flow-row__state">{ready ? "Ready" : "Needs input"}</span>
        </span>
      </button>
    </li>
  );
}

export type UseCase = { title: string; goal: string; owner: string };

/** The library's tabs, by the section the Studio keeps open ("flow" is the Outline) */
const tabOfSection: Record<string, string> = { blocks: "blocks", data: "data", flow: "outline" };
const sectionOfTab: Record<string, string> = { blocks: "blocks", data: "data", outline: "flow" };

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** A subject area, one at a time: click the row for its tables, KPIs and blocks in the details at the bottom of the
 *  panel; the arrow goes straight to its blocks */
function SubjectRow({ area, selected, onPick, onOpen, suggested }: { area: SubjectArea; selected: boolean; onPick: () => void; onOpen: () => void; suggested: boolean }) {
  return (
    <div className="subject" data-selected={selected || undefined}>
      <button type="button" role="radio" aria-checked={selected} className="subject__main" onClick={onPick}>
        <span className="subject__tile">
          <Icon icon={area.icon} size={16} />
        </span>
        <span className="subject__text">
          <span className="subject__name">{area.name}</span>
          {suggested && <span className="subject__hint small">Suggested</span>}
        </span>
      </button>
      <Tooltip content="Show its blocks" side="right" delay={400}>
        <IconButton variant="ghost" size="sm" icon={ArrowRightIcon} label={`Show the ${area.name} blocks`} onClick={onOpen} />
      </Tooltip>
    </div>
  );
}

/** A gold table in the Data tab: drag it onto the canvas as a source */
function TableItem({ table }: { table: string }) {
  return (
    <Button
      variant="secondary"
      size="sm"
      className="palette-item"
      iconRight={<Icon icon={GripIcon} />}
      draggable
      onDragStart={(e) => {
        // A source block that reads this table
        e.dataTransfer.setData(DRAG_MIME, `browse|table=${encodeURIComponent(table)}`);
        e.dataTransfer.setData("text/plain", table);
        e.dataTransfer.effectAllowed = "copy";
      }}
      aria-label={`${table}: drag onto the canvas to read this table`}
    >
      <span className="palette-item__who">
        <Icon icon={TableIcon} />
        <span className="mono">{table}</span>
      </span>
    </Button>
  );
}

export function LibraryPanel({ flow, onAdd, useCase, onUseCase, validated, section, onSection, spec, onSpec }: {
  flow: Flow;
  onAdd: (type: string) => void;
  useCase: UseCase;
  onUseCase: (u: UseCase) => void;
  validated: boolean;
  /** The rail section that's open */
  section: string;
  onSection: (id: string) => void;
  /** The use case's spec: its kind, business area, subject areas and intake values */
  spec: Spec;
  onSpec: (f: (s: Spec) => Spec) => void;
}) {
  const tab = tabOfSection[section];
  const setTab = (t: string) => onSection(sectionOfTab[t]);
  const scope = useScope();
  const [query, setQuery] = useState("");
  const [inspected, setInspected] = useState<string | null>(null);
  /** The subject area's details: open while you pick, until you close them; picking a row opens them again */
  const [subjectOpen, setSubjectOpen] = useState(true);
  const panelRef = useRef<HTMLDivElement>(null);
  const q = query.trim().toLowerCase();
  const picking = !spec.subjectsPicked || !scope.subjects.length;
  const groups = scope.groups
    .map((g) => ({
      ...g,
      types: g.types.filter((t) => !q || `${blockTypes[t].title} ${blockTypes[t].description}`.toLowerCase().includes(q)),
    }))
    .filter((g) => g.types.length);
  const steps = runOrder(flow.graph).filter(isStep);
  const areaSubjects = scope.area?.subjectAreas ?? [];
  const askedKpis = Array.isArray(spec.values.kpis) ? (spec.values.kpis as string[]) : [];
  const flowKpis = kpisOf(spec);
  const chosen = areaSubjects.find((s) => s.id === spec.subjects[0]) ?? null;
  const selectedTitle = flow.graph.nodes.find((n) => n.id === flow.selected)?.title;

  /** One subject area at a time */
  const pickSubject = (id: string) => {
    onSpec((s) => ({ ...s, subjects: [id] }));
    setSubjectOpen(true);
  };
  const changeSubject = () => {
    onSpec((s) => ({ ...s, subjectsPicked: false }));
    setInspected(null);
  };
  const setArea = (id: string) => {
    if (id === spec.area) return;
    // A new business area has its own subject areas: pick again
    onSpec((s) => ({ ...s, area: id, subjects: [], subjectsPicked: false }));
    setInspected(null);
  };

  const areaSelect = (
    <Select
      aria-label="Business area"
      label="Business area"
      size="sm"
      value={spec.area}
      onChange={setArea}
      options={businessAreas.map((a) => ({
        value: a.id,
        label: a.name,
        icon: <Icon icon={a.icon} />,
        description: a.subjectAreas.length ? plural(a.subjectAreas.length, "subject area") : "Coming soon",
        disabled: !a.subjectAreas.length,
      }))}
    />
  );

  /** What the details box under the list shows: the subject area chosen while picking, else the block last clicked.
   *  Nothing chosen, no box: the list keeps the room instead of an empty placeholder. */
  const details =
    tab === "blocks" && picking && subjectOpen && chosen ? (
      <SubjectDetails
        area={chosen}
        areaName={scope.area?.name}
        covered={covers(chosen, askedKpis)}
        onClose={() => {
          setSubjectOpen(false);
          // Back to the subject area's row, so the keyboard doesn't lose its place
          requestAnimationFrame(() => panelRef.current?.querySelector<HTMLElement>(".subject[data-selected] .subject__main")?.focus());
        }}
        action={
          <Button variant="primary" size="sm" className="details__button" iconRight={<Icon icon={ArrowRightIcon} />} onClick={() => onSpec((s) => ({ ...s, subjectsPicked: true }))}>
            Show its blocks
          </Button>
        }
      />
    ) : tab === "blocks" && !picking && inspected && blockTypes[inspected] ? (
      <BlockDetails
        type={inspected}
        onAdd={() => onAdd(inspected)}
        addLabel={selectedTitle ? `Add after ${selectedTitle}` : "Add to the flow"}
        onClose={() => setInspected(null)}
      />
    ) : null;

  return (
    <div className="panel" role="region" aria-label="Library" ref={panelRef}>
      <div className="panel__head">
        <SegmentedControl
          aria-label="Library"
          kind="tabs"
          size="sm"
          fullWidth
          value={tab}
          onChange={setTab}
          options={[
            { value: "blocks", label: "Blocks" },
            { value: "data", label: "Data" },
            { value: "outline", label: "Outline" },
          ]}
        />
        {tab !== "outline" && picking && tab === "blocks" && areaSelect}
        {tab !== "outline" && !picking && (
          /* Where the blocks and tables come from, on one line: back changes the subject area */
          <div className="scope-bar">
            <IconButton variant="ghost" size="sm" icon={ArrowLeftIcon} label="Change the subject area" onClick={changeSubject} />
            <span className="scope-bar__path" title={`${scope.area?.name} / ${chosen?.name}`}>
              <span className="muted">{scope.area?.name}</span>
              <span className="muted" aria-hidden>/</span>
              {chosen && <Icon icon={chosen.icon} size={14} />}
              <span className="scope-bar__subject">{chosen?.name}</span>
            </span>
          </div>
        )}
        {tab === "blocks" && !picking && (
          <TextField
            aria-label="Search blocks"
            placeholder="Search blocks"
            size="sm"
            prefix={<Icon icon={SearchIcon} />}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            clearable
          />
        )}
      </div>
      {/* The list on top and, once there's something to show, the details under it in their own box –
          like the canvas and the run panel: drag the line between them to give either more room. The top pane
          gets a new id when the details open or close, and keeps its React key, so its scroll stays put. */}
      <ResizablePanelGroup direction="vertical" className="panel__split">
        <ResizablePanel key="list" id={details ? (picking ? "list-short-subject" : "list-short") : "list-tall"} minSize={25}>
          <ScrollArea className="panel__body" fade>
            {tab === "blocks" && picking && (
              <div className="subjects">
                <h3 className="eyebrow subjects__title">
                  Subject area <span className="eyebrow__count">{areaSubjects.length}</span>
                </h3>
                <div className="subjects__list" role="radiogroup" aria-label={`Subject areas in ${scope.area?.name ?? "this business area"}`}>
                  {areaSubjects.map((a) => (
                    <SubjectRow
                      key={a.id}
                      area={a}
                      selected={chosen?.id === a.id}
                      onPick={() => pickSubject(a.id)}
                      onOpen={() => onSpec((s) => ({ ...s, subjects: [a.id], subjectsPicked: true }))}
                      suggested={covers(a, askedKpis).length > 0}
                    />
                  ))}
                </div>
              </div>
            )}
            {tab === "blocks" && !picking && (
              <div className="palette">
                {groups.map((g) => (
                  <PaletteSection key={g.id} group={g} onAdd={onAdd} onInspect={setInspected} inspected={inspected} open={!!q} />
                ))}
                {!groups.length && <p className="muted small panel__empty">No blocks match “{query}”.</p>}
                {!scope.kind.changesSystem && !q && (
                  <section className="palette-group" aria-label="Write">
                    <h3 className="eyebrow palette-group__title">Write</h3>
                    <div className="palette-group__list">
                      <Button variant="secondary" size="md" className="palette-item" disabled aria-label={`Write blocks: not used for ${scope.kind.title}`}>
                        <span className="palette-item__who">
                          <span className="muted">{`Not used for ${scope.kind.title}`}</span>
                        </span>
                      </Button>
                    </div>
                  </section>
                )}
              </div>
            )}
            {tab === "data" &&
              (picking ? (
                <div className="panel__pad">
                  <EmptyState
                    title="Pick a subject area first"
                    text="Its gold tables show here, ready to drag onto the canvas as sources."
                    action={
                      <Button variant="secondary" size="sm" onClick={() => onSection("blocks")}>
                        Pick a subject area
                      </Button>
                    }
                  />
                </div>
              ) : (
                <>
                  {scope.subjects.map((s) => (
                    <PanelSection key={s.id} title={s.name} aside={<span className="small muted">{plural(s.goldTables.length, "gold table")}</span>}>
                      <div className="palette-group__list">
                        {s.goldTables.map((t) => (
                          <TableItem key={t} table={t} />
                        ))}
                      </div>
                      <p className="muted small">{`KPIs: ${s.kpis.join(" · ")}`}</p>
                    </PanelSection>
                  ))}
                  <PanelSection title="KPIs in this use case" aside={<Badge tone="warning" dot>{`${flowKpis.length} in gold`}</Badge>}>
                    {flowKpis.map((k) => (
                      <KpiCard key={k.id} id={k.id} name={k.name} title={k.from ? `${k.name} · ${k.from}` : `${k.name} · not in the subject area`} />
                    ))}
                    {!flowKpis.length && <p className="muted small">Pick a subject area or add KPIs to the spec.</p>}
                  </PanelSection>
                </>
              ))}
            {tab === "outline" && (
              <PanelSection title="Run order" aside={<span className="small muted">{`${steps.filter((n) => !needsOf(n, flow.graph).length).length} of ${steps.length} ready`}</span>}>
                <ol className="flow-list">
                  {steps.map((n, i) => (
                    <FlowRow key={n.id} index={i + 1} label={n.title} ready={needsOf(n, flow.graph).length === 0} current={flow.selected === n.id} onSelect={() => flow.select(n.id)} />
                  ))}
                </ol>
              </PanelSection>
            )}
            {tab === "outline" && (
              <SpecDisclosure spec={spec} onSpec={onSpec} owner={useCase.owner}>
              <PanelSection title="Use case">
                <div className="onb-field">
                  <FieldHead label="Title" status="empty" />
                  <TextField size="sm" aria-label="Title" value={useCase.title} onChange={(e) => onUseCase({ ...useCase, title: e.target.value })} />
                </div>
                <div className="onb-field">
                  <FieldHead label="Goal" status={useCase.goal.trim() ? "set" : "needed"} />
                  <TextArea aria-label="Goal" data-field="goal" placeholder="What it does, for whom, and how often" value={useCase.goal} onChange={(e) => onUseCase({ ...useCase, goal: e.target.value })} minRows={2} maxRows={5} />
                </div>
                <div className="onb-field">
                  <FieldHead label="Owner" status={useCase.owner.trim() ? "set" : "needed"} />
                  <TextField
                    size="sm"
                    aria-label="Owner"
                    data-field="owner"
                    placeholder="Name or team"
                    error={validated && !useCase.owner.trim() ? "Add an owner before this goes live." : undefined}
                    value={useCase.owner}
                    onChange={(e) => onUseCase({ ...useCase, owner: e.target.value })}
                  />
                  <span className="onb-field__hint">Who answers for it once it's live.</span>
                </div>
              </PanelSection>
              <SpecSection spec={spec} onSpec={onSpec} />
              </SpecDisclosure>
            )}
          </ScrollArea>
        </ResizablePanel>
        {details && <ResizableHandle aria-label="Resize the details" />}
        {details && (
          // While picking, the list is a few rows, so the subject's details open taller than a block's
          <ResizablePanel key={picking ? "subject" : "block"} id={picking ? "details-subject" : "details"} defaultSize={picking ? 46 : 42} minSize={20} maxSize={75}>
            {details}
          </ResizablePanel>
        )}
      </ResizablePanelGroup>
    </div>
  );
}


/** The proposed values of the spec's fields, keyed by field: what Accept would keep */
function proposals(spec: Spec, scope: ReturnType<typeof useScope>) {
  const { kind, area } = scope;
  return kind.fields.filter((f) => statusOf(f, spec.values, spec.touched, area) === "proposed").map((f) => [f.key, valueOf(f, spec.values, area)] as const);
}

/** The use case and its spec, under the run order: one fold whose line says what's still needed (the owner
 *  included) and what's proposed. It starts open while anything is needed; a fix from Manage or Go live opens it too
 *  (the Studio's focusWhenReady opens the fold around the field it focuses) */
function SpecDisclosure({ spec, onSpec, owner, children }: { spec: Spec; onSpec: (f: (s: Spec) => Spec) => void; owner: string; children: ReactNode }) {
  const scope = useScope();
  const counts = countStates(scope.kind, spec.values, spec.touched, scope.area);
  const needed = counts.needed + (owner.trim() ? 0 : 1);
  const proposed = proposals(spec, scope);
  // Read once: closing the fold as the last needed field is filled would pull it away mid-edit
  const [startOpen] = useState(() => needed > 0);
  const acceptAll = () =>
    onSpec((s) => ({ ...s, values: { ...s.values, ...Object.fromEntries(proposed) }, touched: [...new Set([...s.touched, ...proposed.map(([k]) => k)])] }));
  return (
    <details className="outline-spec" open={startOpen}>
      <summary className="outline-spec__summary">
        <Icon icon={ChevronRightIcon} size={14} className="outline-spec__chev" />
        <span className="eyebrow outline-spec__title">Spec</span>
        <span className="outline-spec__counts">
          {needed ? <Badge tone="warning" dot>{`${needed} needed`}</Badge> : <Badge tone="success" dot>Complete</Badge>}
          {proposed.length > 0 && <Badge tone="purple">{`${proposed.length} proposed`}</Badge>}
        </span>
      </summary>
      {proposed.length > 0 && (
        <div className="outline-spec__accept">
          <span className="small muted">{proposed.length === 1 ? "One proposed value to check." : `${proposed.length} proposed values to check.`}</span>
          <Button variant="secondary" size="sm" onClick={acceptAll}>
            Accept all
          </Button>
        </div>
      )}
      {children}
    </details>
  );
}

/** The use case's spec in the Outline: its scope (kind, business area, approver, subject areas), then the intake
 *  fields with their states in three groups – the same fields as the start screen, so whatever was left as needed can
 *  be filled here */
function SpecSection({ spec, onSpec }: { spec: Spec; onSpec: (f: (s: Spec) => Spec) => void }) {
  const { kind, area, subjects } = useScope();
  const touch = (key: string, value: Spec["values"][string]) =>
    onSpec((s) => ({ ...s, values: { ...s.values, [key]: value }, touched: [...new Set([...s.touched, key])] }));
  const fields = kind.fields.filter((f) => f.key !== "goal");
  const groups = groupFields(fields);
  return (
    <>
      <PanelSection title="Scope">
        <dl className="spec-facts small">
          <dt>Kind</dt>
          <dd>{kind.title}</dd>
          <dt>Business area</dt>
          <dd>{area?.name ?? "–"}</dd>
          {area && (
            <>
              <dt>Approved by</dt>
              <dd>{`The ${area.approverRole}`}</dd>
            </>
          )}
          <dt>{subjects.length > 1 ? "Subject areas" : "Subject area"}</dt>
          <dd>{subjects.length ? subjects.map((s) => s.name).join(", ") : <span className="muted">None yet – pick one in Blocks</span>}</dd>
        </dl>
      </PanelSection>
      {groups.map(({ group, title, fields }) => (
        <PanelSection key={group} title={title}>
          {fields.map((f) => (
            <SpecField
              key={f.key}
              field={f}
              area={area}
              subjects={subjects}
              compact
              status={statusOf(f, spec.values, spec.touched, area)}
              value={valueOf(f, spec.values, area)}
              onChange={(v) => touch(f.key, v)}
              onAccept={() => touch(f.key, valueOf(f, spec.values, area))}
            />
          ))}
        </PanelSection>
      ))}
    </>
  );
}
