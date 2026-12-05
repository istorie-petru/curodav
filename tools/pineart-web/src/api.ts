/**
 * Pineart's calls, answered by Curodav. The screens keep the shapes and numbers they were written for; here the whole
 * collection is read from /pineart/data, filtered and sorted in the browser, and changes go back as small writes.
 * A number is made from each uid or name, the same on every load.
 */

import { matches, parse } from "./search";
import type {
  Board, BulkImportResult, CitationExport, GraphNode, ImportResult, Item, ItemPage, Link, NearDuplicatePair, OnThisDayGroup,
  Settings, SortKey, Tag, TagCategory, TagClearColorsResult, TagGraph, TagGraphRule, TagLinkResult, TagMergeResult, TagSuggestion,
  UploadResult, VersionList,
} from "./types";

export class ApiError extends Error {
  constructor(override readonly message: string, readonly status: number, readonly fieldErrors: { loc: (string | number)[]; msg: string }[] = []) {
    super(message);
    this.name = "ApiError";
  }
}

type ConnectivityHandler = (online: boolean) => void;
let onConnectivityChange: ConnectivityHandler | null = null;
export function setConnectivityHandler(handler: ConnectivityHandler): void {
  onConnectivityChange = handler;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/pineart/${path}`, { credentials: "same-origin", cache: "no-store", ...init });
  } catch {
    onConnectivityChange?.(false);
    throw new ApiError("Could not reach the server. Check your connection.", 0);
  }
  onConnectivityChange?.(true);
  // A session that ended answers with the login page; reloading takes the user there and back.
  if (response.status === 401 || (response.redirected && response.url.includes("/login"))) {
    window.location.reload();
    throw new ApiError("Please sign in again.", 401);
  }
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* keep the status line */
    }
    throw new ApiError(detail, response.status);
  }
  return (await response.json()) as T;
}

// ---------------------------------------------------------------- what the server sends

interface RawItem {
  uid: string; title: string; description: string; source_url: string; width: number; height: number; color: string; added_at: string;
  version: string; tags: string[]; filesize: number; shown: string;
  versions: { uid: string; width: number; height: number; filesize: number; label: string; version: string }[];
}
interface RawBoard {
  uid: string; name: string; description: string; automatic: boolean; by_hand: boolean; cover: string; sub_tags: string[]; items: string[];
  query: string[]; match_mode: "all" | "any";
}
interface Raw {
  items: RawItem[];
  boards: RawBoard[];
  keywords: { name: string; color: string; category: string; sensitive: boolean; link_url: string; icon: string }[];
  categories: { name: string; color: string; icon: string; links_enabled: boolean }[];
  rules: { uid: string; name: string; from_category: string; to_category: string; via_category: string }[];
  links: { uid: string; title: string; url: string; description: string; group_name: string; icon: string; cover: string }[];
  profile: Record<string, string>;
  trash: { uid: string; title: string; deleted_at: string; version: string; width: number; height: number; color: string }[];
}

// ---------------------------------------------------------------- ids

const uids = new Map<number, string>();
function id(key: string): number {
  let hash = 0x811c9dc5;
  for (let i = 0; i < key.length; i++) hash = Math.imul(hash ^ key.charCodeAt(i), 0x01000193);
  const n = (hash >>> 0) || 1;
  uids.set(n, key);
  return n;
}
function uid(n: number): string {
  const found = uids.get(n);
  if (!found) throw new ApiError("That is no longer here.", 404);
  return found.replace(/^(tag|cat|board|link|rule):/, "");
}
const tagId = (name: string) => id(`tag:${name.toLowerCase()}`);
const catId = (name: string) => id(`cat:${name.toLowerCase()}`);

// ---------------------------------------------------------------- the collection, read once and again after a change

let cache: Promise<Raw> | null = null;
let nsfwTags = new Set<string>();
function data(): Promise<Raw> {
  if (!cache) {
    cache = request<Raw>("data").then((raw) => {
      nsfwTags = new Set(raw.keywords.filter((k) => k.sensitive).map((k) => k.name.toLowerCase()));
      // Every id the address bar might name is known as soon as the data is here.
      raw.items.forEach((i) => { id(i.uid); i.versions.forEach((v) => id(v.uid)); });
      raw.boards.forEach((b) => id(`board:${b.uid}`));
      raw.keywords.forEach((k) => tagId(k.name));
      raw.categories.forEach((c) => catId(c.name));
      return raw;
    });
    cache.catch(() => { cache = null; });
  }
  return cache;
}
function forget(): void {
  cache = null;
}

async function send<T = Record<string, string>>(path: string, body: unknown = {}): Promise<T> {
  const init: RequestInit = body instanceof FormData ? { method: "POST", body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  try {
    return await request<T>(path, init);
  } finally {
    forget();
  }
}
const at = (value: string) => encodeURIComponent(value);

// ---------------------------------------------------------------- shapes

const LOCAL = "pineart.settings";
const DEFAULTS = {
  "appearance.theme": "system", "appearance.palette": "", "appearance.accent_color": "", "collection.page_size": 40, "collection.default_sort": "added_at",
  "collection.infinite_scroll": true, "collection.nsfw_mode": false, "tagGraph.charge_strength": -420, "tagGraph.link_distance": 110,
  "tagGraph.link_strength": 0.2, "tagGraph.center_strength": 0.1, "tagGraph.show_categories": false,
};
function local(): typeof DEFAULTS {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(LOCAL) ?? "{}") };
  } catch {
    return { ...DEFAULTS };
  }
}

const imageUrl = (key: string, version = "", size = 0) => `/pineart/image/${at(key)}?size=${size}&v=${version}`;

function category(raw: Raw, name: string): TagCategory | null {
  const i = raw.categories.findIndex((c) => c.name.toLowerCase() === name.toLowerCase());
  if (i < 0) return null;
  const c = raw.categories[i];
  return { id: catId(c.name), name: c.name, slug: c.name, color: c.color || "#8d8d8d", position: i, links_enabled: c.links_enabled, icon: c.icon || null };
}

function tag(raw: Raw, name: string): Tag {
  const k = raw.keywords.find((x) => x.name.toLowerCase() === name.toLowerCase());
  return {
    id: tagId(k?.name ?? name), name: k?.name ?? name, slug: (k?.name ?? name).toLowerCase(), color: k?.color || null,
    category: k?.category ? category(raw, k.category) : null, link_url: k?.link_url || null, nsfw: Boolean(k?.sensitive), icon: k?.icon || null,
  };
}

const orientation = (w: number, h: number): Item["orientation"] => (w === h ? "square" : w > h ? "landscape" : "portrait");

function item(raw: Raw, r: RawItem): Item {
  return {
    id: id(r.uid), hash: r.version, phash: null, title: r.title || null, description: r.description || null, width: r.width, height: r.height,
    filesize: r.filesize, mime_type: "image/*", source_url: r.source_url || null, dominant_color: r.color || null,
    orientation: orientation(r.width, r.height), parent_item_id: null, derivative_target: null, variant_label: null, version_of_id: null,
    canonical_version_id: r.shown !== r.uid ? id(r.shown) : null, displayed_item_id: id(r.shown), is_deleted: false, deleted_at: null,
    added_at: r.added_at, updated_at: r.added_at, tags: r.tags.map((t) => tag(raw, t)),
    urls: { thumb: imageUrl(r.uid, r.version, 480), display: imageUrl(r.uid, r.version, 1600), download: imageUrl(r.uid, r.version) },
  };
}

function binned(r: Raw["trash"][number]): Item {
  return {
    id: id(r.uid), hash: r.version, phash: null, title: r.title || null, description: null, width: r.width, height: r.height, filesize: 0,
    mime_type: "image/*", source_url: null, dominant_color: r.color || null, orientation: orientation(r.width, r.height), parent_item_id: null,
    derivative_target: null, variant_label: null, version_of_id: null, canonical_version_id: null, displayed_item_id: null, is_deleted: true,
    deleted_at: r.deleted_at, added_at: r.deleted_at, updated_at: r.deleted_at, tags: [],
    urls: { thumb: imageUrl(r.uid, r.version, 480), display: imageUrl(r.uid, r.version, 1600), download: imageUrl(r.uid, r.version) },
  };
}

/** Pictures with a sensitive tag stay out of ordinary browsing; NSFW mode shows only them; naming the tag finds them. */
function allowed(r: RawItem, named: string[] = []): boolean {
  const sensitive = r.tags.map((t) => t.toLowerCase()).filter((t) => nsfwTags.has(t));
  if (sensitive.some((t) => named.includes(t))) return true;
  return local()["collection.nsfw_mode"] ? sensitive.length > 0 : sensitive.length === 0;
}

function find(raw: Raw, n: number): RawItem {
  const key = uid(n);
  const found = raw.items.find((i) => i.uid === key) ?? raw.items.find((i) => i.versions.some((v) => v.uid === key));
  if (!found) throw new ApiError("That picture is no longer here.", 404);
  return found;
}

function rawBoard(raw: Raw, n: number): RawBoard {
  const key = uid(n);
  const found = raw.boards.find((b) => b.uid === key && !b.automatic);
  if (!found) throw new ApiError("That board is no longer here.", 404);
  return found;
}

function boardItems(raw: Raw, b: RawBoard): RawItem[] {
  const byUid = new Map(raw.items.map((i) => [i.uid, i]));
  return b.items.map((u) => byUid.get(u)).filter((i): i is RawItem => Boolean(i) && allowed(i as RawItem));
}

function board(raw: Raw, b: RawBoard): Board {
  const shown = boardItems(raw, b);
  const cover = shown.find((i) => i.uid === b.cover) ?? (b.cover && !raw.items.some((i) => i.uid === b.cover) ? null : shown[0]);
  return {
    id: id(`board:${b.uid}`), name: b.name, slug: b.name.toLowerCase(), description: b.description || null,
    cover_item_id: b.cover ? id(b.cover) : null,
    cover_url: cover ? imageUrl(cover.uid, cover.version, 480) : cover === null ? imageUrl(b.cover, "", 480) : null,
    is_dynamic: !b.by_hand, created_at: "", position: raw.boards.indexOf(b), item_count: shown.length,
    query_tags: b.query.map((t) => tag(raw, t)), match_mode: b.match_mode, subboard_tags: b.sub_tags.map((t) => tag(raw, t)),
  };
}

function link(raw: Raw, l: Raw["links"][number]): Link {
  return {
    id: id(`link:${l.uid}`), title: l.title, url: l.url, description: l.description || null, group_name: l.group_name || null, icon: l.icon || null,
    position: raw.links.indexOf(l), cover_item_id: l.cover ? id(l.cover) : null, cover_url: l.cover ? imageUrl(l.cover, "", 480) : null,
  };
}

function rule(raw: Raw, r: Raw["rules"][number]): TagGraphRule {
  return { id: id(`rule:${r.uid}`), name: r.name, from_category: category(raw, r.from_category)!, to_category: category(raw, r.to_category)!, via_category: category(raw, r.via_category)! };
}

// A random order stays the same from page to page, and changes on the next fresh load of the list.
let seed = 1;
function ordered(list: RawItem[], sort: SortKey): RawItem[] {
  const out = list.slice();
  if (sort === "random") {
    const rank = (i: RawItem) => Math.imul(id(i.uid) ^ seed, 0x9e3779b1) >>> 0;
    return out.sort((a, b) => rank(a) - rank(b));
  }
  if (sort === "dimensions") return out.sort((a, b) => b.width * b.height - a.width * a.height);
  if (sort === "filesize") return out.sort((a, b) => b.filesize - a.filesize);
  if (sort === "title") return out.sort((a, b) => a.title.localeCompare(b.title));
  return out.sort((a, b) => b.added_at.localeCompare(a.added_at));
}

function page(items: Item[], cursor: string | null | undefined, limit: number): ItemPage {
  const from = Number(cursor ?? 0);
  return { items: items.slice(from, from + limit), next_cursor: from + limit < items.length ? String(from + limit) : null, total: items.length };
}

async function itemById(n: number): Promise<Item> {
  const raw = await data();
  const key = uid(n);
  const owner = find(raw, n);
  if (owner.uid === key) return item(raw, owner);
  return versionItem(raw, owner, owner.versions.find((v) => v.uid === key)!);
}

function versionItem(raw: Raw, owner: RawItem, v: RawItem["versions"][number]): Item {
  return {
    ...item(raw, owner), id: id(v.uid), width: v.width, height: v.height, filesize: v.filesize, variant_label: v.label || null,
    version_of_id: v.uid === owner.uid ? null : id(owner.uid), orientation: orientation(v.width, v.height),
    // `shown` follows the chosen version; the original's own file is asked for by version so each keeps its own picture.
    urls: { thumb: `${imageUrl(v.uid, v.version)}&own=1`, display: `${imageUrl(v.uid, v.version)}&own=1`, download: `${imageUrl(v.uid, v.version)}&own=1` },
  };
}

async function versions(n: number): Promise<VersionList> {
  const raw = await data();
  const owner = find(raw, n);
  const list = owner.versions.length
    ? owner.versions
    : [{ uid: owner.uid, width: owner.width, height: owner.height, filesize: owner.filesize, label: "", version: owner.version }];
  return { artwork_id: id(owner.uid), canonical_id: id(owner.shown), versions: list.map((v) => versionItem(raw, owner, v)) };
}

function fields(values: Record<string, unknown>): FormData {
  const form = new FormData();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null) form.append(key, value as string | Blob);
  }
  return form;
}

export interface ListItemsParams {
  q?: string;
  board?: number;
  subboard_tag?: number[];
  sort?: SortKey;
  cursor?: string | null;
  limit?: number;
  random?: boolean;
}

export const api = {
  health: () => request<{ status: string }>("health"),

  // ---------------------------------------------------------------- pictures
  async listItems(params: ListItemsParams = {}): Promise<ItemPage> {
    const raw = await data();
    const sort: SortKey = params.random ? "random" : params.sort ?? local()["collection.default_sort"] as SortKey;
    if (sort === "random" && !params.cursor) seed = (Math.random() * 0xffffffff) >>> 0;
    const query = parse(params.q ?? "");
    let list: RawItem[];
    let handOrder = false;
    if (params.board !== undefined) {
      const b = rawBoard(raw, params.board);
      list = boardItems(raw, b);
      handOrder = b.by_hand && sort === "added_at";
      const subs = (params.subboard_tag ?? []).map((n) => uid(n));
      list = list.filter((i) => subs.every((s) => i.tags.some((t) => t.toLowerCase() === s)));
    } else {
      list = raw.items.filter((i) => allowed(i, query.tags));
    }
    list = list.filter((i) => matches({ ...i, orientation: orientation(i.width, i.height) }, query));
    if (!handOrder) list = ordered(list, sort);
    return page(list.map((i) => item(raw, i)), params.cursor, params.limit ?? Number(local()["collection.page_size"]));
  },
  getItem: itemById,
  async untagged(cursor?: string | null): Promise<ItemPage> {
    const raw = await data();
    return page(raw.items.filter((i) => !i.tags.length && allowed(i)).map((i) => item(raw, i)), cursor, Number(local()["collection.page_size"]));
  },
  async onThisDay(): Promise<OnThisDayGroup[]> {
    const raw = await data();
    const today = new Date().toISOString().slice(0, 10);
    const years = new Map<number, Item[]>();
    for (const i of raw.items.filter((x) => x.added_at.slice(5, 10) === today.slice(5) && x.added_at.slice(0, 4) !== today.slice(0, 4) && allowed(x))) {
      const year = Number(i.added_at.slice(0, 4));
      years.set(year, [...(years.get(year) ?? []), item(raw, i)]);
    }
    return [...years].sort((a, b) => b[0] - a[0]).map(([year, items]) => ({ year, items }));
  },
  async recommendations(n: number): Promise<Item[]> {
    const raw = await data();
    const me = find(raw, n);
    const mine = new Set(me.tags.map((t) => t.toLowerCase()));
    const channel = (c: string, i: number) => parseInt(c.slice(i, i + 2), 16) || 0;
    const far = (c: string) => [1, 3, 5].reduce((sum, i) => sum + (channel(c, i) - channel(me.color, i)) ** 2, 0);
    const shared = (i: RawItem) => i.tags.filter((t) => mine.has(t.toLowerCase())).length;
    return raw.items.filter((i) => i.uid !== me.uid && allowed(i, [...mine])).sort((a, b) => shared(b) - shared(a) || far(a.color) - far(b.color))
      .slice(0, 12).map((i) => item(raw, i));
  },
  async upload(file: File, extra: { title?: string; tags?: string } = {}): Promise<UploadResult> {
    const made = await send<{ uid: string; new: boolean }>("items", fields({ file, title: extra.title, tags: extra.tags }));
    return { item: await itemById(id(made.uid)), created: made.new, near_duplicate_ids: [] };
  },
  async bulkImport(files: File[], meta: { tags?: string; boardId?: number } = {}): Promise<BulkImportResult> {
    const boardUid = meta.boardId !== undefined ? uid(meta.boardId) : undefined;
    const out: BulkImportResult = { created: [], duplicates: [], failed: [] };
    const made: { uid: string; new: boolean }[] = [];
    for (const file of files) {
      try {
        made.push(await send<{ uid: string; new: boolean }>("items", fields({ file, title: file.name.replace(/\.[^.]+$/, ""), tags: meta.tags, board: boardUid })));
      } catch (error) {
        out.failed.push({ filename: file.name, error: error instanceof Error ? error.message : String(error) });
      }
    }
    const raw = await data();
    for (const m of made) {
      const found = raw.items.find((i) => i.uid === m.uid);
      if (found) (m.new ? out.created : out.duplicates).push(item(raw, found));
    }
    return out;
  },
  async patchItem(n: number, body: Partial<Pick<Item, "title" | "description" | "source_url" | "variant_label">> & { tags?: string[] }): Promise<Item> {
    const clean = Object.fromEntries(Object.entries(body).map(([k, v]) => [k, v ?? ""]));
    await send(`items/${at(uid(n))}`, clean);
    return itemById(n);
  },
  async bulk(body: { item_ids: number[]; action: "tag" | "untag" | "add_to_board" | "remove_from_board" | "delete" | "restore"; tags?: string[]; board_id?: number }): Promise<{ affected: number }> {
    const list = body.item_ids.map(uid);
    const boardUid = body.board_id !== undefined ? uid(body.board_id) : "";
    if (body.action === "restore") for (const u of list) await send(`items/${at(u)}/restore`);
    else if (body.action === "remove_from_board") await send("boards/items", { uid: boardUid, remove: list });
    else {
      await send("bulk", {
        uids: list, add: body.action === "tag" ? body.tags : [], remove: body.action === "untag" ? body.tags : [],
        board: body.action === "add_to_board" ? boardUid : "", delete: body.action === "delete",
      });
    }
    return { affected: list.length };
  },

  // ---------------------------------------------------------------- versions and crops
  listVersions: versions,
  async addVersion(n: number, file: File, makeCanonical = false): Promise<VersionList> {
    const owner = find(await data(), n).uid;
    const made = await send<{ uid: string }>(`items/${at(owner)}/versions`, fields({ file }));
    if (makeCanonical) await send(`items/${at(owner)}/shown`, { version: made.uid });
    return versions(id(owner));
  },
  async setCanonical(n: number, versionId: number): Promise<VersionList> {
    const owner = find(await data(), n).uid;
    await send(`items/${at(owner)}/shown`, { version: uid(versionId) });
    return versions(id(owner));
  },
  async detachVersion(n: number): Promise<Item> {
    const owner = find(await data(), n).uid;
    const version = uid(n);
    await send(`items/${at(owner)}/versions/detach`, { version });
    return itemById(id(version));
  },
  async deleteItem(n: number): Promise<Item> {
    const before = await itemById(n);
    await send(`items/${at(uid(n))}/delete`);
    return { ...before, is_deleted: true };
  },
  async restoreItem(n: number): Promise<Item> {
    await send(`items/${at(uid(n))}/restore`);
    return itemById(n);
  },
  async crop(n: number, body: { x: number; y: number; w: number; h: number; target?: string | null; board_id?: number; output_width?: number; make_canonical?: boolean }): Promise<Item> {
    const raw = await data();
    const owner = find(raw, n);
    const shown = owner.versions.find((v) => v.uid === owner.shown) ?? owner;
    const box = [body.x / shown.width, body.y / shown.height, (body.x + body.w) / shown.width, (body.y + body.h) / shown.height].map((v) => Math.min(1, Math.max(0, v)));
    const made = await send<{ uid: string }>(`items/${at(owner.uid)}/crop`, {
      box, target: body.target ?? "version", board: body.board_id !== undefined ? uid(body.board_id) : "", width: body.output_width ?? 0,
      show: Boolean(body.make_canonical),
    });
    // An avatar, banner or cover is not a picture on any wall, so the source is handed back.
    id(made.uid);
    return itemById(id(body.target ? owner.uid : made.uid));
  },

  // ---------------------------------------------------------------- the bin
  async trash(cursor?: string | null): Promise<ItemPage> {
    const raw = await data();
    return page(raw.trash.map(binned), cursor, 60);
  },
  async purge(_force = false): Promise<{ purged: number }> {
    const raw = await data();
    for (const t of raw.trash) await send(`items/${at(t.uid)}/delete`, { forever: true });
    return { purged: raw.trash.length };
  },
  async purgeItem(n: number): Promise<void> {
    await send(`items/${at(uid(n))}/delete`, { forever: true });
  },

  // ---------------------------------------------------------------- boards
  async listBoards(): Promise<Board[]> {
    const raw = await data();
    return raw.boards.filter((b) => !b.automatic).map((b) => board(raw, b));
  },
  async getBoard(n: number): Promise<Board> {
    const raw = await data();
    return board(raw, rawBoard(raw, n));
  },
  async createBoard(body: { name: string; description?: string | null; is_dynamic?: boolean; query_tags?: { tag_id: number; match_mode: "all" | "any" }[] }): Promise<Board> {
    const made = await send<{ uid: string }>("boards", {
      name: body.name, description: body.description ?? "", dynamic: Boolean(body.is_dynamic),
      query: (body.query_tags ?? []).map((q) => uid(q.tag_id)), match_mode: body.query_tags?.[0]?.match_mode ?? "any",
    });
    return api.getBoard(id(`board:${made.uid}`));
  },
  async patchBoard(n: number, body: { name?: string; description?: string | null; cover_item_id?: number; query_tags?: { tag_id: number; match_mode: "all" | "any" }[] }): Promise<Board> {
    const raw = await data();
    const change: Record<string, unknown> = { uid: rawBoard(raw, n).uid };
    if (body.name !== undefined) change.name = body.name;
    if (body.description !== undefined) change.description = body.description ?? "";
    if (body.cover_item_id !== undefined) change.cover = uid(body.cover_item_id);
    if (body.query_tags) {
      change.query = body.query_tags.map((q) => tag(raw, uid(q.tag_id)).name);
      change.match_mode = body.query_tags[0]?.match_mode ?? "any";
    }
    await send("boards/change", change);
    return api.getBoard(n);
  },
  async deleteBoard(n: number): Promise<void> {
    await send("boards/delete", { uid: uid(n) });
  },
  async setBoardItems(n: number, itemIds: number[]): Promise<Board> {
    await send("boards/items", { uid: uid(n), order: itemIds.map(uid) });
    return api.getBoard(n);
  },
  async setSubboardTag(boardId: number, tag_: number, isActive: boolean): Promise<Board> {
    const raw = await data();
    const b = rawBoard(raw, boardId);
    const name = tag(raw, uid(tag_)).name;
    const others = b.sub_tags.filter((t) => t.toLowerCase() !== name.toLowerCase());
    await send("boards/change", { uid: b.uid, sub_tags: isActive ? [...others, name] : others });
    return api.getBoard(boardId);
  },
  async boardTags(n: number): Promise<Tag[]> {
    const raw = await data();
    const names = new Set(boardItems(raw, rawBoard(raw, n)).flatMap((i) => i.tags));
    return [...names].sort((a, b) => a.localeCompare(b)).map((t) => tag(raw, t));
  },
  async boardCitation(n: number): Promise<CitationExport> {
    const raw = await data();
    const entries = boardItems(raw, rawBoard(raw, n)).map((i) => ({ item_id: id(i.uid), title: i.title || null, artist: null, creation_date: i.added_at.slice(0, 10), source: i.source_url || null }));
    return { entries, text: "" };
  },

  // ---------------------------------------------------------------- tags
  async listTags(): Promise<Tag[]> {
    const raw = await data();
    return raw.keywords.map((k) => tag(raw, k.name));
  },
  async suggestTags(q: string, limit = 12): Promise<TagSuggestion[]> {
    const raw = await data();
    const count = usage(raw);
    const wanted = q.trim().toLowerCase();
    return raw.keywords.filter((k) => k.name.toLowerCase().includes(wanted)).map((k) => ({ ...tag(raw, k.name), usage_count: count.get(k.name.toLowerCase()) ?? 0 }))
      .sort((a, b) => Number(b.name.toLowerCase().startsWith(wanted)) - Number(a.name.toLowerCase().startsWith(wanted)) || b.usage_count - a.usage_count).slice(0, limit);
  },
  async createTag(name: string, color?: string, categoryId?: number, linkUrl?: string): Promise<Tag> {
    const raw = await data();
    await send("keywords", { keyword: name, color, category: categoryId ? category(raw, uid(categoryId))?.name : undefined, link_url: linkUrl });
    return tag(await data(), name);
  },
  async patchTag(n: number, body: { name?: string; color?: string; category_id?: number; clear_category?: boolean; link_url?: string; nsfw?: boolean; icon?: string | null }): Promise<Tag> {
    const raw = await data();
    const name = tag(raw, uid(n)).name;
    const change: Record<string, unknown> = { keyword: name };
    if (body.name !== undefined) change.name = body.name;
    if (body.color !== undefined) change.color = body.color;
    if (body.clear_category) change.category = "";
    else if (body.category_id !== undefined) change.category = category(raw, uid(body.category_id))?.name ?? "";
    if (body.link_url !== undefined) change.link_url = body.link_url;
    if (body.nsfw !== undefined) change.sensitive = body.nsfw;
    if (body.icon !== undefined) change.icon = body.icon ?? "";
    await send("keywords", change);
    return tag(await data(), body.name ?? name);
  },
  async deleteTag(n: number): Promise<void> {
    await send("keywords/delete", { keyword: tag(await data(), uid(n)).name });
  },
  async tagGraph(): Promise<TagGraph> {
    const raw = await data();
    const count = usage(raw);
    const nodes: GraphNode[] = raw.keywords.map((k) => ({ ...tag(raw, k.name), usage_count: count.get(k.name.toLowerCase()) ?? 0 }));
    const weights = new Map<string, number>();
    for (const i of raw.items.filter((x) => allowed(x))) {
      const ids = i.tags.map(tagId).sort((a, b) => a - b);
      for (let a = 0; a < ids.length; a++) for (let b = a + 1; b < ids.length; b++) weights.set(`${ids[a]} ${ids[b]}`, (weights.get(`${ids[a]} ${ids[b]}`) ?? 0) + 1);
    }
    const kind = new Map(nodes.map((node) => [node.id, node.category?.id]));
    // A rule hides the direct line between two categories, which a third one already joins.
    const hidden = raw.rules.map((r) => [catId(r.from_category), catId(r.to_category)]);
    const edges = [...weights].map(([key, weight]) => {
      const [source, target] = key.split(" ").map(Number);
      return { source, target, weight };
    }).filter((e) => !hidden.some(([a, b]) => (kind.get(e.source) === a && kind.get(e.target) === b) || (kind.get(e.source) === b && kind.get(e.target) === a)));
    return { nodes, edges };
  },
  async unusedTags(): Promise<Tag[]> {
    const raw = await data();
    const count = usage(raw);
    return raw.keywords.filter((k) => !count.get(k.name.toLowerCase())).map((k) => tag(raw, k.name));
  },
  async mergeTag(n: number, intoTagId: number): Promise<TagMergeResult> {
    const raw = await data();
    const from = tag(raw, uid(n)).name;
    const moved = usage(raw).get(from.toLowerCase()) ?? 0;
    await send("keywords/merge", { keyword: from, into: tag(raw, uid(intoTagId)).name });
    return { merged_tag_id: n, into_tag_id: intoTagId, items_reassigned: moved };
  },
  async linkTag(n: number, tagName: string): Promise<TagLinkResult> {
    const raw = await data();
    const from = tag(raw, uid(n)).name.toLowerCase();
    const list = raw.items.filter((i) => i.tags.some((t) => t.toLowerCase() === from)).map((i) => i.uid);
    if (list.length) await send("bulk", { uids: list, add: [tagName] });
    const linked = tag(await data(), tagName);
    return { tag_id: n, linked_tag_id: linked.id, linked_tag: linked, items_tagged: list.length };
  },
  async clearTagColors(): Promise<TagClearColorsResult> {
    const raw = await data();
    const coloured = raw.keywords.filter((k) => k.color);
    for (const k of coloured) await send("keywords", { keyword: k.name, color: "" });
    return { cleared: coloured.length };
  },

  // ---------------------------------------------------------------- categories and graph rules
  async listTagCategories(): Promise<TagCategory[]> {
    const raw = await data();
    return raw.categories.map((c) => category(raw, c.name)!);
  },
  async createTagCategory(name: string, color: string, linksEnabled = false, icon?: string | null): Promise<TagCategory> {
    await send("categories", { category: name, color, links_enabled: linksEnabled, icon: icon ?? "" });
    return category(await data(), name)!;
  },
  async patchTagCategory(n: number, body: { name?: string; color?: string; links_enabled?: boolean; icon?: string | null }): Promise<TagCategory> {
    const name = category(await data(), uid(n))!.name;
    await send("categories", { category: name, ...body, ...(body.icon === null ? { icon: "" } : {}) });
    return category(await data(), body.name ?? name)!;
  },
  async deleteTagCategory(n: number): Promise<void> {
    await send("categories/delete", { category: category(await data(), uid(n))!.name });
  },
  async listGraphRules(): Promise<TagGraphRule[]> {
    const raw = await data();
    return raw.rules.map((r) => rule(raw, r));
  },
  async createGraphRule(from: number, to: number, via: number, name?: string): Promise<TagGraphRule> {
    const raw = await data();
    const made = await send<{ uid: string }>("rules", {
      name: name ?? "", from_category: category(raw, uid(from))!.name, to_category: category(raw, uid(to))!.name, via_category: category(raw, uid(via))!.name,
    });
    const after = await data();
    return rule(after, after.rules.find((r) => r.uid === made.uid)!);
  },
  async patchGraphRule(n: number, body: { name?: string; from_category_id?: number; to_category_id?: number; via_category_id?: number }): Promise<TagGraphRule> {
    const old = (await api.listGraphRules()).find((r) => r.id === n)!;
    const made = await api.createGraphRule(body.from_category_id ?? old.from_category.id, body.to_category_id ?? old.to_category.id, body.via_category_id ?? old.via_category.id, body.name ?? old.name);
    await api.deleteGraphRule(n);
    return made;
  },
  async deleteGraphRule(n: number): Promise<void> {
    await send(`rules/${at(uid(n))}/delete`);
  },

  // ---------------------------------------------------------------- links
  async listLinks(): Promise<Link[]> {
    const raw = await data();
    return raw.links.map((l) => { id(`link:${l.uid}`); return link(raw, l); })
      .filter((l) => local()["collection.nsfw_mode"] === /nsfw/i.test(l.group_name ?? ""));
  },
  async createLink(body: { title: string; url: string; icon?: string | null; group_name?: string | null }): Promise<Link> {
    const made = await send<{ uid: string }>("links", { ...body, icon: body.icon ?? "", group_name: body.group_name ?? "" });
    const raw = await data();
    return link(raw, raw.links.find((l) => l.uid === made.uid)!);
  },
  async patchLink(n: number, body: { title?: string; url?: string; icon?: string | null; group_name?: string | null }): Promise<Link> {
    const key = uid(n);
    await send("links", { uid: key, ...Object.fromEntries(Object.entries(body).map(([k, v]) => [k, v ?? ""])) });
    const raw = await data();
    return link(raw, raw.links.find((l) => l.uid === key)!);
  },
  async deleteLink(n: number): Promise<void> {
    await send(`links/${at(uid(n))}/delete`);
  },
  async setLinkCover(n: number, file: File): Promise<Link> {
    const key = uid(n);
    await send(`links/${at(key)}/cover`, fields({ file }));
    const raw = await data();
    return link(raw, raw.links.find((l) => l.uid === key)!);
  },

  // ---------------------------------------------------------------- settings: the profile is Curodav's, the rest is this browser's
  async getSettings(): Promise<Settings> {
    const raw = await data();
    const p = raw.profile;
    const picture = (key?: string) => (key ? imageUrl(key, "", 1600) : null);
    return {
      ...local(), "profile.display_name": p.display_name || "Pineart", "profile.description": p.description || "",
      "profile.avatar_item_id": p.avatar ? id(p.avatar) : null, "profile.banner_item_id": p.banner ? id(p.banner) : null,
      "profile.avatar_url": picture(p.avatar), "profile.banner_url": picture(p.banner),
    } as unknown as Settings;
  },
  async putSettings(values: Partial<Record<keyof Settings, unknown>>): Promise<Settings> {
    const profile: Record<string, unknown> = {};
    const mine: Record<string, unknown> = { ...local() };
    for (const [key, value] of Object.entries(values)) {
      if (key === "profile.display_name") profile.display_name = value;
      else if (key === "profile.description") profile.description = value ?? "";
      else if (key === "profile.avatar_item_id") profile.avatar = value ? uid(value as number) : "";
      else if (key === "profile.banner_item_id") profile.banner = value ? uid(value as number) : "";
      else mine[key] = value;
    }
    localStorage.setItem(LOCAL, JSON.stringify(mine));
    if (Object.keys(profile).length) await send("profile", profile);
    return api.getSettings();
  },

  async nearDuplicates(): Promise<NearDuplicatePair[]> {
    const found = await request<{ pairs: [string, string][] }>("near-duplicates");
    const raw = await data();
    const by = new Map(raw.items.map((i) => [i.uid, i]));
    return found.pairs.filter(([a, b]) => by.has(a) && by.has(b)).map(([a, b]) => ({ a: item(raw, by.get(a)!), b: item(raw, by.get(b)!), distance: 0 }));
  },
};

function usage(raw: Raw): Map<string, number> {
  const count = new Map<string, number>();
  for (const i of raw.items) for (const t of i.tags) count.set(t.toLowerCase(), (count.get(t.toLowerCase()) ?? 0) + 1);
  return count;
}

export type { ImportResult };
