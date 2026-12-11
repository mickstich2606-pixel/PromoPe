/*
 * One icon per KPI, by what it measures, wherever a KPI is shown: the subject area's details, the Data tab's KPI
 * cards and the Report's KPI cards. A KPI's name decides it first (ROAS, CAC, spend…); anything else gets its unit's.
 */
import {
  BadgePercentIcon,
  CalendarIcon,
  GaugeIcon,
  HeartIcon,
  MailIcon,
  MousePointerClickIcon,
  PackageIcon,
  ShoppingCartIcon,
  SigmaIcon,
  TagIcon,
  TargetIcon,
  TrendingUpIcon,
  TruckIcon,
  UsersIcon,
  WalletIcon,
  type IconData,
} from "@/lib/icons";
import { unitOf, type Unit } from "@/lib/report";

const byName: [RegExp, IconData][] = [
  [/roas|return on|multiplier/i, TrendingUpIcon],
  [/spend|budget|cost/i, WalletIcon],
  [/cac|acquisition|clv|customer|loyal|churn|retention|repeat/i, UsersIcon],
  [/margin/i, BadgePercentIcon],
  [/ctr|click|traffic|session|visit|bounce|conversion/i, MousePointerClickIcon],
  [/open rate|email|unsubscribe|send/i, MailIcon],
  [/discount|promo|markdown|uplift|offer/i, TagIcon],
  [/stock|cover|inventory|sell-through|units|availability/i, PackageIcon],
  [/transit|delivery|ship|fulfil/i, TruckIcon],
  [/forecast|plan|target/i, TargetIcon],
  [/engagement|social|share|reach|follower/i, HeartIcon],
  [/sales|revenue|order|basket|aov/i, ShoppingCartIcon],
];

const byUnit: Record<Unit, IconData> = { money: WalletIcon, pct: BadgePercentIcon, count: SigmaIcon, days: CalendarIcon, weeks: CalendarIcon, ratio: GaugeIcon };

export function kpiIcon(name: string): IconData {
  return byName.find(([re]) => re.test(name))?.[1] ?? byUnit[unitOf(name)];
}
