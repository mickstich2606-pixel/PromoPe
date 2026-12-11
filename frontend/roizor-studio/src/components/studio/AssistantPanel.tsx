/*
 * The Assistant, docked on the right: beside the canvas, the Report, Runs and Manage pages, and the new use case
 * setup. What it knows comes from an engine: flowEngine for a use case's flow, setupEngine (src/lib/setupAssistant.ts)
 * while one is being set up.
 *
 * Ask in plain words. It works out what you mean (src/lib/assistant.ts), shows that it's thinking and which parts
 * of the flow it checked (affectUI's ThinkingLoader and ToolCallCard), then answers. Steps it names are "Go to"
 * buttons; changes it suggests are buttons you apply – it never changes the flow by itself, and ⌘Z undoes any
 * change you applied. Copy and feedback sit under each answer (MessageActions).
 */
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { MessageActions } from "@/components/ui/message-actions";
import { ScrollArea } from "@/components/ui/scroll-area";
import { TextArea } from "@/components/ui/text-area";
import { ThinkingLoader } from "@/components/ui/thinking-loader";
import { ToolCallCard, ToolCallGroup } from "@/components/ui/tool-call-card";
import { answer, capabilities, suggestionsFor, type AssistantAction, type AssistantContext, type Reply } from "@/lib/assistant";
import { CheckIcon, SparklesIcon, XIcon } from "@/lib/icons";
import { Icon } from "./Icon";
import { PanelHead } from "./PropertiesPanel";

/** What the Assistant knows and offers on a page */
export type AssistantEngine<A extends { label: string }> = {
  answer: (question: string) => Reply<A>;
  /** Questions that fit now, best first */
  suggestions: string[];
  /** Before the first question: what it's for, and questions to start with */
  intro: string;
  starters: string[];
  /** What it's reading, as Badges above the conversation */
  badges: ReactNode;
  placeholder: string;
  /** The title of a step an answer names, for its "Go to" button */
  stepTitle?: (id: string) => string | undefined;
  /** Actions that pick one value for the same thing: once one is applied, the others step back */
  sameChoice?: (a: A, b: A) => boolean;
  /** Shown once a change is applied */
  appliedNote: string;
};

/** The engine for a use case's flow: it reads the steps, the selected one and the page it's open on */
export function flowEngine(context: AssistantContext): AssistantEngine<AssistantAction> {
  return {
    answer: (q) => answer(q, context),
    suggestions: suggestionsFor(context),
    intro: `Ask anything about “${context.title}” in your own words: what it does, what's missing, or to change something. I check the flow as it is now and suggest changes you apply with one click.`,
    starters: ["What's on this page?", ...capabilities.slice(0, 5)],
    badges: (
      <>
        <Badge tone="purple">Reads the flow</Badge>
        {context.selected && <Badge dot>{`About: ${context.selected.title}`}</Badge>}
        {context.page && context.page !== "design" && <Badge>{`On: ${context.page[0].toUpperCase()}${context.page.slice(1)}`}</Badge>}
      </>
    ),
    placeholder: "Ask anything, e.g. “send it to finance@acme.com”",
    stepTitle: (id) => context.graph.nodes.find((n) => n.id === id)?.title,
    sameChoice: (a, b) => a.type === "setConfig" && b.type === "setConfig" && a.step === b.step && a.key === b.key,
    appliedNote: "Applied. ⌘Z undoes it.",
  };
}

/** One question and its answer. The page keeps these, so closing the Assistant doesn't lose them */
export type Message<A = AssistantAction> = {
  id: number;
  question: string;
  reply: Reply<A>;
  /** When the "thinking" ends and the answer shows (ms since the epoch) */
  readyAt: number;
  /** How long it "thought", in ms */
  took: number;
  /** Which of its actions were applied, by index */
  applied: number[];
};

const things = (n: number) => (n === 1 ? "1 thing" : `${n} things`);

export function AssistantPanel<A extends { label: string } = AssistantAction>({ engine, messages, onMessages, onAction, onShowStep, onClose }: {
  engine: AssistantEngine<A>;
  messages: Message<A>[];
  onMessages: (m: Message<A>[]) => void;
  /** Applies a change the person picked; returns false if it no longer fits */
  onAction: (a: A) => boolean;
  onShowStep?: (id: string) => void;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const [, tick] = useState(0);
  const end = useRef<HTMLDivElement>(null);
  const latest = useRef(messages);
  latest.current = messages;
  const now = Date.now();
  const thinking = messages.some((m) => m.readyAt > now);

  // Re-render when the next answer is due. The timing lives in the message, so it survives closing the panel
  useEffect(() => {
    const due = messages.filter((m) => m.readyAt > Date.now()).map((m) => m.readyAt);
    if (!due.length) return;
    const t = window.setTimeout(() => tick((n) => n + 1), Math.min(...due) - Date.now() + 20);
    return () => window.clearTimeout(t);
  });

  // The newest message scrolls into view, and again when its answer arrives
  const lastReady = messages.length > 0 && messages[messages.length - 1].readyAt <= now;
  useEffect(() => {
    if (messages.length) end.current?.scrollIntoView({ block: "nearest" });
  }, [messages.length, lastReady]);

  const ask = (q: string) => {
    const question = q.trim();
    if (!question || thinking) return;
    const reply = engine.answer(question);
    // It "thinks" a little longer when it checked more
    const took = Math.min(2400, 700 + reply.checks.length * 320);
    onMessages([...messages, { id: (messages.at(-1)?.id ?? 0) + 1, question, reply, readyAt: Date.now() + took, took, applied: [] }]);
    setText("");
  };

  const apply = (m: Message<A>, i: number) => {
    if (!onAction(m.reply.actions[i])) return;
    onMessages(latest.current.map((x) => (x.id === m.id ? { ...x, applied: [...x.applied, i] } : x)));
  };

  const titleOf = (id: string) => engine.stepTitle?.(id);
  const last = messages.at(-1);
  // What fits now (the selected step first), then what the last answer led to
  const chips = [...new Set([...engine.suggestions.slice(0, 3), ...(last && last.readyAt <= now ? last.reply.followUps : []), ...engine.suggestions])].slice(0, 5);

  return (
    <div className="panel" role="region" aria-label="Assistant">
      <PanelHead
        icon={SparklesIcon}
        title="Assistant"
        subtitle="Suggests changes; you apply them"
        actions={<IconButton variant="ghost" size="sm" icon={XIcon} label="Close the assistant" onClick={onClose} />}
      />
      <ScrollArea className="panel__body" fade>
        <div className="assistant">
          <div className="assistant__context">{engine.badges}</div>
          {messages.length === 0 && (
            <div className="assistant__intro">
              <p className="muted small">{engine.intro}</p>
              <div className="assistant__links">
                {engine.starters.map((c) => (
                  <Button key={c} variant="ghost" size="sm" onClick={() => ask(c)}>
                    {c}
                  </Button>
                ))}
              </div>
            </div>
          )}
          <ol className="assistant__log">
            {messages.map((m) => {
              const ready = m.readyAt <= now;
              const r = m.reply;
              const plain = [r.text, ...(r.points ?? []).map((p) => `• ${p}`)].join("\n");
              const steps = [...new Set(r.steps)].filter(titleOf);
              return (
                <li key={m.id} className="assistant__msg">
                  <p className="assistant__q">{m.question}</p>
                  <div className="assistant__a" aria-live="polite" aria-busy={!ready}>
                    {/* While it thinks; once done, the checks below say what it looked at */}
                    {!ready && (
                      <ThinkingLoader
                        size="sm"
                        variant="plain"
                        phases={["Reading the flow", r.checks.length > 1 ? `Checking ${things(r.checks.length)}` : "Checking the flow", "Writing the answer"]}
                        interval={Math.max(240, Math.round(m.took / 3))}
                      />
                    )}
                    {ready && (
                      <>
                        {r.checks.length > 0 && (
                          <ToolCallGroup label={`Checked ${things(r.checks.length)}`} duration={m.took}>
                            {r.checks.map((c, i) => (
                              <ToolCallCard key={i} name={c.name} summary={c.summary} status="success" args={c.args} result={c.result} duration={Math.round(m.took / r.checks.length)} />
                            ))}
                          </ToolCallGroup>
                        )}
                        <p className="assistant__answer">{r.text}</p>
                        {r.points && r.points.length > 0 && (
                          <ul className="assistant__points">
                            {r.points.map((p, i) => (
                              <li key={i}>{p}</li>
                            ))}
                          </ul>
                        )}
                        {r.actions.length > 0 && (
                          <div className="assistant__apply" role="group" aria-label="Suggested changes">
                            {r.actions.map((a, i) => {
                              const done = m.applied.includes(i);
                              const settled = !done && m.applied.some((j) => engine.sameChoice?.(r.actions[j], a));
                              return (
                                <Button
                                  key={i}
                                  variant={done ? "ghost" : r.actions.length === 1 ? "primary" : "secondary"}
                                  size="sm"
                                  icon={done ? <Icon icon={CheckIcon} /> : undefined}
                                  disabled={done || settled}
                                  onClick={() => apply(m, i)}
                                >
                                  {a.label}
                                </Button>
                              );
                            })}
                          </div>
                        )}
                        {m.applied.length > 0 && <p className="muted small assistant__note">{engine.appliedNote}</p>}
                        {steps.length > 0 && onShowStep && (
                          <div className="assistant__links">
                            {steps.map((id) => (
                              <Button key={id} variant="ghost" size="sm" onClick={() => onShowStep(id)}>
                                {`Go to ${titleOf(id)}`}
                              </Button>
                            ))}
                          </div>
                        )}
                        <MessageActions text={plain} actions={["copy", "feedback"]} label="Answer actions" />
                      </>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
          <div ref={end} />
        </div>
      </ScrollArea>
      <footer className="assistant__composer">
        <div className="assistant__chips">
          {chips.map((s) => (
            <Button key={s} variant="secondary" size="sm" disabled={thinking} onClick={() => ask(s)}>
              {s}
            </Button>
          ))}
        </div>
        <TextArea
          aria-label="Ask the assistant"
          placeholder={engine.placeholder}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            // Enter asks (⌘/Ctrl + Enter too); Shift + Enter is a new line; Enter that confirms an IME composition is left alone
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              ask(text);
            }
          }}
          minRows={2}
          maxRows={5}
        />
        <div className="assistant__foot">
          <span className="muted small assistant__keys" aria-live="polite">
            {thinking ? (
              "Answering… you can ask again in a moment"
            ) : (
              <>
                <kbd>Enter</kbd> to ask · <kbd>Shift</kbd> + <kbd>Enter</kbd> for a new line
              </>
            )}
          </span>
          <Button variant="primary" size="sm" disabled={!text.trim() || thinking} onClick={() => ask(text)}>
            Ask
          </Button>
        </div>
      </footer>
    </div>
  );
}
