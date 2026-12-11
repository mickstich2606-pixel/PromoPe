/*
 * What a use case is made of, from the Studio's concept doc: its kind (what it's allowed to do), the business area
 * that owns the outcome, and the subject areas (data domains) it draws on. Each subject area unlocks its own
 * blocks; the core blocks are always there. Templates are sample flows that fill the canvas.
 *
 * Seed data for a retail workspace. Marketing, Merchandising and Finance have their subject areas; the other
 * business areas follow the same shape once their content lands.
 */
import {
  BadgePercentIcon,
  BotIcon,
  ChartColumnIcon,
  CloudSunIcon,
  CreditCardIcon,
  GaugeIcon,
  HeartIcon,
  LandmarkIcon,
  LightbulbIcon,
  MailIcon,
  MegaphoneIcon,
  MousePointerClickIcon,
  PackageIcon,
  Share2Icon,
  ShoppingBagIcon,
  ShoppingCartIcon,
  StoreIcon,
  TagIcon,
  TruckIcon,
  UsersIcon,
  WalletIcon, TargetIcon,
  WarehouseIcon,
  type IconData,
} from "@/lib/icons";

/* ---------- Kinds ---------- */

export type KindId = "analytics" | "decision" | "process-automation" | "process-optimization";

/** needed: must be filled before the use case validates · proposed: the system suggested it, accept or edit ·
 *  default: a sensible preset */
export type FieldState = "needed" | "proposed" | "default";

export type IntakeValue = string | string[];

export type IntakeField = {
  key: string;
  label: string;
  type: "text" | "textarea" | "select" | "tags";
  state: FieldState;
  options?: string[];
  placeholder?: string;
  hint?: string;
  /** Values offered one click away, for a tags field */
  suggestions?: string[];
  /** The line above those suggestions */
  suggestLabel?: string;
  /** The proposed or default value, for a business area */
  value?: (area: BusinessArea | null) => IntakeValue;
};

export type Kind = {
  id: KindId;
  title: string;
  oneLiner: string;
  sideEffect: string;
  switchOn: string;
  icon: IconData;
  /** The canvas's columns, left to right, after the trigger */
  stages: string[];
  /** Its side effect changes a target system: the flow gets an approval step and a write step */
  changesSystem: boolean;
  fields: IntakeField[];
};

const goal = (placeholder: string): IntakeField => ({ key: "goal", label: "Goal", type: "textarea", state: "needed", placeholder });
const guardrails = (value: string[]): IntakeField => ({
  key: "guardrails",
  label: "Guardrails",
  type: "tags",
  state: "proposed",
  hint: "Limits every run stays inside. Press Enter after each one.",
  value: () => value,
});
const changeLimit: IntakeField = { key: "changeLimit", label: "Change limit per run", type: "text", state: "needed", placeholder: "e.g. at most 50 records per run" };
const rollback: IntakeField = { key: "rollback", label: "Rollback plan", type: "textarea", state: "needed", placeholder: "How a run's changes are undone, and who does it" };

export const kinds: Kind[] = [
  {
    id: "analytics",
    title: "Analytics Automation",
    oneLiner: "Analyse, monitor and explain – changes nothing",
    sideEffect: "A report or a notification",
    switchOn: "The author",
    icon: ChartColumnIcon,
    stages: ["Intake", "Understand", "Check", "Report"],
    changesSystem: false,
    fields: [
      goal("e.g. Every Monday, explain gross margin to the Finance team"),
      { key: "kpis", label: "KPIs", type: "tags", state: "needed", placeholder: "Add a KPI" },
      { key: "breakdowns", label: "Analyse by", type: "tags", state: "proposed", suggestions: ["category", "channel", "store", "region", "product", "week"], suggestLabel: "Also split by", value: (a) => a?.breakdowns ?? ["store", "week"] },
      { key: "compare", label: "Compare with", type: "select", state: "default", options: ["No comparison", "Period before", "Same period last year"], value: () => "Period before" },
      { key: "recipients", label: "Recipients", type: "tags", state: "needed", placeholder: "name@company.com or a team" },
      { key: "channel", label: "Channel", type: "select", state: "default", options: ["Email", "Microsoft Teams", "Dashboard only"], value: () => "Email" },
      { key: "frequency", label: "Frequency", type: "select", state: "default", options: ["Every Monday, 07:00", "Every weekday, 07:00", "First of the month, 07:00", "On demand"], value: () => "Every Monday, 07:00" },
      { key: "condition", label: "Alert condition", type: "text", state: "proposed", hint: "Optional: also send an alert as soon as this happens, between the scheduled runs.", value: () => "Change of more than 10% against the comparison" },
    ],
  },
  {
    id: "decision",
    title: "Decision Intelligence",
    oneLiner: "Recommends; your team decides",
    sideEffect: "A change to a target system, after approval",
    switchOn: "Someone other than the author",
    icon: LightbulbIcon,
    stages: ["Sense", "Decide", "Approve", "Act"],
    changesSystem: true,
    fields: [
      goal("e.g. Every week, decide what to do with stuck stock in each store"),
      { key: "decision", label: "The decision", type: "text", state: "needed", placeholder: "per product × store: transfer · discount · wait", hint: "The unit it decides for, and the choices." },
      { key: "cadence", label: "Cadence", type: "select", state: "default", options: ["Every Monday, 07:00", "Every weekday, 07:00", "First of the month, 07:00"], value: () => "Every Monday, 07:00" },
      guardrails(["Margin floor 15%", "Never lose money", "Max 8 agent steps"]),
      { key: "approver", label: "Approver", type: "text", state: "needed", placeholder: "Name or role", hint: "Someone other than the author." },
      { key: "noResponse", label: "If no response", type: "select", state: "default", options: ["Remind after 24 h, then skip this run", "Escalate to the business area lead", "Hold until answered"], value: () => "Remind after 24 h, then skip this run" },
      { key: "target", label: "Target system", type: "select", state: "proposed", options: ["Outbox · dry run first", "ERP · dry run first", "Pricing engine · dry run first"], value: () => "Outbox · dry run first" },
    ],
  },
  {
    id: "process-automation",
    title: "Process Automation",
    oneLiner: "Executes a defined action within limits",
    sideEffect: "A change, unattended",
    switchOn: "Admin",
    icon: BotIcon,
    stages: ["Sense", "Check", "Approve", "Act"],
    changesSystem: true,
    fields: [
      goal("e.g. Re-order fast sellers when weeks of cover drops below 2"),
      { key: "action", label: "The action", type: "text", state: "needed", placeholder: "Which parameter or record it changes" },
      changeLimit,
      guardrails(["Only within business hours", "Stop on stale data"]),
      rollback,
    ],
  },
  {
    id: "process-optimization",
    title: "Process Optimization",
    oneLiner: "Tunes a process towards a KPI target",
    sideEffect: "A change, unattended",
    switchOn: "Admin",
    icon: GaugeIcon,
    stages: ["Sense", "Optimize", "Approve", "Act"],
    changesSystem: true,
    fields: [
      goal("e.g. Tune email send times to lift the open rate"),
      { key: "objective", label: "Objective", type: "text", state: "needed", placeholder: "The KPI target, e.g. open rate to 28%" },
      { key: "scope", label: "Scope of records", type: "text", state: "needed", placeholder: "e.g. all lifecycle emails, UK customers" },
      changeLimit,
      guardrails(["Change at most 10% per run", "Never below the control group"]),
      rollback,
    ],
  },
];

export const kindOf = (id: KindId | null | undefined) => kinds.find((k) => k.id === id) ?? kinds[0];

/* ---------- Business areas and subject areas ---------- */

/** read · aggregate · compare · check · ai · approval · deliver */
export type SubjectBlockType = "read" | "aggregate" | "compare" | "check" | "ai" | "approval" | "deliver";

export type SubjectBlock = { id: string; name: string; type: SubjectBlockType; description: string };

export type SubjectArea = {
  id: string;
  name: string;
  icon: IconData;
  goldTables: string[];
  kpis: string[];
  blocks: SubjectBlock[];
};

export type BusinessArea = {
  id: string;
  name: string;
  icon: IconData;
  approverRole: string;
  /** Breakdowns proposed for the intake */
  breakdowns?: string[];
  subjectAreas: SubjectArea[];
};

const sb = (id: string, name: string, type: SubjectBlockType, description: string): SubjectBlock => ({ id, name, type, description });

export const industry = "Retail";

export const businessAreas: BusinessArea[] = [
  {
    id: "marketing",
    name: "Marketing",
    icon: MegaphoneIcon,
    approverRole: "Marketing manager",
    breakdowns: ["channel", "campaign", "week"],
    subjectAreas: [
      {
        id: "campaign-performance",
        name: "Campaign performance",
        icon: MegaphoneIcon,
        goldTables: ["campaign_daily", "ad_spend_daily"],
        kpis: ["ROAS", "CAC", "Spend vs budget"],
        blocks: [
          sb("attribution-compare", "Attribution compare", "compare", "Credit across touchpoints"),
          sb("spend-threshold", "Spend threshold guard", "check", "Stop when spend runs over budget"),
          sb("budget-approval", "Budget approval", "approval", "A manager signs off on spend"),
        ],
      },
      {
        id: "channel-traffic",
        name: "Channel & traffic",
        icon: MousePointerClickIcon,
        goldTables: ["traffic_daily", "sessions"],
        kpis: ["Bounce rate", "Conversion by channel"],
        blocks: [sb("channel-mix", "Channel mix aggregate", "aggregate", "Traffic and sales by channel"), sb("anomaly-flag", "Anomaly flag", "check", "Flag days outside the usual range")],
      },
      {
        id: "customer-loyalty",
        name: "Customer & loyalty",
        icon: HeartIcon,
        goldTables: ["customers", "orders", "loyalty_members"],
        kpis: ["Repeat rate", "CLV", "Churn risk"],
        blocks: [sb("cohort-aggregate", "Cohort aggregate", "aggregate", "Customers by first-order month"), sb("uplift-control", "Uplift vs control", "compare", "Against a hold-out group")],
      },
      {
        id: "promotions-offers",
        name: "Promotions & offers",
        icon: TagIcon,
        goldTables: ["promos", "redemptions"],
        kpis: ["Redemption rate", "Promo uplift"],
        blocks: [sb("cannibalization", "Cannibalization compare", "compare", "Did the promo steal sales?"), sb("offer-fatigue", "Offer-fatigue guard", "check", "Too many offers to one customer")],
      },
      {
        id: "email-lifecycle",
        name: "Email & lifecycle",
        icon: MailIcon,
        goldTables: ["email_sends", "email_events"],
        kpis: ["Open rate", "CTR", "Unsubscribe rate"],
        blocks: [
          sb("send-time-optimizer", "Send-time optimizer", "ai", "Recommends a send time per customer"),
          sb("lifecycle-aggregate", "Lifecycle aggregate", "aggregate", "Sends and events by lifecycle stage"),
          sb("fatigue-guard", "Fatigue guard", "check", "Caps sends per customer"),
        ],
      },
      {
        id: "content-social",
        name: "Content & social",
        icon: Share2Icon,
        goldTables: ["posts_daily", "engagement_daily"],
        kpis: ["Engagement rate", "Share of voice"],
        blocks: [sb("content-compare", "Content performance compare", "compare", "Post against post"), sb("trend-flag", "Trend flag", "check", "Spots a rising topic")],
      },
    ],
  },
  {
    id: "merchandising",
    name: "Merchandising",
    icon: ShoppingBagIcon,
    approverRole: "Merchandiser",
    breakdowns: ["product", "store", "week"],
    subjectAreas: [
      {
        id: "sales-stock-cover",
        name: "Sales & stock cover",
        icon: PackageIcon,
        goldTables: ["sales_weekly", "stock_weekly"],
        kpis: ["Weekly sell-through", "Weeks of cover"],
        blocks: [
          sb("load-sales-stock", "Load sales & stock", "read", "Weekly sales and stock by store"),
          sb("cover-threshold", "Cover threshold guard", "check", "Flag stock with too many weeks of cover"),
          sb("sell-through-agg", "Sell-through aggregate", "aggregate", "Sell-through by product and store"),
        ],
      },
      {
        id: "transfers-logistics",
        name: "Transfers & logistics",
        icon: TruckIcon,
        goldTables: ["transfer_costs", "planned_receipts"],
        kpis: ["Ship + pick cost", "Days in transit"],
        blocks: [sb("transfer-feasibility", "Transfer feasibility check", "check", "Can it move in time, at a cost?"), sb("transfer-gain", "Transfer-gain compare", "compare", "Margin gained against the cost")],
      },
      {
        id: "pricing-promotions",
        name: "Pricing & promotions",
        icon: BadgePercentIcon,
        goldTables: ["promotions", "products", "stores"],
        kpis: ["Margin %", "Discount depth", "Price response"],
        blocks: [sb("discount-solver", "Discount-depth solver", "ai", "Recommends the smallest discount that sells"), sb("promo-conflict", "Promotion-conflict guard", "check", "No two promotions on one product")],
      },
      {
        id: "demand-context",
        name: "Demand context",
        icon: CloudSunIcon,
        goldTables: ["weather_weekly", "local_events", "store_status"],
        kpis: ["Footfall multiplier", "Refit status"],
        blocks: [sb("demand-forecast", "Demand forecast (AI)", "ai", "Next weeks' demand per store"), sb("false-alarm", "False-alarm guards", "check", "Refits, closures, weather")],
      },
    ],
  },
  { id: "inventory", name: "Inventory & supply chain", icon: WarehouseIcon, approverRole: "Supply planner", subjectAreas: [] },
  { id: "pricing", name: "Pricing", icon: TagIcon, approverRole: "Pricing manager", subjectAreas: [] },
  { id: "stores", name: "Store operations", icon: StoreIcon, approverRole: "Area manager", subjectAreas: [] },
  { id: "ecommerce", name: "E-commerce", icon: ShoppingCartIcon, approverRole: "E-commerce lead", subjectAreas: [] },
  {
    id: "finance",
    name: "Finance",
    icon: LandmarkIcon,
    approverRole: "Finance lead",
    breakdowns: ["category", "channel"],
    subjectAreas: [
      {
        id: "margin-sales",
        name: "Margin & sales",
        icon: WalletIcon,
        goldTables: ["sales_daily", "margin_by_category"],
        kpis: ["Gross margin %", "Net sales"],
        blocks: [sb("margin-breakdown", "Margin breakdown", "aggregate", "Margin by category and channel")],
      },
      {
        id: "plan-forecast",
        name: "Plan & forecast",
        icon: TargetIcon,
        goldTables: ["plan_weekly", "forecast_weekly"],
        kpis: ["Margin vs plan", "Sales vs forecast"],
        blocks: [sb("plan-variance", "Plan variance compare", "compare", "Actuals against plan")],
      },
      {
        id: "payments",
        name: "Payments",
        icon: CreditCardIcon,
        goldTables: ["payments_daily", "refunds_daily"],
        kpis: ["Payment success rate", "Refund rate"],
        blocks: [sb("payment-anomaly", "Payment anomaly flag", "check", "Flag a drop in payment success")],
      },
    ],
  },
  { id: "workforce", name: "Workforce", icon: UsersIcon, approverRole: "HR business partner", subjectAreas: [] },
];

export const areaOf = (id: string | null | undefined) => businessAreas.find((a) => a.id === id) ?? null;
export const allSubjectAreas = businessAreas.flatMap((a) => a.subjectAreas);

/** Block types for every subject area's blocks, keyed by the block's id */
export const subjectBlockKinds: Record<SubjectBlockType, "automated" | "check" | "ai" | "approval"> = {
  read: "automated",
  aggregate: "automated",
  compare: "automated",
  check: "check",
  ai: "ai",
  approval: "approval",
  deliver: "automated",
};

/** Always on offer, whatever the subject areas: sources, the core blocks, and where results go */
export const coreGroups = [
  { id: "sources", title: "Sources", types: ["browse", "upload", "connect"] },
  { id: "core", title: "Core blocks", types: ["compare", "aggregate", "join", "threshold", "approval", "explain"] },
  { id: "output", title: "Output", types: ["deliver", "flag", "dashboard"] },
];

/* ---------- Templates ---------- */

export type TemplateStep = { id: string; type: string; column: number; y: number; config?: Record<string, string | string[] | number>; title?: string; description?: string };

export type Template = {
  id: string;
  title: string;
  description: string;
  kind: KindId;
  area: string;
  subjectAreas: string[];
  steps: TemplateStep[];
  /** [from, to] or [from, to, "fail"] */
  edges: [string, string, ("fail" | undefined)?][];
};

const chain = (...ids: string[]) => ids.slice(1).map((id, i): [string, string] => [ids[i], id]);

export const templates: Template[] = [
  {
    id: "weekly-margin",
    title: "Weekly gross margin report",
    description: "Explains gross margin by category and channel against plan, every Monday.",
    kind: "analytics",
    area: "finance",
    subjectAreas: ["margin-sales", "plan-forecast"],
    steps: [
      { id: "trigger", type: "trigger", column: 0, y: 40, config: { when: "Every Monday, 07:00" } },
      { id: "read", type: "browse", column: 1, y: 40, config: { table: "margin_by_category" }, title: "Reads margin by category" },
      { id: "breakdown", type: "margin-breakdown", column: 2, y: 40 },
      { id: "variance", type: "plan-variance", column: 2, y: 260, config: { baseline: "Plan" } },
      { id: "explain", type: "explain", column: 2, y: 480, config: { audience: "Finance team", length: 200 } },
      { id: "check", type: "check-narrative", column: 3, y: 40, config: { tolerance: 0.5 } },
      { id: "fallback", type: "exception", column: 3, y: 280 },
      { id: "render", type: "render", column: 4, y: 40, config: { format: "PDF and dashboard" } },
      { id: "deliver", type: "deliver", column: 4, y: 260 },
    ],
    edges: [...chain("trigger", "read", "breakdown", "variance", "explain", "check", "render", "deliver"), ["check", "fallback", "fail"]],
  },
  {
    id: "campaign-spend",
    title: "Campaign overspend alert",
    description: "Checks spend against budget every morning and flags campaigns that run over.",
    kind: "analytics",
    area: "marketing",
    subjectAreas: ["campaign-performance"],
    steps: [
      { id: "trigger", type: "trigger", column: 0, y: 40, config: { when: "Every weekday, 07:00" } },
      { id: "read", type: "browse", column: 1, y: 40, config: { table: "ad_spend_daily" }, title: "Reads ad spend" },
      { id: "attr", type: "attribution-compare", column: 2, y: 40, config: { baseline: "Plan" } },
      { id: "guard", type: "spend-threshold", column: 3, y: 40, config: { limit: 10 } },
      { id: "explain", type: "explain", column: 3, y: 260, config: { audience: "Leadership", length: 120 } },
      { id: "flag", type: "flag", column: 4, y: 40, config: { channel: "Microsoft Teams" } },
    ],
    edges: chain("trigger", "read", "attr", "guard", "explain", "flag"),
  },
  {
    id: "bounce-watch",
    title: "Paid social bounce watch",
    description: "Spots unusual bounce rates by channel and explains what changed.",
    kind: "analytics",
    area: "marketing",
    subjectAreas: ["channel-traffic"],
    steps: [
      { id: "trigger", type: "trigger", column: 0, y: 40, config: { when: "Every weekday, 07:00" } },
      { id: "read", type: "browse", column: 1, y: 40, config: { table: "traffic_daily" }, title: "Reads traffic" },
      { id: "mix", type: "channel-mix", column: 2, y: 40, config: { grain: "Week" } },
      { id: "flag-anomaly", type: "anomaly-flag", column: 3, y: 40, config: { limit: 15 } },
      { id: "explain", type: "explain", column: 3, y: 260, config: { audience: "Leadership", length: 150 } },
      { id: "dashboard", type: "dashboard", column: 4, y: 40, config: { name: "Channel health" } },
    ],
    edges: chain("trigger", "read", "mix", "flag-anomaly", "explain", "dashboard"),
  },
  {
    id: "stuck-stock",
    title: "Stuck stock: transfer, discount or wait",
    description: "Finds stock with too much cover and recommends a move per product × store, for a merchandiser to approve.",
    kind: "decision",
    area: "merchandising",
    subjectAreas: ["sales-stock-cover", "transfers-logistics", "pricing-promotions"],
    steps: [
      { id: "trigger", type: "trigger", column: 0, y: 40, config: { when: "Every Monday, 07:00" } },
      { id: "load", type: "load-sales-stock", column: 1, y: 40, config: { table: "stock_weekly" } },
      { id: "cover", type: "cover-threshold", column: 1, y: 260, config: { limit: 8 } },
      { id: "sell", type: "sell-through-agg", column: 2, y: 40, config: { grain: "Product × store" } },
      { id: "transfer", type: "transfer-feasibility", column: 2, y: 260, config: { limit: 5 } },
      { id: "gain", type: "transfer-gain", column: 2, y: 480, config: { baseline: "Plan" } },
      { id: "solver", type: "discount-solver", column: 2, y: 700, config: { audience: "Store managers" } },
      { id: "verify", type: "check-narrative", column: 2, y: 920, config: { tolerance: 0.5 }, title: "Checks every figure", description: "Holds each recommendation to the data before anyone sees it." },
      { id: "approve", type: "approval", column: 3, y: 40, config: { approver: "Merchandiser" } },
      { id: "rejected", type: "exception", column: 3, y: 280, title: "If rejected", description: "Goes back to Decide with the approver's reason." },
      { id: "write", type: "outbox", column: 4, y: 40, config: { target: "Outbox", dryRun: "Dry run first" } },
    ],
    edges: [...chain("trigger", "load", "cover", "sell", "transfer", "gain", "solver", "verify", "approve", "write"), ["approve", "rejected", "fail"]],
  },
  {
    id: "send-time",
    title: "Email send-time tuning",
    description: "Moves each customer's send time towards their best open time, within a weekly change limit.",
    kind: "process-optimization",
    area: "marketing",
    subjectAreas: ["email-lifecycle"],
    steps: [
      { id: "trigger", type: "trigger", column: 0, y: 40, config: { when: "Every Monday, 07:00" } },
      { id: "read", type: "browse", column: 1, y: 40, config: { table: "email_events" }, title: "Reads email events" },
      { id: "agg", type: "lifecycle-aggregate", column: 1, y: 260, config: { grain: "Week" } },
      { id: "opt", type: "send-time-optimizer", column: 2, y: 40, config: { audience: "Leadership" } },
      { id: "fatigue", type: "fatigue-guard", column: 2, y: 260, config: { limit: 3 } },
      { id: "approve", type: "approval", column: 3, y: 40, config: { approver: "Marketing manager" } },
      { id: "write", type: "outbox", column: 4, y: 40, config: { target: "Outbox", dryRun: "Dry run first" } },
    ],
    edges: chain("trigger", "read", "agg", "opt", "fatigue", "approve", "write"),
  },
];
