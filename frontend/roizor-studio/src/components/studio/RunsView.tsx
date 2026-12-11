/*
 * Runs: every time the flow has run. Test runs walk it on sample data from Design; sandbox runs replay it on the
 * last few scheduled slots' real data once it's promoted, without sending or writing anything; live runs follow on
 * its schedule.
 *
 * Laid out like Report (affectUI's Metrics Dashboard block, from free components): the stat cards are tabs – Test,
 * Sandbox, Live – and pick what the panel shows: how long each run took, what that means in plain words, and the
 * runs themselves. Under it, where the time goes in the latest test run, step by step, with the slowest step
 * called out and a way to go to it. With no runs yet there's one empty state – one line, one Start test run.
 */
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { ScrollArea } from "@/components/ui/scroll-area";
import { areaOf, kindOf } from "@/data/taxonomy";
import type { Graph } from "@/lib/flow";
import { ActivityIcon, AlertIcon, ArrowRightIcon, FlaskIcon, PlayIcon, RocketIcon, ShieldCheckIcon } from "@/lib/icons";
import { scheduleOf, stageOf } from "@/lib/lifecycle";
import { sandboxRunsOf } from "@/lib/report";
import type { Spec } from "@/lib/spec";
import { fmtMs, type TestRun } from "@/lib/useTestRuns";
import { Insight, SectionLabel, StatTabs, TileIcon, TrendChart, tabIdOf } from "./Dashboard";
import { Icon } from "./Icon";
import { RunRow } from "./RunPanel";

type Tab = "test" | "sandbox" | "live";

const day = (d: Date) => d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
const pct = (a: number, b: number) => Math.round((Math.abs(a - b) / Math.max(1, b)) * 100);

export function RunsView({ spec, graph, runs, running, onStart, onShowStep, onReport, onManage }: {
  spec: Spec;
  graph: Graph;
  runs: TestRun[];
  running: boolean;
  onStart: () => void;
  onShowStep: (id: string) => void;
  onReport: () => void;
  onManage: () => void;
}) {
  const [tab, setTab] = useState<Tab>("test");
  const [opened, setOpened] = useState<Record<number, boolean>>({});
  const isOpen = (r: TestRun, i: number) => opened[r.n] ?? i === 0;
  const stage = stageOf(spec);
  const kind = kindOf(spec.kind);
  const area = areaOf(spec.area);
  const subject = area?.subjectAreas.find((x) => x.id === spec.subjects[0])?.name;
  const sandbox = sandboxRunsOf(spec, graph, spec.sandboxAt);
  const schedule = scheduleOf(graph);

  // Oldest first, for the chart
  const finished = runs.filter((r) => r.status !== "running" && r.ms != null).slice().reverse();
  const clean = finished.filter((r) => r.status === "passed").length;
  const avg = finished.length ? Math.round(finished.reduce((t, r) => t + (r.ms ?? 0), 0) / finished.length) : null;
  const held = sandbox.filter((r) => r.status === "held").length;
  const waiting = sandbox.filter((r) => r.status === "waiting").length;
  const sbxAvg = sandbox.length ? Math.round(sandbox.reduce((t, r) => t + r.ms, 0) / sandbox.length) : null;
  const panelId = "runs-panel";

  /** The latest finished test run, step by step: where its time went */
  const latest = finished[finished.length - 1];
  const timed = latest?.steps.filter((s) => s.status === "done" && (s.ms ?? 0) > 0) ?? [];
  const total = timed.reduce((t, s) => t + (s.ms ?? 0), 0);
  const slowest = timed.reduce<(typeof timed)[number] | undefined>((m, s) => (!m || (s.ms ?? 0) > (m.ms ?? 0) ? s : m), undefined);
  const skipped = latest?.steps.filter((s) => s.status === "skipped") ?? [];

  const testInsight = () => {
    if (!latest) return null;
    const prev = finished[finished.length - 2];
    const vs = prev?.ms ? ` – ${latest.ms! <= prev.ms ? `${pct(latest.ms!, prev.ms)}% faster` : `${pct(latest.ms!, prev.ms)}% slower`} than the one before` : "";
    const steps = latest.status === "passed" ? "Every step ran." : `${skipped.length} ${skipped.length === 1 ? "step was" : "steps were"} skipped, so set ${skipped.length === 1 ? "it" : "them"} up and run it again.`;
    return `The latest test run took ${fmtMs(latest.ms!)}${vs}. ${steps}`;
  };

  return (
    <ScrollArea className="view" fade>
      <div className="view__inner">
        <header className="view__head">
          <div className="view__title">
            <h1>
              <TileIcon icon={ActivityIcon} />
              Runs
            </h1>
            <p className="muted small">{[area?.name, subject].filter(Boolean).join(" · ") || "Every run of this use case"}</p>
          </div>
          {/* While the empty state is showing, its button is the one Start test run */}
          {!(tab === "test" && !runs.length) && (
            <div className="view__actions">
              <Button variant="primary" size="sm" icon={<Icon icon={PlayIcon} />} loading={running} onClick={onStart}>
                {running ? "Running" : "Start test run"}
              </Button>
            </div>
          )}
        </header>

        <StatTabs
          label="Runs"
          panelId={panelId}
          value={tab}
          onChange={(id) => setTab(id as Tab)}
          items={[
            {
              id: "test",
              label: "Test runs",
              icon: FlaskIcon,
              value: String(runs.length),
              spark: finished.map((r) => r.ms ?? 0),
              note: finished.length ? (
                <>
                  <Badge tone={clean === finished.length ? "success" : "warning"}>{`${clean} of ${finished.length} clean`}</Badge>
                  <span className="muted small">{avg != null ? `${fmtMs(avg)} on average` : ""}</span>
                </>
              ) : (
                <span className="muted small">None yet – sample data</span>
              ),
            },
            {
              id: "sandbox",
              label: "Sandbox runs",
              icon: ShieldCheckIcon,
              value: String(sandbox.length),
              spark: sandbox.map((r) => r.ms),
              note: sandbox.length ? (
                <>
                  <Badge tone={held ? "warning" : "success"}>{held ? `${held} held back` : "None held back"}</Badge>
                  <span className="muted small">Real data, nothing sent</span>
                </>
              ) : (
                <span className="muted small">Not promoted yet</span>
              ),
            },
            {
              id: "live",
              label: "Live runs",
              icon: RocketIcon,
              value: stage === "live" ? (spec.paused ? "Paused" : "On") : "Not live",
              note: <span className="muted small">{stage === "live" ? (schedule ?? "No schedule on the trigger") : "Goes live from Manage"}</span>,
            },
          ]}
        />

        <Card className="report__trend" id={panelId} role="tabpanel" aria-labelledby={tabIdOf(panelId, tab)}>
          {tab === "test" && (
            <>
              <CardHeader icon={<TileIcon icon={FlaskIcon} active />} title="Test runs" description="Started from Design or here. Each walks the flow step by step on the sample payload." titleAs="h2" />
              <CardContent className="report__trend-body">
                {finished.length > 0 && (
                  <>
                    {finished.length > 1 && <TrendChart name="Run time" series={finished.map((r) => r.ms ?? 0)} labels={finished.map((r) => `#${r.n}`)} fmt={fmtMs} type="bars" ariaLabel={`How long each of the ${finished.length} test runs took`} />}
                    <Insight>{testInsight()}</Insight>
                  </>
                )}
                {runs.length ? (
                  <ol className="runs runsview__list">
                    {runs.map((r, i) => (
                      <RunRow key={r.n} run={r} open={isOpen(r, i)} onToggle={() => setOpened((o) => ({ ...o, [r.n]: !isOpen(r, i) }))} onShowStep={onShowStep} />
                    ))}
                  </ol>
                ) : (
                  <EmptyState
                    bare
                    icon={PlayIcon}
                    title="No test runs yet: one walks every step on sample data and times each."
                    action={
                      <Button variant="primary" size="sm" icon={<Icon icon={PlayIcon} />} loading={running} onClick={onStart}>
                        {running ? "Running" : "Start test run"}
                      </Button>
                    }
                  />
                )}
              </CardContent>
            </>
          )}

          {tab === "sandbox" && (
            <>
              <CardHeader
                icon={<TileIcon icon={ShieldCheckIcon} active />}
                title="Sandbox runs"
                description={`The last scheduled slots replayed on real data. Nothing is sent${kind.changesSystem ? " or written" : ""}; each run shows what it would have done.`}
                titleAs="h2"
              />
              <CardContent className="report__trend-body">
                {sandbox.length ? (
                  <>
                    {sandbox.length > 1 && <TrendChart name="Run time" series={sandbox.map((r) => r.ms)} labels={sandbox.map((r) => day(r.slot))} fmt={fmtMs} type="bars" ariaLabel={`How long each of the ${sandbox.length} sandbox runs took`} />}
                    <Insight>
                      {`${sandbox.length} replays, ${sbxAvg != null ? `${fmtMs(sbxAvg)} on average` : ""}: ${sandbox.length - held - waiting} passed${held ? `, ${held} held back by a check` : ""}${waiting ? `, ${waiting} waiting for approval` : ""}. Nothing left the sandbox.`}
                    </Insight>
                    <ul className="runpanel__list runsview__list">
                      {sandbox.map((r) => (
                        <li key={r.id} className="runpanel__item">
                          {r.status === "held" ? <Badge tone="warning" dot>Held back</Badge> : r.status === "waiting" ? <Badge tone="info" dot>For approval</Badge> : <Badge tone="success" dot>Passed</Badge>}
                          <span className="runpanel__name">{`${day(r.slot)} slot`}</span>
                          <span className="muted small">{r.note}</span>
                          <span className="runs__grow" />
                          <span className="muted small mono runs__ms">{fmtMs(r.ms)}</span>
                          <Button variant="secondary" size="sm" onClick={onReport}>
                            Report
                          </Button>
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <EmptyState
                    bare
                    icon={FlaskIcon}
                    title="No sandbox runs yet"
                    text="Promote it to the sandbox in Manage: it replays the last six scheduled runs on real data, safely."
                    action={
                      <Button variant="secondary" size="sm" onClick={onManage}>
                        Go to Manage
                      </Button>
                    }
                  />
                )}
              </CardContent>
            </>
          )}

          {tab === "live" && (
            <>
              <CardHeader icon={<TileIcon icon={RocketIcon} active />} title="Live runs" description="Real data on the trigger's schedule; each run sends its report." titleAs="h2" />
              <CardContent className="report__trend-body">
                {stage === "live" ? (
                  <Insight>
                    {spec.paused
                      ? "It's live but paused: no runs until you resume it in Manage."
                      : `It runs ${schedule ? schedule.toLowerCase() : "on its trigger's schedule"}. The first live run will show here, with its report.`}
                  </Insight>
                ) : (
                  <EmptyState
                    bare
                    icon={RocketIcon}
                    title="Not live yet"
                    text="Once it's live, each scheduled run shows here with its report."
                    action={
                      <Button variant="secondary" size="sm" onClick={onManage}>
                        Go to Manage
                      </Button>
                    }
                  />
                )}
              </CardContent>
            </>
          )}
        </Card>

        {latest && (
          <section aria-labelledby="runs-time">
            <SectionLabel id="runs-time" aside={`The latest test run (#${latest.n}), step by step.`}>
              Where the time goes
            </SectionLabel>
            {timed.length > 0 ? (
              <Card>
                <CardContent className="flowtime">
                  <ol className="flowtime__steps">
                    {latest.steps.map((s, i) => (
                      <li key={s.id} className="flowtime__step" data-slowest={s.id === slowest?.id || undefined} data-skipped={s.status === "skipped" || undefined}>
                        <span className="flowtime__n" aria-hidden>{i + 1}</span>
                        <span className="flowtime__ms">{s.status === "skipped" ? "Skipped" : fmtMs(s.ms ?? 0)}</span>
                        <span className="flowtime__title small">{s.title}</span>
                      </li>
                    ))}
                  </ol>
                  <p className="flowtime__total small">
                    <span className="muted">Total</span> <strong>{fmtMs(latest.ms ?? total)}</strong>
                    {skipped.length > 0 && <span className="muted">{` · ${skipped.length} skipped`}</span>}
                  </p>
                  {slowest && (
                    <div className="flowtime__callout">
                      <Icon icon={AlertIcon} size={16} className="flowtime__callout-icon" />
                      <span className="small">
                        <strong>{`Slowest step: ${slowest.title}`}</strong>
                        {` – ${Math.round(((slowest.ms ?? 0) / Math.max(1, total)) * 100)}% of the run's time. ${slowest.kind === "ai" ? "AI steps take longest; on real data the reads usually catch up." : "Worth a look if live runs need to be faster."}`}
                      </span>
                      <span className="runs__grow" />
                      <Button variant="secondary" size="sm" iconRight={<Icon icon={ArrowRightIcon} />} onClick={() => onShowStep(slowest.id)}>
                        Show this step
                      </Button>
                    </div>
                  )}
                </CardContent>
              </Card>
            ) : (
              <Insight>No step in the latest run took any time: every step was skipped. Set them up and run it again.</Insight>
            )}
          </section>
        )}
      </div>
    </ScrollArea>
  );
}
