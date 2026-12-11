/*
 * The Studio. The top bar switches between four modes:
 * - Design: the icon rail and library, the canvas, and the selected step's properties side by side. Test run opens
 *   the run panel under the canvas. The panels can be resized by dragging the lines between them.
 * - Report: what the flow produces each run (src/components/studio/ReportView.tsx).
 * - Runs: every test, sandbox and live run (RunsView.tsx).
 * - Manage: the lifecycle – draft, tested, sandbox, live – its readiness checks, settings and history (ManageView.tsx).
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useMedia } from "@/lib/useMedia";

import { SegmentedControl } from "@/components/ui/segmented-control";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable";
import { AssistantPanel, flowEngine, type Message } from "@/components/studio/AssistantPanel";
import { Canvas, type Checks } from "@/components/studio/Canvas";
import { IconRail, type RailId } from "@/components/studio/IconRail";
import { useRailOpen } from "@/lib/rail";
import { LibraryPanel, type UseCase } from "@/components/studio/LibraryPanel";
import { RunPanel, type RunTab } from "@/components/studio/RunPanel";
import { PropertiesPanel } from "@/components/studio/PropertiesPanel";
import { TopBar, type Mode } from "@/components/studio/TopBar";
import { ReportView } from "@/components/studio/ReportView";
import { RunsView } from "@/components/studio/RunsView";
import { ManageView } from "@/components/studio/ManageView";
import { blockersOf, stageOf } from "@/lib/lifecycle";
import type { AssistantAction } from "@/lib/assistant";
import type { RunState } from "@/components/studio/StepNode";
import { needInputText, needsOf, runOrder } from "@/lib/flow";
import { useFlow } from "@/lib/useFlow";
import { ScopeContext, kpisOf, scopeOf, templateGraph } from "@/lib/intake";
import { setSpec, useUseCase, type Spec } from "@/lib/spec";
import type { Template } from "@/data/taxonomy";
import { useTestRuns } from "@/lib/useTestRuns";

/** Panel widths in px (library includes its 48px rail), as % of the row the first time the screen opens.
 *  They start slim; drag the line between panes to widen them. */
/** The left panel: the rail (48px closed, 212px open) and the library beside it */
const RAIL_PX = { closed: 48, open: 212 };
const LIBRARY_PX = 272;
const PROPERTIES_PX = 360;
const LIBRARY_MIN_PX = 248;
const PROPERTIES_MIN_PX = 320;
/** A width as a share of the panes' row: the window less its 12px margins */
const pct = (px: number, floor = 960) => Math.round((px / Math.max(floor, window.innerWidth - 24)) * 1000) / 10;
/** Below this width (or at 200% zoom) the step properties and the Assistant open over the canvas instead of beside it */
const NARROW = "(max-width: 1100px)";

/** After a fix switches to Design, put focus on what it opened (the first selector found), so keyboard and screen
 *  reader users land there rather than on the page body. Waits a few frames for the view to render */
function focusWhenReady(selectors: string[]) {
  let tries = 0;
  const tick = () => {
    for (const sel of selectors) {
      const el = document.querySelector<HTMLElement>(sel);
      if (el) {
        // A field inside a closed fold (the Outline's use case and spec) can't take focus until the fold opens
        const fold = el.closest<HTMLDetailsElement>("details:not([open])");
        if (fold) fold.open = true;
        el.focus();
        return;
      }
    }
    if (++tries < 30) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

/** The Studio opens the use case set up on the start screen (App sends you there when there's none) */
export default function StudioPage() {
  const { spec } = useUseCase();
  return spec ? <Studio spec={spec} /> : null;
}

function Studio({ spec }: { spec: Spec }) {
  const [mode, setMode] = useState<Mode>("design");
  const [rail, setRail] = useState("blocks");
  const [validated, setValidated] = useState(false);
  /** The run panel under the canvas, and its tab */
  const [runOpen, setRunOpen] = useState(false);
  const [runTab, setRunTab] = useState<RunTab>("runs");
  /** The right side holds the selected step's properties and the Assistant, one at a time */
  const [assistantOpen, setAssistantOpen] = useState(false);
  const [rightTab, setRightTab] = useState<"step" | "assistant">("step");
  const [chat, setChat] = useState<Message[]>([]);
  const [useCase, setUseCase] = useState<UseCase>(() => ({ title: spec.title, goal: typeof spec.values.goal === "string" ? spec.values.goal : "", owner: spec.owner }));
  const narrow = useMedia(NARROW);
  /** The navigation rail: closed (icons) until you open it, so the canvas keeps its room */
  const [railOpen, toggleRail] = useRailOpen(false);
  const railW = railOpen ? RAIL_PX.open : RAIL_PX.closed;
  // Narrow, the library keeps its real width (up to 45%) rather than a share of a wider screen. The left panel holds
  // the rail too, so it's wider while the rail is open
  const sizes = useMemo(() => ({
    library: Math.min(45, pct(railW + LIBRARY_PX, narrow ? 0 : 960)),
    properties: pct(PROPERTIES_PX),
    libraryMin: Math.min(40, pct(railW + LIBRARY_MIN_PX, narrow ? 0 : 960)),
    propertiesMin: pct(PROPERTIES_MIN_PX),
  }), [narrow, railW]);
  /** The properties panel's last width, so it opens again at the width it was dragged to */
  const propertiesSize = useRef(sizes.properties);
  const flow = useFlow(spec.graph);
  // The spec follows every change: the flow, the name, the goal and the owner, kept as a draft in this browser
  useEffect(() => setSpec((s) => ({ ...s, graph: flow.graph })), [flow.graph]);
  useEffect(() => setSpec((s) => ({ ...s, title: useCase.title, owner: useCase.owner, values: { ...s.values, goal: useCase.goal } })), [useCase]);
  const scope = scopeOf(spec);
  const stage = stageOf(spec);
  const live = stage === "live";
  const logged = (text: string) => [...(spec.history ?? []), { at: Date.now(), text }];
  const goLive = () => setSpec((s) => ({ ...s, stage: "live", liveAt: Date.now(), paused: false, history: logged("Went live") }));
  const toSandbox = () => setSpec((s) => ({ ...s, stage: "sandbox", sandboxAt: Date.now(), history: logged("Promoted to the sandbox: replayed the last six scheduled runs on real data") }));
  const pause = (paused: boolean) => setSpec((s) => ({ ...s, paused, history: logged(paused ? "Paused" : "Resumed") }));
  const switchOff = () => setSpec((s) => ({ ...s, stage: "draft", paused: false, liveAt: undefined, sandboxAt: undefined, history: logged("Switched off: back to a draft") }));
  /** A template fills the canvas; its main subject area becomes the use case's when it's for the same business area */
  const loadTemplate = (t: Template) => {
    flow.replace(templateGraph(t));
    if (t.area === spec.area) setSpec((s) => ({ ...s, subjects: t.subjectAreas.slice(0, 1), subjectsPicked: true }));
  };
  const tests = useTestRuns(flow.graph);
  const runState: Record<string, RunState> = {};
  const runMs: Record<string, number> = {};
  for (const [id, s] of Object.entries(tests.stepState)) {
    if (s.status === "queued") continue;
    runState[id] = s.status;
    if (s.status === "done" && s.ms != null) runMs[id] = s.ms;
  }
  const selectedNode = flow.graph.nodes.find((n) => n.id === flow.selected) ?? null;
  // Picking a step shows its properties – but a step the Assistant just added keeps you in the Assistant
  const keepAssistant = useRef(false);
  const stayInAssistant = () => {
    keepAssistant.current = true;
    // In case the selection doesn't change after all
    window.setTimeout(() => (keepAssistant.current = false), 100);
  };
  useEffect(() => {
    if (keepAssistant.current) keepAssistant.current = false;
    else if (flow.selected) setRightTab("step");
  }, [flow.selected]);
  const right: "step" | "assistant" | null =
    selectedNode && assistantOpen ? rightTab : selectedNode ? "step" : assistantOpen ? "assistant" : null;
  const toggleAssistant = () => {
    if (assistantOpen && right === "assistant") setAssistantOpen(false);
    else {
      setAssistantOpen(true);
      setRightTab("assistant");
    }
  };
  // Everything that's on counts, the trigger too: the same list Go live and the Assistant use
  const waiting = flow.graph.nodes.filter((n) => !n.off && needsOf(n, flow.graph).length > 0);
  const checks: Checks = validated ? { waiting: waiting.length, text: needInputText(waiting) } : null;

  /** Validate: check every step, and go to the first one that needs input */
  const validate = () => {
    setValidated(true);
    const first = runOrder(flow.graph).find((n) => !n.off && needsOf(n, flow.graph).length);
    if (first) flow.select(first.id);
  };

  /** Test run: open the run panel on its Runs tab and walk the steps with sample data (src/lib/useTestRuns.ts) */
  const testRun = () => {
    setValidated(true);
    setRunOpen(true);
    setRunTab("runs");
    tests.start();
  };

  /** Go to whatever fixes something: a step on the canvas, a spec field ("spec:kpis" opens the Outline tab), the
   *  blocks, the subject areas, or a test run */
  const showFix = (fix: string) => {
    setMode("design");
    const field = ":is(input, textarea, [role=combobox]):not([disabled])";
    if (fix.startsWith("spec:")) {
      flow.select(null);
      setRail("flow");
      const key = fix.slice(5);
      focusWhenReady([`${field}[data-field="${key}"]`, `[data-field="${key}"] ${field}`, `[data-field] ${field}`]);
    } else if (fix === "blocks") {
      setRail("blocks");
      focusWhenReady(['input[aria-label="Search blocks"]']);
    } else if (fix === "subjects") {
      setRail("blocks");
      setSpec((s) => ({ ...s, subjectsPicked: false }));
      focusWhenReady([".subject[data-selected] .subject__main", ".subject__main"]);
    } else if (fix === "test") {
      testRun();
      focusWhenReady(['.runpanel [role="tab"][aria-selected="true"]', ".runpanel button"]);
    } else {
      setRail((r) => (r === "flow" || r === "data" || r === "blocks" ? r : "blocks"));
      flow.select(fix);
      focusWhenReady([`[aria-label^="Properties of"] ${field}`, `[data-node-id="${CSS.escape(fix)}"] button[aria-pressed]`]);
    }
  };
  /** The rail is ROIzor's navigation, and this is the Optimization studio: its own item opens Design */
  const onRail = (id: RailId) => id === "optimization" && setMode("design");
  const railActive: RailId = "optimization";

  /** A change the person applied from an Assistant answer. False when it no longer fits (the step is gone) */
  const applyAction = (a: AssistantAction): boolean => {
    const exists = (id: string) => flow.graph.nodes.some((n) => n.id === id);
    switch (a.type) {
      case "setConfig":
        if (!exists(a.step)) return false;
        flow.setConfig(a.step, a.key, a.value);
        return true;
      case "connect":
        if (!exists(a.from) || !exists(a.to)) return false;
        flow.connect(a.from, a.to);
        return true;
      case "addAfter":
        stayInAssistant();
        flow.addAfter(a.block, a.after && exists(a.after) ? a.after : null);
        return true;
      case "remove":
        if (!exists(a.step)) return false;
        flow.remove(a.step);
        return true;
      case "setOff":
        if (!exists(a.step)) return false;
        flow.setOff(a.step, a.off);
        return true;
      case "owner":
        setUseCase((u) => ({ ...u, owner: a.value }));
        return true;
      case "rename":
        setUseCase((u) => ({ ...u, title: a.value }));
        return true;
      case "select":
        if (!exists(a.step)) return false;
        setMode("design");
        flow.select(a.step);
        return true;
      case "validate":
        stayInAssistant();
        validate();
        return true;
      case "simulate":
        testRun();
        return true;
      case "golive":
        if (blockersOf(flow.graph, useCase.owner, spec).length) return false;
        goLive();
        return true;
    }
  };

  const onCanvas = mode === "design";
  /** The Assistant, on every page. One conversation: it keeps its answers as you move between Design, Report, Runs
   *  and Manage. On the canvas it reads the selected step too */
  const assistant = assistantOpen && (
    <AssistantPanel
      engine={flowEngine({
        graph: flow.graph,
        title: useCase.title,
        owner: useCase.owner,
        selected: onCanvas ? selectedNode : null,
        page: mode,
        live,
        blockers: blockersOf(flow.graph, useCase.owner, spec).map((b) => b.text.replace(/^Spec: /, "the spec: ")),
        writes: scope.kind.changesSystem,
        kpis: kpisOf(spec).map((k) => ({ id: k.id, title: k.name })),
      })}
      onAction={applyAction}
      messages={chat}
      onMessages={setChat}
      onShowStep={(id) => (onCanvas ? flow.select(id) : showFix(id))}
      onClose={() => setAssistantOpen(false)}
    />
  );

  /** On the canvas the right side holds the selected step's properties and the Assistant, with tabs when both are
   *  open; beside it when there's room, over it when the window is narrow */
  const rightPane = right && (
    <aside
      className="surface dock--right"
      data-tabs={(selectedNode && assistantOpen) || undefined}
      aria-label={right === "step" && selectedNode ? `Properties of ${selectedNode.title}` : "Assistant"}
    >
      {/* Both open: tabs switch between them, and each keeps its state (the Assistant its answers) */}
      {selectedNode && assistantOpen && (
        <div className="dock__tabs">
          <SegmentedControl
            aria-label="Right panel"
            kind="tabs"
            size="sm"
            fullWidth
            value={right}
            onChange={(t) => setRightTab(t)}
            options={[
              { value: "step", label: "Step" },
              { value: "assistant", label: "Assistant" },
            ]}
          />
        </div>
      )}
      {selectedNode && (
        <div className="dock__pane" hidden={right !== "step"}>
          <PropertiesPanel key={selectedNode.id} flow={flow} node={selectedNode} onClose={() => flow.select(null)} />
        </div>
      )}
      {assistantOpen && (
        <div className="dock__pane" hidden={right !== "assistant"}>
          {assistant}
        </div>
      )}
    </aside>
  );

  /** Report, Runs and Manage have no steps to show, so their right side is the Assistant alone, open until it's closed */
  const pageAssistant = !onCanvas && assistantOpen && (
    <aside className="surface dock--right" aria-label="Assistant">
      <div className="dock__pane">{assistant}</div>
    </aside>
  );
  const page = (view: ReactNode) => (
    <div className="studio__page">
      <ResizablePanelGroup key={narrow ? "narrow" : "wide"} direction="horizontal" className="studio__body">
        <ResizablePanel key="view" id={pageAssistant && !narrow ? "view-narrow" : "view-wide"} minSize={40}>
          <main className="surface dock studio__view">
            <IconRail active={railActive} onChange={onRail} expanded={railOpen} onToggle={toggleRail} />
            {view}
          </main>
        </ResizablePanel>
        {pageAssistant && !narrow && <ResizableHandle aria-label="Resize the assistant" />}
        {pageAssistant && !narrow && (
          <ResizablePanel id="page-assistant" defaultSize={propertiesSize.current} minSize={sizes.propertiesMin} maxSize={50}>
            {pageAssistant}
          </ResizablePanel>
        )}
      </ResizablePanelGroup>
      {narrow && pageAssistant && <div className="studio__overlay">{pageAssistant}</div>}
    </div>
  );

  return (
    <ScopeContext.Provider value={scope}>
    <div className="studio">
      <TopBar
        mode={mode}
        onModeChange={setMode}
        title={useCase.title}
        onRename={(title) => setUseCase((u) => ({ ...u, title }))}
        owner={useCase.owner}
        graph={flow.graph}
        spec={spec}
        stage={stage}
        onGoLive={goLive}
        onShowStep={showFix}
        assistantOpen={onCanvas ? right === "assistant" : assistantOpen}
        onAssistant={() => (onCanvas ? toggleAssistant() : assistantOpen ? setAssistantOpen(false) : (setAssistantOpen(true), setRightTab("assistant")))}
      />
      <div className="studio__frame">
      {mode === "report" ? (
        page(<ReportView spec={spec} graph={flow.graph} live={live} onShowStep={showFix} />)
      ) : mode === "runs" ? (
        page(
          <RunsView
            spec={spec}
            graph={flow.graph}
            runs={tests.runs}
            running={tests.running}
            onStart={tests.start}
            onShowStep={showFix}
            onReport={() => setMode("report")}
            onManage={() => setMode("manage")}
          />,
        )
      ) : mode === "manage" ? (
        page(
          <ManageView
            spec={spec}
            graph={flow.graph}
            owner={useCase.owner}
            onOwner={(owner) => setUseCase((u) => ({ ...u, owner }))}
            tested={tests.tested}
            running={tests.running}
            onTest={testRun}
            onSandbox={toSandbox}
            onGoLive={goLive}
            onPause={pause}
            onSwitchOff={switchOff}
            onFix={showFix}
          />,
        )
      ) : (
      <main className="studio__design" aria-label="Design">
      <h1 className="sr-only">{`${useCase.title} – Design`}</h1>
      <ResizablePanelGroup
        key={narrow ? "narrow" : "wide"}
        direction="horizontal"
        className="studio__body"
        onLayout={(next) => {
          if (right && next.length === 3) propertiesSize.current = next[2];
        }}
      >
        {/* A new id when the rail opens or closes (the canvas too), so the left panel takes its new width from the canvas; the React key stays, so the
            library keeps its state */}
        <ResizablePanel key="library" id={railOpen ? "library-rail-open" : "library"} defaultSize={sizes.library} minSize={sizes.libraryMin} maxSize={45}>
          <aside className="surface dock" aria-label="Library">
            <IconRail active={railActive} onChange={onRail} expanded={railOpen} onToggle={toggleRail} />
            <LibraryPanel
              flow={flow}
              onAdd={(type) => flow.addAfter(type, flow.selected)}
              useCase={useCase}
              onUseCase={setUseCase}
              validated={validated}
              section={rail}
              onSection={setRail}
              spec={spec}
              onSpec={setSpec}
            />
          </aside>
        </ResizablePanel>
        <ResizableHandle aria-label="Resize the library" />
        {/* A new id whenever the properties panel opens or closes: the canvas then takes the space that's left,
            and the library keeps its width. The React key stays, so the canvas keeps its view. */}
        <ResizablePanel key="canvas" id={`${right && !narrow ? "canvas-narrow" : "canvas-wide"}${railOpen ? "-rail" : ""}`} minSize={25}>
          {/* The canvas, and the run panel under it once a test run starts. As on the row, the canvas's pane gets a
              new id when the run panel opens or closes, and keeps its React key, so the canvas keeps its view. */}
          <ResizablePanelGroup direction="vertical" className="studio__stack">
            <ResizablePanel key="canvas" id={runOpen ? "canvas-short" : "canvas-tall"} minSize={30}>
              <section className="canvas" aria-label="Flow">
                <Canvas
                  flow={flow}
                  run={runState}
                  runMs={runMs}
                  checks={checks}
                  simulated={tests.tested}
                  simulating={tests.running}
                  onValidate={validate}
                  onSimulate={testRun}
                  onTemplate={loadTemplate}
                />
              </section>
            </ResizablePanel>
            {runOpen && <ResizableHandle aria-label="Resize the run panel" />}
            {runOpen && (
              <ResizablePanel id="runs" defaultSize={36} minSize={20} maxSize={70}>
                <aside className="surface dock--bottom" aria-label="Test runs">
                  <RunPanel
                    graph={flow.graph}
                    title={useCase.title}
                    spec={spec}
                    runs={tests.runs}
                    running={tests.running}
                    onStart={testRun}
                    onShowStep={(id) => flow.select(id)}
                    onClose={() => setRunOpen(false)}
                    tab={runTab}
                    onTab={setRunTab}
                  />
                </aside>
              </ResizablePanel>
            )}
          </ResizablePanelGroup>
        </ResizablePanel>
        {right && !narrow && <ResizableHandle aria-label={right === "step" ? "Resize the properties" : "Resize the assistant"} />}
        {right && !narrow && (
          <ResizablePanel id="properties" defaultSize={propertiesSize.current} minSize={sizes.propertiesMin} maxSize={50}>
{rightPane}
          </ResizablePanel>
        )}
      </ResizablePanelGroup>
      {narrow && rightPane && <div className="studio__overlay">{rightPane}</div>}
      </main>
      )}
      </div>
    </div>
    </ScopeContext.Provider>
  );
}
