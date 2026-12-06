/**
 * Pineart's icon names over the main app's Lucide sprite (webapp/src/static/icons, loaded by the page as `#icon-<id>`).
 * The names are kept because categories and links store them (DECORATIVE_ICON_KEYS); each maps to a sprite id.
 * Feature document: curodav-notes/documentation/plan-shared-web-tools-2026-12-06.md
 */

const SPRITE_ID: Record<string, string> = {
  search: "search",
  home: "home",
  compass: "compass",
  settings: "settings",
  boards: "layout-dashboard",
  calendar: "calendar",
  shuffle: "shuffle",
  download: "download",
  upload: "upload",
  crop: "crop",
  addBoard: "square-plus",
  trash: "trash-2",
  restore: "rotate-ccw",
  close: "x",
  plus: "plus",
  sliders: "sliders",
  drag: "grip-vertical",
  globe: "globe",
  image: "image",
  palette: "palette",
  star: "star",
  bookmark: "bookmark",
  extlink: "external-link",
  link: "link",
  folder: "folder",
  heart: "heart",
  layers: "layers",
  camera: "camera",
  kebab: "ellipsis-vertical",
  edit: "pencil",
  tag: "tag",
  focus: "crosshair",
  merge: "merge",
  quote: "quote",
  wrench: "wrench",
  refresh: "refresh-cw",
  scan: "scan",
};

/** Decorative icons offered wherever someone picks a glyph for something of their own — link pills, and
 * tag/category icons (a fixed small set) — as opposed to the rest, which are UI chrome (buttons, menus). */
export const DECORATIVE_ICON_KEYS = [
  "globe",
  "image",
  "palette",
  "star",
  "bookmark",
  "extlink",
  "folder",
  "heart",
  "layers",
  "camera",
  "tag",
] as const;

export function icon(name: string, small = false): string {
  const id = SPRITE_ID[name] ?? SPRITE_ID.globe;
  return `<span class="micon${small ? " small" : ""}"><svg viewBox="0 0 24 24" aria-hidden="true"><use href="#icon-${id}"></use></svg></span>`;
}
