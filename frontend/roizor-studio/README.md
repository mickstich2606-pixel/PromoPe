# ROIzor Studio

> **Gradient 2026 hackathon teams:** start with [HACKATHON.md](HACKATHON.md), a step-by-step guide to using the Studio for your statement. This README is for changing the code.

A front-end prototype where you set up a use case and design it as a flow of steps. It's built from free [affectUI](https://www.affectui.com) components in ROIzor's colours, in light and dark mode.

Everything runs in the browser on mock data. There's no backend, and your draft is kept in this browser's local storage.

## Quick start

You need Node 20.19 or newer (`.nvmrc` pins 22).

```bash
npm install
npm run dev
```

Then open http://localhost:5173.

| Route | What it is |
| --- | --- |
| `/login` | Sign in with any email (no password) |
| `/new` | Start screen: set up a new use case |
| `/` | The Studio |
| `/components` | Reference page: every component the Studio uses, in each state it uses (not linked from the app) |

## Try it in five minutes

1. **Sign in** with any email.
2. **Set up a use case** on `/new`.
   - Pick a kind, or type the use case in a sentence and press **Draft it**.
   - Then fill in the fields and press **Continue**. The canvas starts from what you filled in.
   - Or press **Skip – open the sample use case**.
3. **Design the flow** in the Studio.
   - Drag a block from **Blocks** onto the canvas, or double-click it.
   - To connect two steps, drag from the dot on a step's right edge onto another step.
   - Click a step to edit it in the panel on the right. The panel is one white surface split by dividers: settings first (anything needed is marked in gold), then what the step does, its connections, and its output (folded).
4. **Check the outline.** The **Outline** tab shows the run order as numbered steps; click one to select it. Below it, **Spec** folds out what's still needed (owner, KPIs, recipients), with **Accept all** for the proposed values.
5. **Validate**, then **Test run**. Both are on the canvas toolbar. The run panel opens under the canvas, and each step shows whether it ran or was skipped.
6. **Look at the results:**
   - **Report** shows what the flow produces.
   - **Runs** shows test, sandbox and live runs.
   - **Manage** shows the lifecycle, the readiness checks and the owner.
7. **Go live** lists what's still missing. Every **Fix** takes you to the field or step that needs it.
8. **Ask the Assistant** (the sparkle button). For example, "what's wrong with this flow?" or "add an approval after Explains". It proposes changes as buttons, and you apply them.

Handy keys:
- **⌘Z** / **⇧⌘Z** undo and redo.
- **Delete** removes a step.
- **Space**-drag pans the canvas.
- **⇧1** fits the flow in view.
- **H** / **V** switch between the hand and select tools.
- The keyboard button in the canvas's bottom-left corner lists every shortcut.

**Light and dark:** the Studio follows your system's appearance. The moon/sun button at the bottom of the left menu switches theme, and this browser remembers the choice. Switch back to the theme your system uses, and the Studio follows the system again (`src/lib/theme.ts`).

## What's mock

- **Data** comes from two files:
  - `src/data/taxonomy.ts`: kinds and their fields, business areas, subject areas and templates.
  - `src/data/studio-mock.ts`: blocks, the sample flow and notifications.
- **Validate** and **Test run** run on the flow in the browser. The Report and Runs pages show sample figures.
- **Go live**, sandbox, pause and switch off only change the stage stored in the browser.
- **Share** copies a link that doesn't lead anywhere yet.
- **The Assistant** works by matching keywords in your question, in the browser. There's no AI model and no network call (`src/lib/assistant.ts`, `src/lib/setupAssistant.ts`).
- **The left menu**: only **Optimization studio** opens. The other places belong to the wider ROIzor app.

## Where things are

```
src/
├── components/ui/       affectUI components, pulled in by `npm run ui:add`. Don't edit them
├── components/studio/   The Studio's parts, built from those: TopBar, IconRail, LibraryPanel, Canvas, StepNode,
│                        PropertiesPanel, AssistantPanel, RunPanel, ReportView, RunsView, ManageView, SpecFields …
├── data/                The mock data (taxonomy.ts, studio-mock.ts)
├── lib/                 Logic: flow.ts (canvas and run order), intake.ts (spec fields, starter flow), lifecycle.ts
│                        (readiness, Go live), assistant.ts, useFlow.ts (state with undo), icons.ts, theme.ts …
├── pages/               Login, Onboarding (/new), Studio, Components (/components)
└── styles/
    ├── tokens.css       Every colour, for light and dark
    └── layout.css       Layout only: grids, panes, spacing. No colour values
```

## Rules for changing the UI

- **Don't edit `src/components/ui/`.** `npm run ui:add` overwrites it. To change how a component is used, wrap it in `src/components/studio/`.
- **Colours live only in `src/styles/tokens.css`.**
  - It has a light set (`:root`) and a dark set (`:root.dark`), and maps them onto affectUI's `--aui-*` tokens.
  - The theme toggle swaps the tokens and nothing else.
  - `layout.css` and the components hold no colour values.
- **Brand colours:**
  - Purple #5C0099 (#C9A2F0 in dark mode) is for actions, selection and AI.
  - Gold #FDC500 is for "needed" and the STUDIO badge.
- **Contrast** must hold in both themes: text at least 4.5:1; focus rings, field edges, wires and ports at least 3:1.
- **Free affectUI items only.** Nothing needs a Pro licence. If a token is ever needed, it comes from the `AFFECTUI_TOKEN` environment variable, never from the repo.
- **Icons:** import from [Lucide](https://lucide.dev) in `src/lib/icons.ts`, then export them from there.
- **Type and corners:**
  - Inter is bundled (`@fontsource-variable/inter`).
  - Panels and cards have 12px corners (`--aui-radius-lg`); controls have 10px.

## Common tasks

**Add an affectUI component.** Check it's free at https://www.affectui.com/components, then:

1. Add its slug to `scripts/affectui-components.txt`.
2. Run `npm run ui:add -- <slug>` (this needs network access).
3. Import it with `import { Badge } from "@/components/ui/badge";`.
4. Add it to `src/pages/Components/index.tsx`, in the variants and states you use.
5. Commit the new file.

**Add a block type.** Add it to `blockTypes` in `src/data/studio-mock.ts`, with its kind, title, description, icon and settings fields (`select`, `tags`, `number` or `text`; mark a field `required` if the step can't run without it). Then:
- To show it in the library, add it to a subject area in `taxonomy.ts`, or to `coreGroups`.
- Its details text comes from `src/lib/blockInfo.ts`.

**Change a kind's fields.** Edit `kinds` in `src/data/taxonomy.ts`. Each field is `needed`, `proposed` or `default`, and can offer `suggestions`. The start screen and the Outline both build their forms from this list.

## Scripts

| Script | What it does |
| --- | --- |
| `npm run dev` | Dev server with hot reload |
| `npm run build` | Type-checks, then builds to `dist/` |
| `npm run preview` | Serves the production build |
| `npm run typecheck` | Type-checks only |
| `npm run ui:add` | Re-pulls the affectUI components listed in `scripts/affectui-components.txt` |

**Deploying:** `npm run build` makes a static site in `dist/`. The host must serve `index.html` for unknown paths, so that routes like `/components` load.

## Known gaps

| Gap | Where |
| --- | --- |
| The sample flow leaves its Trigger unset, to show a step that needs input, even though the sample spec says "Every Monday, 07:00". (A use case made with **Continue** does take its schedule from Frequency.) | `steps` in `src/data/studio-mock.ts` |
| No backend: clearing site data loses the draft and the sign-in | `src/lib/spec.ts`, `src/lib/session.ts` |
| **Share** and **Go live** aren't connected to anything | `TopBar`, `src/lib/lifecycle.ts` |
| The build warns that one bundle is over 500 kB (there's no code splitting yet) | `vite.config.ts` |
