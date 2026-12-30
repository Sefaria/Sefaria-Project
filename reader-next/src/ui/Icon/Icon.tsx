import type { SVGAttributes } from "react";
import Alef from "@sefaria/design-system/icons/alef.svg?react";
import AppWindow from "@sefaria/design-system/icons/app-window.svg?react";
import ArrowLeft from "@sefaria/design-system/icons/arrow-left.svg?react";
import ArrowRight from "@sefaria/design-system/icons/arrow-right.svg?react";
import ArrowUpDown from "@sefaria/design-system/icons/arrow-up-down.svg?react";
import Bell from "@sefaria/design-system/icons/bell.svg?react";
import BookAlef from "@sefaria/design-system/icons/book-alef.svg?react";
import BookBookmark from "@sefaria/design-system/icons/book-bookmark.svg?react";
import BookOpen from "@sefaria/design-system/icons/book-open.svg?react";
import Bookmark from "@sefaria/design-system/icons/bookmark.svg?react";
import CalendarDays from "@sefaria/design-system/icons/calendar-days.svg?react";
import Check from "@sefaria/design-system/icons/check.svg?react";
import ChevronDown from "@sefaria/design-system/icons/chevron-down.svg?react";
import ChevronLeft from "@sefaria/design-system/icons/chevron-left.svg?react";
import ChevronRight from "@sefaria/design-system/icons/chevron-right.svg?react";
import ChevronUp from "@sefaria/design-system/icons/chevron-up.svg?react";
import CircleChevronRight from "@sefaria/design-system/icons/circle-chevron-right.svg?react";
import CircleMinus from "@sefaria/design-system/icons/circle-minus.svg?react";
import CirclePlay from "@sefaria/design-system/icons/circle-play.svg?react";
import CirclePlus from "@sefaria/design-system/icons/circle-plus.svg?react";
import CircleQuestionMark from "@sefaria/design-system/icons/circle-question-mark.svg?react";
import CircleUserRound from "@sefaria/design-system/icons/circle-user-round.svg?react";
import CircleX from "@sefaria/design-system/icons/circle-x.svg?react";
import Columns2 from "@sefaria/design-system/icons/columns-2.svg?react";
import Copy from "@sefaria/design-system/icons/copy.svg?react";
import Ellipsis from "@sefaria/design-system/icons/ellipsis.svg?react";
import ExternalLink from "@sefaria/design-system/icons/external-link.svg?react";
import Eye from "@sefaria/design-system/icons/eye.svg?react";
import EyeOff from "@sefaria/design-system/icons/eye-off.svg?react";
import Feather from "@sefaria/design-system/icons/feather.svg?react";
import FilePlus from "@sefaria/design-system/icons/file-plus.svg?react";
import FileText from "@sefaria/design-system/icons/file-text.svg?react";
import Flag from "@sefaria/design-system/icons/flag.svg?react";
import Funnel from "@sefaria/design-system/icons/funnel.svg?react";
import Globe from "@sefaria/design-system/icons/globe.svg?react";
import GraduationCap from "@sefaria/design-system/icons/graduation-cap.svg?react";
import Grip from "@sefaria/design-system/icons/grip.svg?react";
import Hash from "@sefaria/design-system/icons/hash.svg?react";
import Heart from "@sefaria/design-system/icons/heart.svg?react";
import Info from "@sefaria/design-system/icons/info.svg?react";
import Keyboard from "@sefaria/design-system/icons/keyboard.svg?react";
import LanguagesHebrew from "@sefaria/design-system/icons/languages-hebrew.svg?react";
import Layers from "@sefaria/design-system/icons/layers.svg?react";
import LayoutGrid from "@sefaria/design-system/icons/layout-grid.svg?react";
import LetterA from "@sefaria/design-system/icons/letter-a.svg?react";
import Link from "@sefaria/design-system/icons/link.svg?react";
import LinkBroken from "@sefaria/design-system/icons/link-broken.svg?react";
import List from "@sefaria/design-system/icons/list.svg?react";
import LogIn from "@sefaria/design-system/icons/log-in.svg?react";
import LogOut from "@sefaria/design-system/icons/log-out.svg?react";
import Mail from "@sefaria/design-system/icons/mail.svg?react";
import Menu from "@sefaria/design-system/icons/menu.svg?react";
import MessageSquare from "@sefaria/design-system/icons/message-square.svg?react";
import Pause from "@sefaria/design-system/icons/pause.svg?react";
import Pencil from "@sefaria/design-system/icons/pencil.svg?react";
import Play from "@sefaria/design-system/icons/play.svg?react";
import Presentation from "@sefaria/design-system/icons/presentation.svg?react";
import RotateCcwClock from "@sefaria/design-system/icons/rotate-ccw-clock.svg?react";
import School from "@sefaria/design-system/icons/school.svg?react";
import ScrollText from "@sefaria/design-system/icons/scroll-text.svg?react";
import Search from "@sefaria/design-system/icons/search.svg?react";
import Settings from "@sefaria/design-system/icons/settings.svg?react";
import Share2 from "@sefaria/design-system/icons/share-2.svg?react";
import SlidersHorizontal from "@sefaria/design-system/icons/sliders-horizontal.svg?react";
import Smartphone from "@sefaria/design-system/icons/smartphone.svg?react";
import Sparkle from "@sefaria/design-system/icons/sparkle.svg?react";
import SquarePen from "@sefaria/design-system/icons/square-pen.svg?react";
import Star from "@sefaria/design-system/icons/star.svg?react";
import Trash from "@sefaria/design-system/icons/trash.svg?react";
import User from "@sefaria/design-system/icons/user.svg?react";
import Volume2 from "@sefaria/design-system/icons/volume-2.svg?react";
import Waypoints from "@sefaria/design-system/icons/waypoints.svg?react";
import X from "@sefaria/design-system/icons/x.svg?react";
import styles from "./Icon.module.css";

/**
 * The design system's icons this client uses, by their names there. To add one, find it by meaning in
 * node_modules/@sefaria/design-system/icons/icons.json (its AGENTS.md says how), then import its file here: no SVG code in this client.
 */
const ICONS = {
  alef: Alef,
  "app-window": AppWindow,
  "arrow-left": ArrowLeft,
  "arrow-right": ArrowRight,
  "arrow-up-down": ArrowUpDown,
  bell: Bell,
  "book-alef": BookAlef,
  "book-bookmark": BookBookmark,
  "book-open": BookOpen,
  bookmark: Bookmark,
  "calendar-days": CalendarDays,
  check: Check,
  "chevron-down": ChevronDown,
  "chevron-left": ChevronLeft,
  "chevron-right": ChevronRight,
  "chevron-up": ChevronUp,
  "circle-chevron-right": CircleChevronRight,
  "circle-minus": CircleMinus,
  "circle-play": CirclePlay,
  "circle-plus": CirclePlus,
  "circle-question-mark": CircleQuestionMark,
  "circle-user-round": CircleUserRound,
  "circle-x": CircleX,
  "columns-2": Columns2,
  copy: Copy,
  ellipsis: Ellipsis,
  "external-link": ExternalLink,
  eye: Eye,
  "eye-off": EyeOff,
  feather: Feather,
  "file-plus": FilePlus,
  "file-text": FileText,
  flag: Flag,
  funnel: Funnel,
  globe: Globe,
  "graduation-cap": GraduationCap,
  grip: Grip,
  hash: Hash,
  heart: Heart,
  info: Info,
  keyboard: Keyboard,
  "languages-hebrew": LanguagesHebrew,
  layers: Layers,
  "layout-grid": LayoutGrid,
  "letter-a": LetterA,
  link: Link,
  "link-broken": LinkBroken,
  list: List,
  "log-in": LogIn,
  "log-out": LogOut,
  mail: Mail,
  menu: Menu,
  "message-square": MessageSquare,
  pause: Pause,
  pencil: Pencil,
  play: Play,
  presentation: Presentation,
  "rotate-ccw-clock": RotateCcwClock,
  school: School,
  "scroll-text": ScrollText,
  search: Search,
  settings: Settings,
  "share-2": Share2,
  "sliders-horizontal": SlidersHorizontal,
  smartphone: Smartphone,
  sparkle: Sparkle,
  "square-pen": SquarePen,
  star: Star,
  trash: Trash,
  user: User,
  "volume-2": Volume2,
  waypoints: Waypoints,
  x: X,
} as const;

export type IconName = keyof typeof ICONS;
export const ICON_NAMES = Object.keys(ICONS) as IconName[];

/** Icons that point along the line, mirrored in right-to-left text (icons.json marks them "flip"). */
export const FLIPPED: ReadonlySet<IconName> = new Set<IconName>(["arrow-left", "arrow-right", "chevron-left", "chevron-right", "circle-chevron-right", "external-link", "file-text", "list", "log-in", "log-out", "scroll-text", "volume-2"]);

/** The icons that start red, not muted (icons.json: "icon-error"). */
export const STARTS_RED: ReadonlySet<IconName> = new Set<IconName>(["trash"]);

/** The design system's three sizes: 12, 18 and 24px. */
export type IconSize = "small" | "medium" | "large";
/** The design system's icon colours, or `inherit` for the text colour around the icon (a category's colour, a link's). */
export type IconColor = "muted" | "default" | "inverse" | "error" | "inherit";

export interface IconProps extends Omit<SVGAttributes<SVGSVGElement>, "name" | "color" | "width" | "height"> {
  name: IconName;
  size?: IconSize;
  /** Muted (red for `trash`) unless a design says otherwise; a muted icon in a button or link darkens on hover. */
  color?: IconColor;
  /** Accessible name. Omit for decorative icons (hidden from assistive tech). */
  label?: string;
  /** Draw the shape filled (for toggled states such as a saved passage's star). */
  filled?: boolean;
}

export function Icon({ name, size = "medium", color = STARTS_RED.has(name) ? "error" : "muted", label, filled, className, ...rest }: IconProps) {
  const Svg = ICONS[name];
  return (
    <Svg
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
      focusable="false"
      data-icon={name}
      {...(filled ? { fill: "currentColor" } : {})}
      {...rest}
      className={[styles.icon, styles[size], color !== "inherit" && styles[color], FLIPPED.has(name) && styles.flip, className].filter(Boolean).join(" ")}
    />
  );
}
