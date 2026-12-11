/*
 * The toolbar floating at the bottom of the canvas: add a block, select or pan, undo and redo, fit and zoom,
 * the minimap, then Validate and Test run (which opens the run panel under the canvas). The keyboard shortcuts have
 * their own button in the canvas's bottom-left corner (ShortcutsButton).
 */
import {
  PointerIcon,
  FitIcon,
  HandIcon,
  KeyboardIcon,
  MapIcon,
  MinusIcon,
  PlayIcon,
  PlusIcon,
  RedoIcon,
  ClipboardCheckIcon,
  UndoIcon,
} from "@/lib/icons";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Popover } from "@/components/ui/popover";
import { Separator } from "@/components/ui/separator";
import { ToggleGroup } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { Icon } from "./Icon";
import { BlockPicker } from "./LibraryPanel";

export type Tool = "select" | "pan";

/** The + that opens the block picker in a Popover. Used on the toolbar and under a step that leads nowhere yet */
export function AddButton({ label, open, onOpen, onClose, onPick, variant = "primary" }: {
  label: string;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  onPick: (type: string) => void;
  variant?: "primary" | "ghost";
}) {
  return (
    // Clicks and keys inside the picker must not reach the canvas (pan, deselect, Delete)
    <span className="anchor" data-no-drag onPointerDown={(e) => e.stopPropagation()}>
      <IconButton variant={variant} size="sm" icon={PlusIcon} label={label} aria-haspopup="dialog" aria-expanded={open} onClick={() => (open ? onClose() : onOpen())} />
      <Popover open={open} onClose={onClose} side={variant === "primary" ? "bottom" : "top"} align="center" width={272} aria-label="Add a block">
        <BlockPicker onPick={onPick} />
      </Popover>
    </span>
  );
}

export type CanvasToolbarProps = {
  zoom: number;
  minZoom: number;
  maxZoom: number;
  tool: Tool;
  onTool: (t: Tool) => void;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
  onFit: () => void;
  onZoom: (z: number) => void;
  minimap: boolean;
  onMinimap: (on: boolean) => void;
  /** The add button's picker */
  adding: boolean;
  onAdding: (open: boolean) => void;
  onAdd: (type: string) => void;
  addLabel: string;
  /** Check every step; the first one that needs input is selected */
  onValidate?: () => void;
  /** Walk the steps in run order */
  onRun?: () => void;
  running?: boolean;
};

export function CanvasToolbar(p: CanvasToolbarProps) {
  return (
    <div className="flow-toolbar" role="toolbar" aria-label="Canvas">
      <AddButton variant="ghost" label={p.addLabel} open={p.adding} onOpen={() => p.onAdding(true)} onClose={() => p.onAdding(false)} onPick={p.onAdd} />
      <Separator orientation="vertical" />
      <ToggleGroup<Tool>
        type="single"
        aria-label="Tool"
        size="sm"
        value={p.tool}
        onChange={(t) => t && p.onTool(t)}
        items={[
          { value: "select", icon: <Icon icon={PointerIcon} />, ariaLabel: "Select and move (V)" },
          { value: "pan", icon: <Icon icon={HandIcon} />, ariaLabel: "Pan (H, or hold Space)" },
        ]}
      />
      <Separator orientation="vertical" />
      <IconButton variant="ghost" size="sm" icon={UndoIcon} label="Undo (⌘Z)" disabled={!p.canUndo} onClick={p.onUndo} />
      <IconButton variant="ghost" size="sm" icon={RedoIcon} label="Redo (⇧⌘Z)" disabled={!p.canRedo} onClick={p.onRedo} />
      <Separator orientation="vertical" />
      <IconButton variant="ghost" size="sm" icon={FitIcon} label="Fit to view (⇧1)" onClick={p.onFit} />
      <IconButton variant="ghost" size="sm" icon={MinusIcon} className="flow-toolbar__extra" label="Zoom out (−)" disabled={p.zoom <= p.minZoom} onClick={() => p.onZoom(p.zoom / 1.2)} />
      <Button variant="ghost" size="sm" className="zoom" aria-label={`Zoom ${Math.round(p.zoom * 100)}%. Click for 100%`} onClick={() => p.onZoom(1)}>
        {`${Math.round(p.zoom * 100)}%`}
      </Button>
      <IconButton variant="ghost" size="sm" icon={PlusIcon} className="flow-toolbar__extra" label="Zoom in (+)" disabled={p.zoom >= p.maxZoom} onClick={() => p.onZoom(p.zoom * 1.2)} />
      <IconButton variant="ghost" size="sm" icon={MapIcon} label={p.minimap ? "Hide the minimap" : "Show the minimap"} pressed={p.minimap} onClick={() => p.onMinimap(!p.minimap)} />
      {(p.onValidate || p.onRun) && <Separator orientation="vertical" />}
      <span className="flow-toolbar__actions">
      {p.onValidate && (
        <Tooltip content="Validate: check every step" side="top" delay={300}>
          <Button variant="secondary" size="sm" className="flow-toolbar__labelled" icon={<Icon icon={ClipboardCheckIcon} />} onClick={p.onValidate} disabled={p.running}>
            Validate
          </Button>
        </Tooltip>
      )}
      {p.onRun && (
        <Tooltip content="Test run: run the steps with sample data" side="top" delay={300}>
          <Button variant="primary" size="sm" className="flow-toolbar__labelled" icon={<Icon icon={PlayIcon} />} loading={p.running} onClick={p.onRun}>
            {p.running ? "Running" : "Test run"}
          </Button>
        </Tooltip>
      )}
      </span>
    </div>
  );
}

/** Every canvas shortcut, in the order people reach for them */
const SHORTCUTS: { keys: string[][]; what: string }[] = [
  { keys: [["V"]], what: "Select and move" },
  { keys: [["H"], ["Space"]], what: "Pan (H, or hold Space and drag)" },
  { keys: [["⌘", "scroll"]], what: "Zoom in or out (Ctrl on Windows)" },
  { keys: [["+"], ["−"]], what: "Zoom in, zoom out" },
  { keys: [["⇧", "1"]], what: "Fit the whole flow in view" },
  { keys: [["⌘", "Z"]], what: "Undo" },
  { keys: [["⇧", "⌘", "Z"]], what: "Redo" },
  { keys: [["Delete"]], what: "Remove the selected step or connection" },
  { keys: [["Alt", "←↑→↓"]], what: "Nudge the selected step (with ⇧: 50px)" },
  { keys: [["Esc"]], what: "Close the properties" },
];

/** A button in the canvas's bottom-left corner that opens the list of keyboard shortcuts */
export function ShortcutsButton() {
  const [open, setOpen] = useState(false);
  return (
    <div className="flow-shortcuts anchor" data-no-drag onPointerDown={(e) => e.stopPropagation()}>
      <IconButton variant="ghost" size="sm" icon={KeyboardIcon} label="Keyboard shortcuts" pressed={open} aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)} />
      <Popover open={open} onClose={() => setOpen(false)} side="top" align="start" width={400} title="Keyboard shortcuts" description="On the canvas. Drag the background to pan, too.">
        <dl className="shortcuts">
          {SHORTCUTS.map((s) => (
            <div key={s.what} className="shortcuts__row">
              <dt className="shortcuts__keys">
                {s.keys.map((combo, i) => (
                  <span key={i} className="shortcuts__combo">
                    {i > 0 && <span className="muted small">or</span>}
                    {combo.map((k) => (
                      <kbd key={k} className="kbd">{k}</kbd>
                    ))}
                  </span>
                ))}
              </dt>
              <dd className="small">{s.what}</dd>
            </div>
          ))}
        </dl>
      </Popover>
    </div>
  );
}
