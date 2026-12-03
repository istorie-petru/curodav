/** The search bar's grammar (`tag:x -tag:y color:red orientation:portrait is:untagged words`), as Pineart's server had it,
 * applied here to the whole collection. */

export interface Query {
  tags: string[];
  colors: string[];
  orientations: string[];
  noTags: string[];
  noColors: string[];
  noOrientations: string[];
  flags: Set<string>;
  words: string[];
}

const TOKEN = /(-)?(tag|color|orientation|is):(!)?("[^"]+"|\S+)/gi;
const HUES: Record<string, [number, number]> = {
  red: [345, 10], orange: [10, 45], gold: [45, 68], yellow: [45, 68], green: [68, 165], teal: [165, 200], blue: [200, 260], purple: [260, 300], pink: [300, 345],
};
const GREYS: Record<string, [number, number]> = { black: [0, 0.25], grey: [0.25, 0.75], gray: [0.25, 0.75], white: [0.75, 1.01] };
const OPPOSITE: Record<string, string> = { untagged: "tagged", tagged: "untagged", titled: "untitled", untitled: "titled" };

export function parse(query: string): Query {
  const q: Query = { tags: [], colors: [], orientations: [], noTags: [], noColors: [], noOrientations: [], flags: new Set(), words: [] };
  const rest = query.replace(TOKEN, (_all, minus: string | undefined, key: string, bang: string | undefined, raw: string) => {
    const value = raw.replace(/^"|"$/g, "").toLowerCase();
    const no = Boolean(minus || bang);
    if (key.toLowerCase() === "tag") (no ? q.noTags : q.tags).push(value);
    else if (key.toLowerCase() === "color") (no ? q.noColors : q.colors).push(value);
    else if (key.toLowerCase() === "orientation") (no ? q.noOrientations : q.orientations).push(value);
    else if (value in OPPOSITE) q.flags.add(no ? OPPOSITE[value] : value);
    return " ";
  });
  q.words = rest.toLowerCase().split(/\s+/).filter(Boolean);
  return q;
}

function hsv(hex: string): [number, number, number] {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const d = max - Math.min(r, g, b);
  let hue = 0;
  if (d) hue = max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [hue * 60, max ? d / max : 0, max];
}

function sameColor(have: string, want: string): boolean {
  if (!/^#[0-9a-f]{6}$/i.test(have)) return false;
  const [hue, sat, val] = hsv(have);
  const name = want.replace(/^#/, "");
  if (name in GREYS) return sat < 0.18 && val >= GREYS[name][0] && val < GREYS[name][1];
  if (name in HUES) {
    const [from, to] = HUES[name];
    return sat >= 0.18 && (from < to ? hue >= from && hue < to : hue >= from || hue < to);
  }
  const hex = name.length === 3 ? name.replace(/./g, "$&$&") : name;
  if (!/^[0-9a-f]{6}$/.test(hex)) return false;
  const [h, s, v] = hsv(`#${hex}`);
  if (s < 0.18 || sat < 0.18) return s < 0.18 && sat < 0.18 && Math.abs(v - val) <= 0.28;
  const delta = Math.abs(hue - h) % 360;
  return Math.min(delta, 360 - delta) <= 30;
}

export interface Searchable {
  title: string;
  description: string;
  tags: string[];
  color: string;
  orientation: string;
}

export function matches(item: Searchable, q: Query): boolean {
  const tags = item.tags.map((t) => t.toLowerCase());
  const has = (wanted: string) => tags.some((t) => t === wanted || t.replace(/[^\p{L}\p{N}]+/gu, "-") === wanted);
  if (!q.tags.every(has) || q.noTags.some(has)) return false;
  if (q.colors.length && !q.colors.some((c) => sameColor(item.color, c))) return false;
  if (q.noColors.some((c) => sameColor(item.color, c))) return false;
  if (q.orientations.length && !q.orientations.includes(item.orientation)) return false;
  if (q.noOrientations.includes(item.orientation)) return false;
  if ((q.flags.has("untagged") && tags.length) || (q.flags.has("tagged") && !tags.length)) return false;
  if ((q.flags.has("titled") && !item.title) || (q.flags.has("untitled") && item.title)) return false;
  const words = `${item.title} ${item.description} ${tags.join(" ")}`.toLowerCase().split(/[^\p{L}\p{N}]+/u);
  return q.words.every((w) => words.some((have) => have.startsWith(w)));
}
