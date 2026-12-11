/*
 * Manage: where the use case is in its life and what it needs next. The rules live in src/lib/lifecycle.ts.
 *
 * Laid out like Report and Runs (affectUI's Metrics Dashboard block, from free components): the stat cards are tabs –
 * Lifecycle, Readiness, Owner, History – and pick what the panel shows. The Readiness checklist is the one full list
 * of checks; under the panel, What to do next picks the top three open ones (the blockers first), each title a link to
 * its fix, and steps aside while the checklist itself is open.
 */
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Switch } from "@/components/ui/switch";
import { TextField } from "@/components/ui/text-field";
import { areaOf, kindOf } from "@/data/taxonomy";
import type { Graph } from "@/lib/flow";
import { ArrowRightIcon, CircleCheckIcon, ClipboardCheckIcon, ClipboardListIcon, FlaskIcon, HistoryIcon, PlayIcon, RocketIcon, UserCheckIcon, WorkflowIcon } from "@/lib/icons";
import { blockersOf, readinessOf, scheduleOf, stageOf } from "@/lib/lifecycle";
import type { Spec } from "@/lib/spec";
import { Insight, SectionLabel, StatTabs, TileIcon, tabIdOf } from "./Dashboard";
import { Icon } from "./Icon";

const when = (t: number) => new Date(t).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

type Tab = "lifecycle" | "readiness" | "settings" | "history";

export function ManageView({ spec, graph, owner, onOwner, tested, running, onTest, onSandbox, onGoLive, onPause, onSwitchOff, onFix }: {
  spec: Spec;
  graph: Graph;
  owner: string;
  onOwner: (v: string) => void;
  /** The latest test run finished on the flow as it is now */
  tested: boolean;
  running: boolean;
  onTest: () => void;
  onSandbox: () => void;
  onGoLive: () => void;
  onPause: (paused: boolean) => void;
  onSwitchOff: () => void;
  /** Go to what fixes a check: a step id, "spec:<field>", "blocks", "subjects" or "test" */
  onFix: (fix: string) => void;
}) {
  const [tab, setTab] = useState<Tab>("lifecycle");
  const panelId = "manage-panel";
  const kind = kindOf(spec.kind);
  const stage = stageOf(spec);
  const area = areaOf(spec.area);
  const subject = area?.subjectAreas.find((x) => x.id === spec.subjects[0])?.name;
  const checks = readinessOf(spec, graph, owner, tested);
  const blockers = blockersOf(graph, owner, spec);
  const schedule = scheduleOf(graph);
  const approver = typeof spec.values.approver === "string" ? spec.values.approver : area?.approverRole;
  const recipients = Array.isArray(spec.values.recipients) ? (spec.values.recipients as string[]).join(", ") : "";

  /** The four stages: the one it's at is current (purple), the ones before it done (a green tick), the rest to come
   *  (a neutral outline). Purple never marks a stage it hasn't reached */
  const reached = stage === "live" ? 3 : stage === "sandbox" ? 2 : tested ? 1 : 0;
  const stages = [
    { label: "Draft", text: "Designed on the canvas" },
    { label: "Tested", text: "Ran on sample data" },
    { label: "Sandbox", text: `Replayed on real data; nothing sent${kind.changesSystem ? " or written" : ""}` },
    { label: "Live", text: spec.paused ? "Paused" : "Runs on its schedule" },
  ];

  const passed = checks.filter((c) => c.ok).length;
  const open = checks.filter((c) => !c.ok).sort((a, b) => Number(b.required) - Number(a.required));
  /** Required checks still open: the count every badge and line uses */
  const toFix = open.filter((c) => c.required).length;
  /** What to do next: the top three open checks, blockers first; the checklist has the rest */
  const top = open.slice(0, 3);
  const more = open.length - top.length;

  const next =
    stage === "live" ? null : stage === "sandbox" ? (
      <Button variant="primary" size="sm" icon={<Icon icon={RocketIcon} />} onClick={onGoLive} disabled={blockers.length > 0}>
        Go live
      </Button>
    ) : tested ? (
      <Button variant="primary" size="sm" icon={<Icon icon={FlaskIcon} />} onClick={onSandbox} disabled={blockers.length > 0}>
        Promote to sandbox
      </Button>
    ) : (
      <Button variant="primary" size="sm" icon={<Icon icon={PlayIcon} />} loading={running} onClick={onTest}>
        Start a test run
      </Button>
    );
  const nextText =
    stage === "live"
      ? spec.paused
        ? "Paused: no runs until you resume it."
        : `Live since ${when(spec.liveAt ?? Date.now())}.`
      : blockers.length && (stage === "sandbox" || tested)
        ? `Fix the ${toFix === 1 ? "required check" : `${toFix} required checks`} in Readiness first.`
        : stage === "sandbox"
          ? "The sandbox runs look right? Go live to run it on its schedule."
          : tested
            ? "The test run finished. The sandbox replays it on the last six scheduled slots' real data."
            : "Run it once on sample data to see every step work.";

  const history = [
    ...(spec.createdAt ? [{ at: spec.createdAt, text: `Set up as ${kind.title.toLowerCase()} in ${area?.name ?? spec.area}` }] : []),
    ...(spec.history ?? []),
  ].reverse();

  const stageName = stage === "live" ? "Live" : stage === "sandbox" ? "Sandbox" : tested ? "Tested" : "Draft";

  return (
    <ScrollArea className="view" fade>
      <div className="view__inner">
        <header className="view__head">
          <div className="view__title">
            <h1>
              <TileIcon icon={ClipboardListIcon} />
              Manage
            </h1>
            <p className="muted small">{[area?.name, subject].filter(Boolean).join(" · ") || "Where this use case is in its life"}</p>
          </div>
        </header>

        <StatTabs
          label="Manage"
          panelId={panelId}
          value={tab}
          onChange={(id) => setTab(id as Tab)}
          items={[
            {
              id: "lifecycle",
              label: "Lifecycle",
              icon: WorkflowIcon,
              value: `${stageName}${spec.paused ? " · paused" : ""}`,
              note: (
                <>
                  <Badge tone={stage === "live" ? "success" : stage === "sandbox" ? "info" : "neutral"} dot>
                    v1
                  </Badge>
                  <span className="muted small">{stage === "live" ? "On its schedule" : `Next: ${stages[Math.min(3, reached + 1)].label.toLowerCase()}`}</span>
                </>
              ),
            },
            {
              id: "readiness",
              label: "Readiness",
              icon: ClipboardCheckIcon,
              value: `${passed} of ${checks.length}`,
              note: toFix ? (
                <Badge tone="warning">{`${toFix} to fix`}</Badge>
              ) : (
                <Badge tone="success" icon={CircleCheckIcon}>
                  Ready
                </Badge>
              ),
            },
            {
              id: "settings",
              label: "Owner",
              icon: UserCheckIcon,
              value: owner.trim() || "No owner",
              note: <span className="muted small">{schedule ?? "No schedule yet"}</span>,
            },
            {
              id: "history",
              label: "History",
              icon: HistoryIcon,
              value: String(history.length),
              note: <span className="muted small">{history[0] ? `Last: ${when(history[0].at)}` : "Nothing yet"}</span>,
            },
          ]}
        />

        <Card className="report__trend" id={panelId} role="tabpanel" aria-labelledby={tabIdOf(panelId, tab)}>
          {tab === "lifecycle" && (
            <>
              <CardHeader icon={<TileIcon icon={WorkflowIcon} active />} title="Lifecycle" description="A draft, a test run on sample data, the sandbox on real data, then live." titleAs="h2" />
              <CardContent>
                <ol className="lifecycle" aria-label="Stages">
                  {stages.map((s, i) => (
                    <li key={s.label} className="lifecycle__stage" data-state={i < reached ? "done" : i === reached ? "current" : "todo"} aria-current={i === reached ? "step" : undefined}>
                      <span className="lifecycle__mark" aria-hidden>
                        {i < reached ? <Icon icon={CircleCheckIcon} size={18} /> : i + 1}
                      </span>
                      <span className="lifecycle__text">
                        <span className="lifecycle__label">
                          {s.label}
                          <span className="sr-only">{i < reached ? ", done" : i === reached ? ", current stage" : ", to come"}</span>
                        </span>
                        <span className="muted small">{s.text}</span>
                      </span>
                    </li>
                  ))}
                </ol>
                <div className="lifecycle__next">
                  <span className="small">{nextText}</span>
                  <span className="runs__grow" />
                  {stage === "live" ? (
                    <>
                      <Switch size="sm" label="Paused" checked={!!spec.paused} onChange={(e) => onPause(e.target.checked)} />
                      <Button variant="secondary" size="sm" onClick={onSwitchOff}>
                        Switch off
                      </Button>
                    </>
                  ) : (
                    next
                  )}
                </div>
              </CardContent>
            </>
          )}

          {tab === "readiness" && (
            <>
              <CardHeader
                icon={<TileIcon icon={ClipboardCheckIcon} active />}
                title="Ready to go live?"
                description="Required checks block Go live; the others are worth doing."
                titleAs="h2"
                action={
                  toFix ? (
                    <Badge tone="warning">{`${toFix} to fix`}</Badge>
                  ) : (
                    <Badge tone="success" icon={CircleCheckIcon}>
                      Ready
                    </Badge>
                  )
                }
              />
              <CardContent>
                <ul className="checks">
                  {checks.map((c) => (
                    <li key={c.id} className="checks__item" data-ok={c.ok || undefined}>
                      {c.ok ? <Icon icon={CircleCheckIcon} className="runs__ok" /> : <span className="checks__open" data-required={c.required || undefined} aria-hidden />}
                      <span className="checks__text">
                        <span className="checks__label">
                          {c.label}
                          {!c.ok && !c.required && <span className="muted small"> · recommended</span>}
                        </span>
                        <span className="muted small">{c.detail}</span>
                      </span>
                      {!c.ok && c.fix && (
                        <Button variant="secondary" size="sm" iconRight={<Icon icon={ArrowRightIcon} />} onClick={() => onFix(c.fix!)}>
                          Fix
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </CardContent>
            </>
          )}

          {tab === "settings" && (
            <>
              <CardHeader icon={<TileIcon icon={UserCheckIcon} active />} title="Owner and settings" description="Who answers for it, and when and to whom it runs." titleAs="h2" />
              <CardContent className="manage__settings">
                <TextField size="sm" label="Owner" placeholder="Who answers for it" value={owner} onChange={(e) => onOwner(e.target.value)} />
                <dl className="report__facts">
                  <dt className="muted small">Schedule</dt>
                  <dd>{schedule ?? <span className="muted">Not set</span>}</dd>
                  <dt className="muted small">{kind.changesSystem ? "Approver" : "Recipients"}</dt>
                  <dd>{(kind.changesSystem ? approver : recipients) || <span className="muted">Not set</span>}</dd>
                  <dt className="muted small">Kind</dt>
                  <dd>{`${kind.title} · ${kind.changesSystem ? "writes after approval" : "read-only"}`}</dd>
                  <dt className="muted small">Version</dt>
                  <dd>v1</dd>
                </dl>
                <Button variant="secondary" size="sm" onClick={() => onFix("spec:goal")}>
                  Edit the spec
                </Button>
              </CardContent>
            </>
          )}

          {tab === "history" && (
            <>
              <CardHeader icon={<TileIcon icon={HistoryIcon} active />} title="History" description="Everything that changed its stage, newest first." titleAs="h2" />
              <CardContent>
                {history.length ? (
                  <ol className="history">
                    {history.map((h, i) => (
                      <li key={`${h.at}-${i}`} className="history__item">
                        <span className="muted small mono history__at">{when(h.at)}</span>
                        <span className="small">{h.text}</span>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="muted small">Nothing yet.</p>
                )}
              </CardContent>
            </>
          )}
        </Card>

        {tab !== "readiness" && (
          <section aria-labelledby="manage-next">
            <SectionLabel
              id="manage-next"
              aside={open.length ? (more ? `The top ${top.length} of ${open.length} open checks, the ones that block going live first.` : "The open checks, the ones that block going live first.") : "Nothing is open."}
            >
              What to do next
            </SectionLabel>
            {open.length ? (
              <>
                <ul className="actions" data-count={top.length}>
                  {top.map((c) => (
                    <li key={c.id}>
                      <Card className="actions__card">
                        <CardContent className="actions__body">
                          <span className="actions__text">
                            <Badge tone={c.required ? "warning" : "neutral"}>{c.required ? "Blocks going live" : "Recommended"}</Badge>
                            {c.fix ? (
                              <button type="button" className="actions__title actions__link" onClick={() => onFix(c.fix!)} title={c.fix === "test" ? "Run a test" : "Go to the fix"}>
                                {c.label}
                                <Icon icon={ArrowRightIcon} size={14} />
                              </button>
                            ) : (
                              <span className="actions__title">{c.label}</span>
                            )}
                            <span className="muted small">{c.detail}</span>
                          </span>
                        </CardContent>
                      </Card>
                    </li>
                  ))}
                </ul>
                {more > 0 && (
                  <button type="button" className="actions__more small" onClick={() => setTab("readiness")}>
                    {`${more} more in the Readiness checklist`}
                    <Icon icon={ArrowRightIcon} size={14} />
                  </button>
                )}
              </>
            ) : (
              <Insight>
                {stage === "live"
                  ? `Every check passes and it's live${recipients ? `, sending to ${recipients}` : ""}.`
                  : `Every check passes. ${stage === "sandbox" ? "Go live when the sandbox runs look right." : "Promote it to the sandbox to replay it on real data."}`}
              </Insight>
            )}
          </section>
        )}
      </div>
    </ScrollArea>
  );
}
