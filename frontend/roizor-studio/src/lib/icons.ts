/*
 * The app's icons: Lucide (lucide.dev, ISC licence). Each one is turned into the shape data affectUI's components
 * take (a list of [tag, attributes]), so IconButton, Badge, EmptyState and the rest draw it at their own stroke,
 * and the copied-in affectUI files stay untouched.
 */
import {
  Activity,
  Megaphone,
  MousePointerClick,
  Users,
  Heart,
  Tag,
  Share2,
  ChartColumn,
  Package,
  Truck,
  BadgePercent,
  CloudSun,
  Wallet,
  Landmark,
  CreditCard,
  ShoppingBag,
  Warehouse,
  Store,
  ShoppingCart,
  Lightbulb,
  Bot,
  Gauge,
  LayoutTemplate,
  ArrowLeft,
  Inbox,
  Target,
  TrendingUp,
  TrendingDown,
  Download,
  History,
  FlaskConical,
  ClipboardList,

  ChevronDown,
  CircleMinus,
  Clock,
  Code,
  Zap,
  ArrowRight,
  Bell,
  Briefcase,
  CalendarDays,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  ClipboardCheck,
  Copy,
  Database,
  FileText,
  GitCompare,
  GitMerge,
  GripVertical,
  Hand,
  Keyboard,
  LayoutDashboard,
  Link,
  ListChecks,
  Mail,
  Map,
  Maximize,
  MessageSquare,
  Minus,
  Moon,
  MousePointer2,
  PencilLine,
  Play,
  Plug,
  Plus,
  Redo2,
  Rocket,
  Search,
  Send,
  ShieldCheck,
  Sigma,
  Sparkles,
  Sun,
  Table,
  Trash,
  TriangleExclamationPoint,
  Undo2,
  Upload,
  UserCheck,
  Workflow,
  X,
  PanelLeftClose,
  PanelLeftOpen,
  type IconNode,
} from "lucide";

/** An icon as shape data: what affectUI's `icon` props and the studio's <Icon> take */
export type IconData = readonly (readonly [string, { readonly [key: string]: string | number }])[];

/** Lucide sets the stroke on the <svg>; affectUI expects it on each shape (it then sets its own width) */
const lu = (node: IconNode): IconData =>
  node.map(([tag, attrs]) => [tag, { ...(attrs as Record<string, string | number>), fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" }] as const);

export const ActivityIcon = lu(Activity);
export const PanelLeftCloseIcon = lu(PanelLeftClose);
export const PanelLeftOpenIcon = lu(PanelLeftOpen);
export const MegaphoneIcon = lu(Megaphone);
export const MousePointerClickIcon = lu(MousePointerClick);
export const UsersIcon = lu(Users);
export const HeartIcon = lu(Heart);
export const TagIcon = lu(Tag);
export const Share2Icon = lu(Share2);
export const ChartColumnIcon = lu(ChartColumn);
export const PackageIcon = lu(Package);
export const TruckIcon = lu(Truck);
export const BadgePercentIcon = lu(BadgePercent);
export const CloudSunIcon = lu(CloudSun);
export const WalletIcon = lu(Wallet);
export const LandmarkIcon = lu(Landmark);
export const CreditCardIcon = lu(CreditCard);
export const ShoppingBagIcon = lu(ShoppingBag);
export const WarehouseIcon = lu(Warehouse);
export const StoreIcon = lu(Store);
export const ShoppingCartIcon = lu(ShoppingCart);
export const LightbulbIcon = lu(Lightbulb);
export const BotIcon = lu(Bot);
export const GaugeIcon = lu(Gauge);
export const LayoutTemplateIcon = lu(LayoutTemplate);
export const ArrowLeftIcon = lu(ArrowLeft);
export const InboxIcon = lu(Inbox);
export const TargetIcon = lu(Target);
export const TrendingUpIcon = lu(TrendingUp);
export const TrendingDownIcon = lu(TrendingDown);
export const DownloadIcon = lu(Download);
export const HistoryIcon = lu(History);
export const FlaskIcon = lu(FlaskConical);
export const ClipboardListIcon = lu(ClipboardList);
export const ChevronDownIcon = lu(ChevronDown);
export const SkipIcon = lu(CircleMinus);
export const ClockIcon = lu(Clock);
export const CodeIcon = lu(Code);
export const ZapIcon = lu(Zap);
export const AlertIcon = lu(TriangleExclamationPoint);
export const ArrowRightIcon = lu(ArrowRight);
export const BellIcon = lu(Bell);
export const BriefcaseIcon = lu(Briefcase);
export const CalendarIcon = lu(CalendarDays);
export const CheckIcon = lu(Check);
export const ChevronLeftIcon = lu(ChevronLeft);
export const ChevronRightIcon = lu(ChevronRight);
export const CircleCheckIcon = lu(CircleCheck);
export const ClipboardCheckIcon = lu(ClipboardCheck);
export const CopyIcon = lu(Copy);
export const DashboardIcon = lu(LayoutDashboard);
export const DatabaseIcon = lu(Database);
export const FileTextIcon = lu(FileText);
export const FitIcon = lu(Maximize);
export const GitCompareIcon = lu(GitCompare);
export const GitMergeIcon = lu(GitMerge);
export const GripIcon = lu(GripVertical);
export const HandIcon = lu(Hand);
export const KeyboardIcon = lu(Keyboard);
export const LinkIcon = lu(Link);
export const ListChecksIcon = lu(ListChecks);
export const MailIcon = lu(Mail);
export const MapIcon = lu(Map);
export const MessageIcon = lu(MessageSquare);
export const MinusIcon = lu(Minus);
export const MoonIcon = lu(Moon);
export const PencilIcon = lu(PencilLine);
export const PlayIcon = lu(Play);
export const PlugIcon = lu(Plug);
export const PlusIcon = lu(Plus);
export const PointerIcon = lu(MousePointer2);
export const RedoIcon = lu(Redo2);
export const RocketIcon = lu(Rocket);
export const SearchIcon = lu(Search);
export const SendIcon = lu(Send);
export const ShieldCheckIcon = lu(ShieldCheck);
export const SigmaIcon = lu(Sigma);
export const SparklesIcon = lu(Sparkles);
export const SunIcon = lu(Sun);
export const TableIcon = lu(Table);
export const TrashIcon = lu(Trash);
export const UndoIcon = lu(Undo2);
export const UploadIcon = lu(Upload);
export const UserCheckIcon = lu(UserCheck);
export const WorkflowIcon = lu(Workflow);
export const XIcon = lu(X);
