/**
 * Line icons drawn as inline SVG (no images, no emoji). 24×24 grid, 1.6 px round strokes,
 * colour = currentColor, so an icon takes the colour of the text around it.
 */
const PATHS: Record<string, JSX.Element> = {
  washer: <><rect x="4" y="3" width="16" height="18" rx="2.5" /><path d="M4 7.5h16" /><circle cx="12" cy="14.5" r="4" /><path d="M7 5.3h.01" /></>,
  dishwasher: <><rect x="4" y="3" width="16" height="18" rx="2.5" /><path d="M4 8h16M10 5.5h4M8 12.5h8M8 16.5h8" /></>,
  dryer: <><rect x="4" y="3" width="16" height="18" rx="2.5" /><path d="M4 7.5h16M7 5.3h.01" /><circle cx="12" cy="14.5" r="4" /><path d="M10.4 14.5a1.6 1.6 0 0 1 3.2 0" /></>,
  fridge: <><rect x="5" y="2.5" width="14" height="19" rx="2.5" /><path d="M5 10h14M8.5 5.5v2M8.5 13v3" /></>,
  tv: <><rect x="3" y="4.5" width="18" height="12.5" rx="2" /><path d="M12 17v3M8.5 20.5h7" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  wrench: <path d="M14.7 6.3a4 4 0 0 0-5.3 5.3L4 17v3h3l5.4-5.4a4 4 0 0 0 5.3-5.3l-2.6 2.6-2.4-.6-.6-2.4z" />,
  search: <><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></>,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3.2 2" /></>,
  house: <><path d="M3.5 11 12 4l8.5 7" /><path d="M6 9.5V20h12V9.5" /><path d="M10 20v-5h4v5" /></>,
  flow: <><rect x="3" y="4" width="6" height="5" rx="1.5" /><rect x="15" y="4" width="6" height="5" rx="1.5" /><rect x="9" y="15" width="6" height="5" rx="1.5" /><path d="M6 9v2.5h12V9M12 11.5V15" /></>,
  camera: <><path d="M4 8h3.2l1.8-2.5h6l1.8 2.5H20v11H4z" /><circle cx="12" cy="13.2" r="3.3" /></>,
  doc: <><path d="M7 3h7l4 4v14H7z" /><path d="M14 3v4h4M9.5 12h5M9.5 15.5h5" /></>,
  warning: <><path d="M12 4 21 19.5H3z" /><path d="M12 10v4.5M12 17h.01" /></>,
  external: <><path d="M14 5h5v5M19 5l-8 8" /><path d="M18 14v5H5V6h5" /></>,
  check: <path d="M5 12.5 9.5 17 19 7" />,
  reply: <><path d="M9 14 5 10l4-4" /><path d="M5 10h9a5 5 0 0 1 0 10h-2" /></>,
  trash: <><path d="M4.5 7h15M10 7V4.5h4V7M6.5 7l1 13h9l1-13" /></>,
  sparkle: <path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9z" />,
  database: <><ellipse cx="12" cy="6" rx="7" ry="2.8" /><path d="M5 6v12c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8V6" /><path d="M5 12c0 1.6 3.1 2.8 7 2.8s7-1.2 7-2.8" /></>,
  layers: <><path d="M12 4 21 9l-9 5-9-5z" /><path d="M3 14l9 5 9-5" /></>,
  text: <path d="M4 6h16M4 12h11M4 18h7" />,
  funnel: <path d="M4 5h16l-6 7.5V18l-4 2v-7.5z" />,
  bars: <path d="M6 20V11M12 20V4M18 20v-6" />,
  shield: <><path d="M12 3 19.5 6v5.5c0 4.6-3.2 8.4-7.5 9.5-4.3-1.1-7.5-4.9-7.5-9.5V6z" /><path d="M8.8 12.2 11 14.4l4.3-4.6" /></>,
  bubble: <path d="M4.5 5h15v11H10l-5.5 4z" />,
  play: <path d="M8 5.5v13l10.5-6.5z" />,
  image: <><rect x="3" y="5" width="18" height="14" rx="2" /><circle cx="8.8" cy="10" r="1.6" /><path d="m21 16-5-5-9.5 8" /></>,
  chevron: <path d="m9 6 6 6-6 6" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  cpu: <><rect x="7" y="7" width="10" height="10" rx="2" /><path d="M10 3.5V7M14 3.5V7M10 17v3.5M14 17v3.5M3.5 10H7M3.5 14H7M17 10h3.5M17 14h3.5" /></>,
  question: <><path d="M4.5 5h15v11H10l-5.5 4z" /><path d="M10.3 9.2a1.8 1.8 0 1 1 2.6 1.6c-.6.3-.9.7-.9 1.3M12 14h.01" /></>,
  answer: <><path d="M4.5 5h15v11H10l-5.5 4z" /><path d="M8.5 10.5 11 13l4.5-4.5" /></>,
  hexkey: <path d="M7 3.5h3.2v11.8a1.6 1.6 0 0 0 1.6 1.6h8.7v3.6H11a4 4 0 0 1-4-4z" />,
  shelf: <><rect x="5" y="3" width="14" height="18" rx="1.5" /><path d="M5 9h14M5 15h14M8.5 6h2M8.5 12h4M8.5 18h3" /></>,
  key: <><circle cx="8" cy="15" r="4" /><path d="m10.9 12.1 8.6-8.6M16.5 6.5l2.5 2.5M14 9l2 2" /></>,
  copy: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V5.5A1.5 1.5 0 0 0 14.5 4h-9A1.5 1.5 0 0 0 4 5.5v9A1.5 1.5 0 0 0 5.5 16H8" /></>,
  scissors: <><circle cx="6.5" cy="7" r="2.5" /><circle cx="6.5" cy="17" r="2.5" /><path d="M8.6 8.4 20 17M8.6 15.6 20 7" /></>,
};

export type IconName = keyof typeof PATHS;

export default function Icon({ name, size = 20, className }: { name: string; size?: number; className?: string }) {
  return (
    <svg className={"icon" + (className ? " " + className : "")} width={size} height={size} viewBox="0 0 24 24"
         fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {PATHS[name] ?? PATHS.wrench}
    </svg>
  );
}

/** Category id -> icon (custom categories get the wrench). */
export function categoryIcon(id?: string | null): string {
  if (id === "furniture") return "shelf";
  return id && ["washer", "dishwasher", "dryer", "fridge", "tv"].includes(id) ? id : "wrench";
}
