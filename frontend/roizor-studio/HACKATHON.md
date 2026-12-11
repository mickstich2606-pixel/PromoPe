# ROIzor Studio front end: guide for Gradient 2026 teams

This folder is the ROIzor Studio front end. It's where use cases are set up and designed as a flow of blocks. Use it to see how your team's work will look inside ROIzor: the blocks you build for your statement are the kind of blocks that appear on this canvas, and the best ones go into ROIzor's block library.

**What it is, and isn't:** a front-end prototype that runs in your browser. Everything you see is sample data. There's no backend, no AI model and no connection to your team's pipeline. Validate, Test run, the report and Go live all work on sample figures. Your work is saved only in your own browser.

## 1. Run it

You need Node 20.19 or newer.

```bash
cd roizor-studio
npm install
npm run dev
```

Then open http://localhost:5173.

## 2. Sign in

Enter your work email and select **Sign in**. There's no password: the email only names your account in this browser. **Log out** is in the account menu at the bottom of the left rail.

## 3. Set up a use case

You land on the setup screen. It has four steps, listed on the left.

1. **Pick a kind.** The kind decides what the use case is allowed to do:
   - **Analytics Automation** reports and changes nothing.
   - **Decision Intelligence** recommends, and a person approves.
   - **Process Automation** and **Process Optimization** change records within limits.

   Most statements are Decision Intelligence: an agent decides, a person approves, and actions go to an outbox as a dry run.
2. **Define it.** Pick the **business area**, the function that owns the outcome (for example Merchandising). Then fill in the fields the kind needs: goal, the decision, cadence, guardrails, approver and so on. Each field is marked *needed*, *proposed* (select **Accept**), *default* or *set*. You can also type the use case in a sentence under **Describe it in one go**, and the fields it recognises are filled in for you.
3. **Continue to the Studio.** The canvas starts from what you entered.

Want to look around first? **Skip – open the sample use case** opens a finished example.

## 4. Pick a subject area

In the Studio, the left panel lists your business area's **subject areas**. A subject area is a data domain: its tables, its KPIs and the blocks that work on them. Select one to see its tables and KPIs, then use **→** to see its blocks.

**Statement 1 (Retail) example:** business area **Merchandising**. Its subject areas are Sales & stock cover, Transfers & logistics, Pricing & promotions, and Demand context. There's also a ready-made template, **Stuck stock: transfer, discount or wait**, under **Templates** at the top right of the canvas.

## 5. Build the flow on the canvas

- **Add a block:** drag it from the left panel onto the canvas, or double-click it.
- **Connect blocks:** drag from the dot on one block's right edge onto the next block.
- **Set up a block:** select it. The panel on the right shows its settings. Gold means a setting is still needed.
- **Check the flow:** **Validate** finds steps that still need input. **Test run** walks the flow with sample data and times each step.
- **Undo:** ⌘Z (Ctrl+Z on Windows and Linux).

The canvas's columns are the kind's stages. For Decision Intelligence they are **Sense → Decide → Approve → Act**. Any flow that writes to a system needs an approval step before the write.

The keyboard button in the canvas's bottom-left corner lists every shortcut.

## 6. Explore the other pages

The four modes at the top of the Studio:
- **Design:** the canvas.
- **Report:** what the flow produces each run.
- **Runs:** your test runs and where the time goes.
- **Manage:** lifecycle, readiness checks, owner and history.

## 7. Ask the Assistant

Every page has an **Assistant** (the sparkle button at the top right). Ask it in your own words, for example:
- "What's still needed?"
- "Which kind fits my case?"
- "Add an approval after this step"
- "Can we go live?"

It suggests changes as buttons. It never changes your flow on its own, and ⌘Z undoes anything you apply. The Assistant runs in your browser and works from the flow on screen, not from an AI model.

## Adding your own blocks (optional)

To see your team's blocks in the Studio, add them as a subject area's blocks in `src/data/taxonomy.ts`. To add a new block type with its own settings, use `blockTypes` in `src/data/studio-mock.ts`. The **Adding a block type** section of the README explains how.

Please don't edit `src/components/ui`. Those files are pulled in from affectUI and get overwritten.

## Questions

Ask in the hackathon channel.
