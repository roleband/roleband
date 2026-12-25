// Single UI icon set for the whole dashboard.
//
// Backed by `lucide-react` (Feather's maintained continuation, ISC).
//
// NAMES ARE OURS, not Lucide's. The indirection is the point: it keeps call
// sites off upstream's naming churn (upstream renames glyphs, such as
// `help-circle` -> `circle-question-mark`), so a rename there is a one-line
// edit here.
//
// Brand/company marks are NOT in this set — Lucide carries no company logos.
// Those live in `CompanyIcon.tsx`, backed by Simple Icons.
// Canonical Lucide names only — the older `XCircle`/`HelpCircle`/`CheckCircle2`
// aliases still resolve but are deprecated upstream.
import {
  Activity,
  Download,
  Send,
  Upload,
  Link,
  Lock,
  Ellipsis,
  MessageSquare,
  SquareKanban,
  Undo2,
  Cloud,
  ArrowDown,
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Bell,
  Building2,
  ChartColumn,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  CircleAlert,
  CircleCheck,
  CircleHelp,
  CircleMinus,
  CircleX,
  CalendarClock,
  CalendarDays,
  CircleDashed,
  Clock,
  Columns2,
  Compass,
  Copy,
  Crosshair,
  Scale,
  Laptop,
  ExternalLink,
  Eye,
  EyeOff,
  GripVertical,
  Blocks,
  Files,
  Forward,
  Gem,
  Globe,
  Info,
  LayoutGrid,
  MapPin,
  Minus,
  Moon,
  OctagonX,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Play,
  Pencil,
  Pointer,
  Plus,
  Puzzle,
  RefreshCw,
  Search,
  Settings,
  Shield,
  SlidersHorizontal,
  Sparkles,
  Star,
  Sun,
  Trash2,
  TrendingDown,
  TrendingUp,
  TriangleAlert,
  UserRound,
  X,
  type LucideIcon,
} from "lucide-react";

// Our stable name -> upstream component. Adding a glyph means adding a row here
// and nothing else.
const ICONS = {
  activity: Activity,
  alert: TriangleAlert,
  alertCircle: CircleAlert,
  arrowDown: ArrowDown,
  arrowLeft: ArrowLeft,
  arrowLeftRight: ArrowLeftRight,
  arrowRight: ArrowRight,
  arrowUp: ArrowUp,
  arrowUpRight: ArrowUpRight,
  bell: Bell,
  building: Building2,
  calendar: CalendarDays,
  // What is due, by day: the pipeline's Up next.
  calendarClock: CalendarClock,
  // Not started yet: the pipeline's Considering.
  circleDashed: CircleDashed,
  // A link on the bar over words selected in the notes.
  link: Link,
  chart: ChartColumn,
  check: Check,
  checkCircle: CircleCheck,
  chevronDown: ChevronDown,
  chevronLeft: ChevronLeft,
  chevronRight: ChevronRight,
  chevronUp: ChevronUp,
  clock: Clock,
  // The few roles worth a move: Top picks.
  crosshair: Crosshair,
  close: X,
  columns: Columns2,
  // Roles side by side. Not `columns`, which is a table's column picker.
  compare: Scale,
  undo: Undo2,
  compass: Compass,
  copy: Copy,
  // A file saved to the person's computer.
  download: Download,
  edit: Pencil,
  errorOctagon: OctagonX,
  external: ExternalLink,
  eye: Eye,
  eyeOff: EyeOff,
  grip: GripVertical,
  // Two postings stacked: the Duplicates tab. `copy` is the copy action.
  files: Files,
  // Forwarded post: a posting listed at a new address. `arrowUpRight` opens a link.
  forward: Forward,
  gear: Settings,
  gem: Gem,
  globe: Globe,
  grid: LayoutGrid,
  help: CircleHelp,
  info: Info,
  minus: Minus,
  // A round that did not take place: its outcome in a role's past interviews.
  minusCircle: CircleMinus,
  // A role's actions behind one button: a card's menu.
  more: Ellipsis,
  message: MessageSquare,
  moon: Moon,
  panelCollapse: PanelLeftClose,
  panelExpand: PanelLeftOpen,
  cloud: Cloud,
  laptop: Laptop,
  // A choice held back above this one, which it cannot open.
  lock: Lock,
  pause: Pause,
  // Columns of cards: the pipeline's Board.
  board: SquareKanban,
  // Pieces fitted together: the Features page, where the person chooses what
  // the side bar lists. `plugin` is the puzzle piece, `grid` the Radar.
  blocks: Blocks,
  play: Play,
  // A plugin: an add-on piece that fits into RoleBand.
  plugin: Puzzle,
  person: UserRound,
  pin: MapPin,
  // A site read only when its person asks: their hand on the scan.
  pointer: Pointer,
  plus: Plus,
  refresh: RefreshCw,
  search: Search,
  // Gone with an application: a CV marked sent.
  send: Send,
  // A careers site that limits automated collection.
  shield: Shield,
  sliders: SlidersHorizontal,
  sparkle: Sparkles,
  star: Star,
  sun: Sun,
  trash: Trash2,
  trendDown: TrendingDown,
  trendUp: TrendingUp,
  // A file given from the person's computer.
  upload: Upload,
  xCircle: CircleX,
  // `cluster` reads as "related things joined" — a share/node graph, not a grid.
} satisfies Record<string, LucideIcon>;

/** Every glyph the dashboard may render. Carriers type against this, so a typo
 *  fails the build instead of silently rendering an empty <svg>. */
export type IconName = keyof typeof ICONS;

/** Glyphs drawn larger than the size a caller asks for, so they fill the
 *  room the square glyphs beside them fill. The scale is wide and short, with
 *  thin pans, so at the asked size it reads a step smaller than the star or
 *  the menu it sits with. Only the shape grows: its stroke is thinned by the
 *  same factor, so its lines are as thick as every other icon's at that size
 *  and it stays one of the set. */
export const OPTICAL_SIZE: Partial<Record<IconName, number>> = { compare: 1.25 };

export function Icon({
  name,
  size = 16,
  filled = false,
}: {
  name: IconName;
  size?: number;
  /** Solid-fill variant. Only meaningful for glyphs with an enclosed area
   *  (`star`, `gem`); used for on/off affordances like the favorite toggle. */
  filled?: boolean;
}) {
  const Glyph = ICONS[name];
  const grow = OPTICAL_SIZE[name] ?? 1;
  const drawn = Math.round(size * grow);
  return (
    <Glyph
      width={drawn}
      height={drawn}
      strokeWidth={2 * (size / drawn)}
      fill={filled ? "currentColor" : "none"}
      aria-hidden="true"
      focusable="false"
    />
  );
}
