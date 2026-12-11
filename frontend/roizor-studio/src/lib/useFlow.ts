import { useCallback, useMemo, useReducer } from "react";
import { initialSelection } from "@/data/studio-mock";
import { COL_W, createNode, initialGraph, newId, snap, type ConfigValue, type FlowEdge, type FlowNode, type Graph } from "./flow";

type State = { graph: Graph; past: Graph[]; future: Graph[]; selected: string | null; /** Typing into one field is one undo step */ lastKey?: string };

type Action =
  | { t: "commit"; graph: Graph; select?: string | null; key?: string }
  /** Live changes while dragging – not an undo step on their own */
  | { t: "move"; id: string; x: number; y: number }
  /** Saves the graph from before a live gesture as one undo step */
  | { t: "checkpoint"; before: Graph }
  | { t: "select"; id: string | null }
  | { t: "undo" }
  | { t: "redo" };

const LIMIT = 100;

function reducer(s: State, a: Action): State {
  switch (a.t) {
    case "commit":
      if (a.key && a.key === s.lastKey) return { ...s, graph: a.graph, future: [] };
      return {
        lastKey: a.key,
        graph: a.graph,
        past: [...s.past, s.graph].slice(-LIMIT),
        future: [],
        selected: a.select === undefined ? s.selected : a.select,
      };
    case "move":
      return { ...s, graph: { ...s.graph, nodes: s.graph.nodes.map((n) => (n.id === a.id ? { ...n, x: a.x, y: a.y } : n)) } };
    case "checkpoint":
      return { ...s, past: [...s.past, a.before].slice(-LIMIT), future: [], lastKey: undefined };
    case "select":
      return { ...s, selected: a.id, lastKey: undefined };
    case "undo": {
      const prev = s.past.at(-1);
      if (!prev) return s;
      const selected = s.selected && prev.nodes.some((n) => n.id === s.selected) ? s.selected : null;
      return { graph: prev, lastKey: undefined, past: s.past.slice(0, -1), future: [s.graph, ...s.future], selected };
    }
    case "redo": {
      const next = s.future[0];
      if (!next) return s;
      const selected = s.selected && next.nodes.some((n) => n.id === s.selected) ? s.selected : null;
      return { graph: next, lastKey: undefined, past: [...s.past, s.graph], future: s.future.slice(1), selected };
    }
  }
}

/** The flow on the canvas. `start` is the graph it opens with (the sample use case's, when there's none) */
export function useFlow(start?: Graph | null) {
  const [state, dispatch] = useReducer(reducer, null, () =>
    // A use case's own flow opens with nothing selected, so the canvas has the room
    start ? { graph: start, past: [], future: [], selected: null } : { graph: initialGraph, past: [], future: [], selected: initialSelection },
  );
  const { graph } = state;

  const select = useCallback((id: string | null) => dispatch({ t: "select", id }), []);

  const actions = useMemo(() => {
    const commit = (g: Graph, sel?: string | null, key?: string) => dispatch({ t: "commit", graph: g, select: sel, key });

    return {
      select,
      undo: () => dispatch({ t: "undo" }),
      redo: () => dispatch({ t: "redo" }),

      /** Drops a palette block at a canvas point (its top-left corner), with any settings it comes with */
      addAt(type: string, x: number, y: number, config: FlowNode["config"] = {}) {
        const node = createNode(type, x, y, config);
        commit({ ...graph, nodes: [...graph.nodes, node] }, node.id);
        return node.id;
      },

      /** Adds a block after the selected step and connects it; with nothing selected, after the last step */
      addAfter(type: string, afterId: string | null) {
        const after = graph.nodes.find((n) => n.id === afterId) ?? [...graph.nodes].sort((a, b) => b.x - a.x || b.y - a.y)[0];
        const x = after ? after.x : COL_W;
        const below = graph.nodes.filter((n) => Math.abs(n.x - x) < COL_W / 2 && after && n.y > after.y);
        const y = after ? Math.max(after.y + 220, ...below.map((n) => n.y + 220)) : 60;
        const node = createNode(type, x, y);
        const edges: FlowEdge[] = after ? [...graph.edges, { id: newId("e"), from: after.id, to: node.id, port: "out" }] : graph.edges;
        commit({ nodes: [...graph.nodes, node], edges }, node.id);
        return node.id;
      },

      /** Puts a whole flow on the canvas (a template), as one step ⌘Z undoes */
      replace(next: Graph) {
        commit(next, null);
      },

      moveLive(id: string, x: number, y: number) {
        dispatch({ t: "move", id, x, y });
      },
      checkpoint(before: Graph) {
        dispatch({ t: "checkpoint", before });
      },
      nudge(id: string, dx: number, dy: number) {
        commit({ ...graph, nodes: graph.nodes.map((n) => (n.id === id ? { ...n, x: snap(n.x + dx), y: snap(n.y + dy) } : n)) });
      },

      update(id: string, patch: Partial<Pick<FlowNode, "title" | "description">>) {
        commit({ ...graph, nodes: graph.nodes.map((n) => (n.id === id ? { ...n, ...patch } : n)) }, undefined, `${id}:${Object.keys(patch).join()}`);
      },
      setOff(id: string, off: boolean) {
        commit({ ...graph, nodes: graph.nodes.map((n) => (n.id === id ? { ...n, off } : n)) });
      },
      setConfig(id: string, key: string, value: ConfigValue) {
        commit({ ...graph, nodes: graph.nodes.map((n) => (n.id === id ? { ...n, config: { ...n.config, [key]: value } } : n)) });
      },

      remove(id: string) {
        commit(
          { nodes: graph.nodes.filter((n) => n.id !== id), edges: graph.edges.filter((e) => e.from !== id && e.to !== id) },
          null,
        );
      },
      duplicate(id: string) {
        const src = graph.nodes.find((n) => n.id === id);
        if (!src) return;
        const copy: FlowNode = { ...src, id: newId(src.type), x: src.x + 40, y: src.y + 40, config: structuredClone(src.config) };
        commit({ ...graph, nodes: [...graph.nodes, copy] }, copy.id);
      },

      connect(from: string, to: string, port: FlowEdge["port"] = "out") {
        if (from === to || graph.edges.some((e) => e.from === from && e.to === to)) return;
        commit({ ...graph, edges: [...graph.edges, { id: newId("e"), from, to, port }] });
      },
      disconnect(edgeId: string) {
        commit({ ...graph, edges: graph.edges.filter((e) => e.id !== edgeId) });
      },
    };
  }, [graph, select]);

  return {
    graph,
    selected: state.selected,
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
    ...actions,
  };
}

export type Flow = ReturnType<typeof useFlow>;
