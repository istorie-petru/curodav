/* Built from tools/pineart-web (Pineart's screens, MIT: LICENSE.pineart). Do not edit. */
"use strict";
(() => {
  // src/search.ts
  var TOKEN = /(-)?(tag|color|orientation|is):(!)?("[^"]+"|\S+)/gi;
  var HUES = {
    red: [345, 10],
    orange: [10, 45],
    gold: [45, 68],
    yellow: [45, 68],
    green: [68, 165],
    teal: [165, 200],
    blue: [200, 260],
    purple: [260, 300],
    pink: [300, 345]
  };
  var GREYS = { black: [0, 0.25], grey: [0.25, 0.75], gray: [0.25, 0.75], white: [0.75, 1.01] };
  var OPPOSITE = { untagged: "tagged", tagged: "untagged", titled: "untitled", untitled: "titled" };
  function parse(query) {
    const q = { tags: [], colors: [], orientations: [], noTags: [], noColors: [], noOrientations: [], flags: /* @__PURE__ */ new Set(), words: [] };
    const rest = query.replace(TOKEN, (_all, minus, key, bang, raw) => {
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
  function hsv(hex) {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
    const max = Math.max(r, g, b);
    const d = max - Math.min(r, g, b);
    let hue = 0;
    if (d) hue = max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    return [hue * 60, max ? d / max : 0, max];
  }
  function sameColor(have, want) {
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
  function matches(item2, q) {
    const tags = item2.tags.map((t) => t.toLowerCase());
    const has = (wanted) => tags.some((t) => t === wanted || t.replace(/[^\p{L}\p{N}]+/gu, "-") === wanted);
    if (!q.tags.every(has) || q.noTags.some(has)) return false;
    if (q.colors.length && !q.colors.some((c) => sameColor(item2.color, c))) return false;
    if (q.noColors.some((c) => sameColor(item2.color, c))) return false;
    if (q.orientations.length && !q.orientations.includes(item2.orientation)) return false;
    if (q.noOrientations.includes(item2.orientation)) return false;
    if (q.flags.has("untagged") && tags.length || q.flags.has("tagged") && !tags.length) return false;
    if (q.flags.has("titled") && !item2.title || q.flags.has("untitled") && item2.title) return false;
    const words = `${item2.title} ${item2.description} ${tags.join(" ")}`.toLowerCase().split(/[^\p{L}\p{N}]+/u);
    return q.words.every((w) => words.some((have) => have.startsWith(w)));
  }

  // src/api.ts
  var ApiError = class extends Error {
    constructor(message, status, fieldErrors = []) {
      super(message);
      this.message = message;
      this.status = status;
      this.fieldErrors = fieldErrors;
      this.name = "ApiError";
    }
  };
  var onConnectivityChange = null;
  function setConnectivityHandler(handler) {
    onConnectivityChange = handler;
  }
  async function request(path, init) {
    let response;
    try {
      response = await fetch(`/pineart/${path}`, { credentials: "same-origin", cache: "no-store", ...init });
    } catch {
      onConnectivityChange?.(false);
      throw new ApiError("Could not reach the server. Check your connection.", 0);
    }
    onConnectivityChange?.(true);
    if (response.status === 401 || response.redirected && response.url.includes("/login")) {
      window.location.reload();
      throw new ApiError("Please sign in again.", 401);
    }
    if (!response.ok) {
      let detail = `${response.status} ${response.statusText}`;
      try {
        const body = await response.json();
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
      }
      throw new ApiError(detail, response.status);
    }
    return await response.json();
  }
  var uids = /* @__PURE__ */ new Map();
  function id(key) {
    let hash = 2166136261;
    for (let i = 0; i < key.length; i++) hash = Math.imul(hash ^ key.charCodeAt(i), 16777619);
    const n = hash >>> 0 || 1;
    uids.set(n, key);
    return n;
  }
  function uid(n) {
    const found = uids.get(n);
    if (!found) throw new ApiError("That is no longer here.", 404);
    return found.replace(/^(tag|cat|board|link|rule):/, "");
  }
  var tagId = (name) => id(`tag:${name.toLowerCase()}`);
  var catId = (name) => id(`cat:${name.toLowerCase()}`);
  var cache = null;
  var nsfwTags = /* @__PURE__ */ new Set();
  function data() {
    if (!cache) {
      cache = request("data").then((raw) => {
        nsfwTags = new Set(raw.keywords.filter((k) => k.sensitive).map((k) => k.name.toLowerCase()));
        raw.items.forEach((i) => {
          id(i.uid);
          i.versions.forEach((v) => id(v.uid));
        });
        raw.boards.forEach((b) => id(`board:${b.uid}`));
        raw.keywords.forEach((k) => tagId(k.name));
        raw.categories.forEach((c) => catId(c.name));
        return raw;
      });
      cache.catch(() => {
        cache = null;
      });
    }
    return cache;
  }
  function forget() {
    cache = null;
  }
  async function send(path, body = {}) {
    const init = body instanceof FormData ? { method: "POST", body } : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    try {
      return await request(path, init);
    } finally {
      forget();
    }
  }
  var at = (value) => encodeURIComponent(value);
  var LOCAL = "pineart.settings";
  var DEFAULTS = {
    "appearance.theme": "system",
    "appearance.palette": "",
    "appearance.accent_color": "",
    "collection.page_size": 40,
    "collection.default_sort": "added_at",
    "collection.infinite_scroll": true,
    "collection.nsfw_mode": false,
    "tagGraph.charge_strength": -420,
    "tagGraph.link_distance": 110,
    "tagGraph.link_strength": 0.2,
    "tagGraph.center_strength": 0.1,
    "tagGraph.show_categories": false
  };
  function local() {
    try {
      return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(LOCAL) ?? "{}") };
    } catch {
      return { ...DEFAULTS };
    }
  }
  var imageUrl = (key, version = "", size = 0) => `/pineart/image/${at(key)}?size=${size}&v=${version}`;
  function category(raw, name) {
    const i = raw.categories.findIndex((c2) => c2.name.toLowerCase() === name.toLowerCase());
    if (i < 0) return null;
    const c = raw.categories[i];
    return { id: catId(c.name), name: c.name, slug: c.name, color: c.color || "#8d8d8d", position: i, links_enabled: c.links_enabled, icon: c.icon || null };
  }
  function tag(raw, name) {
    const k = raw.keywords.find((x) => x.name.toLowerCase() === name.toLowerCase());
    return {
      id: tagId(k?.name ?? name),
      name: k?.name ?? name,
      slug: (k?.name ?? name).toLowerCase(),
      color: k?.color || null,
      category: k?.category ? category(raw, k.category) : null,
      link_url: k?.link_url || null,
      nsfw: Boolean(k?.sensitive),
      icon: k?.icon || null
    };
  }
  var orientation = (w, h) => w === h ? "square" : w > h ? "landscape" : "portrait";
  function item(raw, r) {
    return {
      id: id(r.uid),
      hash: r.version,
      phash: null,
      title: r.title || null,
      description: r.description || null,
      width: r.width,
      height: r.height,
      filesize: r.filesize,
      mime_type: "image/*",
      source_url: r.source_url || null,
      dominant_color: r.color || null,
      orientation: orientation(r.width, r.height),
      parent_item_id: null,
      derivative_target: null,
      variant_label: null,
      version_of_id: null,
      canonical_version_id: r.shown !== r.uid ? id(r.shown) : null,
      displayed_item_id: id(r.shown),
      is_deleted: false,
      deleted_at: null,
      added_at: r.added_at,
      updated_at: r.added_at,
      tags: r.tags.map((t) => tag(raw, t)),
      urls: { thumb: imageUrl(r.uid, r.version, 480), display: imageUrl(r.uid, r.version, 1600), download: imageUrl(r.uid, r.version) }
    };
  }
  function binned(r) {
    return {
      id: id(r.uid),
      hash: r.version,
      phash: null,
      title: r.title || null,
      description: null,
      width: r.width,
      height: r.height,
      filesize: 0,
      mime_type: "image/*",
      source_url: null,
      dominant_color: r.color || null,
      orientation: orientation(r.width, r.height),
      parent_item_id: null,
      derivative_target: null,
      variant_label: null,
      version_of_id: null,
      canonical_version_id: null,
      displayed_item_id: null,
      is_deleted: true,
      deleted_at: r.deleted_at,
      added_at: r.deleted_at,
      updated_at: r.deleted_at,
      tags: [],
      urls: { thumb: imageUrl(r.uid, r.version, 480), display: imageUrl(r.uid, r.version, 1600), download: imageUrl(r.uid, r.version) }
    };
  }
  function allowed(r, named = []) {
    const sensitive = r.tags.map((t) => t.toLowerCase()).filter((t) => nsfwTags.has(t));
    if (sensitive.some((t) => named.includes(t))) return true;
    return local()["collection.nsfw_mode"] ? sensitive.length > 0 : sensitive.length === 0;
  }
  function find(raw, n) {
    const key = uid(n);
    const found = raw.items.find((i) => i.uid === key) ?? raw.items.find((i) => i.versions.some((v) => v.uid === key));
    if (!found) throw new ApiError("That picture is no longer here.", 404);
    return found;
  }
  function rawBoard(raw, n) {
    const key = uid(n);
    const found = raw.boards.find((b) => b.uid === key && !b.automatic);
    if (!found) throw new ApiError("That board is no longer here.", 404);
    return found;
  }
  function boardItems(raw, b) {
    const byUid = new Map(raw.items.map((i) => [i.uid, i]));
    return b.items.map((u) => byUid.get(u)).filter((i) => Boolean(i) && allowed(i));
  }
  function board(raw, b) {
    const shown = boardItems(raw, b);
    const cover = shown.find((i) => i.uid === b.cover) ?? (b.cover && !raw.items.some((i) => i.uid === b.cover) ? null : shown[0]);
    return {
      id: id(`board:${b.uid}`),
      name: b.name,
      slug: b.name.toLowerCase(),
      description: b.description || null,
      cover_item_id: b.cover ? id(b.cover) : null,
      cover_url: cover ? imageUrl(cover.uid, cover.version, 480) : cover === null ? imageUrl(b.cover, "", 480) : null,
      is_dynamic: !b.by_hand,
      created_at: "",
      position: raw.boards.indexOf(b),
      item_count: shown.length,
      query_tags: b.query.map((t) => tag(raw, t)),
      match_mode: b.match_mode,
      subboard_tags: b.sub_tags.map((t) => tag(raw, t))
    };
  }
  function link(raw, l) {
    return {
      id: id(`link:${l.uid}`),
      title: l.title,
      url: l.url,
      description: l.description || null,
      group_name: l.group_name || null,
      icon: l.icon || null,
      position: raw.links.indexOf(l),
      cover_item_id: l.cover ? id(l.cover) : null,
      cover_url: l.cover ? imageUrl(l.cover, "", 480) : null
    };
  }
  function rule(raw, r) {
    return { id: id(`rule:${r.uid}`), name: r.name, from_category: category(raw, r.from_category), to_category: category(raw, r.to_category), via_category: category(raw, r.via_category) };
  }
  var seed = 1;
  function ordered(list, sort) {
    const out = list.slice();
    if (sort === "random") {
      const rank = (i) => Math.imul(id(i.uid) ^ seed, 2654435761) >>> 0;
      return out.sort((a, b) => rank(a) - rank(b));
    }
    if (sort === "dimensions") return out.sort((a, b) => b.width * b.height - a.width * a.height);
    if (sort === "filesize") return out.sort((a, b) => b.filesize - a.filesize);
    if (sort === "title") return out.sort((a, b) => a.title.localeCompare(b.title));
    return out.sort((a, b) => b.added_at.localeCompare(a.added_at));
  }
  function page(items, cursor, limit) {
    const from = Number(cursor ?? 0);
    return { items: items.slice(from, from + limit), next_cursor: from + limit < items.length ? String(from + limit) : null, total: items.length };
  }
  async function itemById(n) {
    const raw = await data();
    const key = uid(n);
    const owner = find(raw, n);
    if (owner.uid === key) return item(raw, owner);
    return versionItem(raw, owner, owner.versions.find((v) => v.uid === key));
  }
  function versionItem(raw, owner, v) {
    return {
      ...item(raw, owner),
      id: id(v.uid),
      width: v.width,
      height: v.height,
      filesize: v.filesize,
      variant_label: v.label || null,
      version_of_id: v.uid === owner.uid ? null : id(owner.uid),
      orientation: orientation(v.width, v.height),
      // `shown` follows the chosen version; the original's own file is asked for by version so each keeps its own picture.
      urls: { thumb: `${imageUrl(v.uid, v.version)}&own=1`, display: `${imageUrl(v.uid, v.version)}&own=1`, download: `${imageUrl(v.uid, v.version)}&own=1` }
    };
  }
  async function versions(n) {
    const raw = await data();
    const owner = find(raw, n);
    const list = owner.versions.length ? owner.versions : [{ uid: owner.uid, width: owner.width, height: owner.height, filesize: owner.filesize, label: "", version: owner.version }];
    return { artwork_id: id(owner.uid), canonical_id: id(owner.shown), versions: list.map((v) => versionItem(raw, owner, v)) };
  }
  function fields(values) {
    const form = new FormData();
    for (const [key, value] of Object.entries(values)) {
      if (value !== void 0 && value !== null) form.append(key, value);
    }
    return form;
  }
  var api = {
    health: () => request("health"),
    // ---------------------------------------------------------------- pictures
    async listItems(params = {}) {
      const raw = await data();
      const sort = params.random ? "random" : params.sort ?? local()["collection.default_sort"];
      if (sort === "random" && !params.cursor) seed = Math.random() * 4294967295 >>> 0;
      const query = parse(params.q ?? "");
      let list;
      let handOrder = false;
      if (params.board !== void 0) {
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
    async untagged(cursor) {
      const raw = await data();
      return page(raw.items.filter((i) => !i.tags.length && allowed(i)).map((i) => item(raw, i)), cursor, Number(local()["collection.page_size"]));
    },
    async onThisDay() {
      const raw = await data();
      const today = (/* @__PURE__ */ new Date()).toISOString().slice(0, 10);
      const years = /* @__PURE__ */ new Map();
      for (const i of raw.items.filter((x) => x.added_at.slice(5, 10) === today.slice(5) && x.added_at.slice(0, 4) !== today.slice(0, 4) && allowed(x))) {
        const year = Number(i.added_at.slice(0, 4));
        years.set(year, [...years.get(year) ?? [], item(raw, i)]);
      }
      return [...years].sort((a, b) => b[0] - a[0]).map(([year, items]) => ({ year, items }));
    },
    async recommendations(n) {
      const raw = await data();
      const me = find(raw, n);
      const mine = new Set(me.tags.map((t) => t.toLowerCase()));
      const channel = (c, i) => parseInt(c.slice(i, i + 2), 16) || 0;
      const far = (c) => [1, 3, 5].reduce((sum, i) => sum + (channel(c, i) - channel(me.color, i)) ** 2, 0);
      const shared = (i) => i.tags.filter((t) => mine.has(t.toLowerCase())).length;
      return raw.items.filter((i) => i.uid !== me.uid && allowed(i, [...mine])).sort((a, b) => shared(b) - shared(a) || far(a.color) - far(b.color)).slice(0, 12).map((i) => item(raw, i));
    },
    async upload(file, extra = {}) {
      const made = await send("items", fields({ file, title: extra.title, tags: extra.tags }));
      return { item: await itemById(id(made.uid)), created: made.new, near_duplicate_ids: [] };
    },
    async bulkImport(files, meta = {}) {
      const boardUid = meta.boardId !== void 0 ? uid(meta.boardId) : void 0;
      const out = { created: [], duplicates: [], failed: [] };
      const made = [];
      for (const file of files) {
        try {
          made.push(await send("items", fields({ file, title: file.name.replace(/\.[^.]+$/, ""), tags: meta.tags, board: boardUid })));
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
    async patchItem(n, body) {
      const clean = Object.fromEntries(Object.entries(body).map(([k, v]) => [k, v ?? ""]));
      await send(`items/${at(uid(n))}`, clean);
      return itemById(n);
    },
    async bulk(body) {
      const list = body.item_ids.map(uid);
      const boardUid = body.board_id !== void 0 ? uid(body.board_id) : "";
      if (body.action === "restore") for (const u of list) await send(`items/${at(u)}/restore`);
      else if (body.action === "remove_from_board") await send("boards/items", { uid: boardUid, remove: list });
      else {
        await send("bulk", {
          uids: list,
          add: body.action === "tag" ? body.tags : [],
          remove: body.action === "untag" ? body.tags : [],
          board: body.action === "add_to_board" ? boardUid : "",
          delete: body.action === "delete"
        });
      }
      return { affected: list.length };
    },
    // ---------------------------------------------------------------- versions and crops
    listVersions: versions,
    async addVersion(n, file, makeCanonical = false) {
      const owner = find(await data(), n).uid;
      const made = await send(`items/${at(owner)}/versions`, fields({ file }));
      if (makeCanonical) await send(`items/${at(owner)}/shown`, { version: made.uid });
      return versions(id(owner));
    },
    async setCanonical(n, versionId) {
      const owner = find(await data(), n).uid;
      await send(`items/${at(owner)}/shown`, { version: uid(versionId) });
      return versions(id(owner));
    },
    async detachVersion(n) {
      const owner = find(await data(), n).uid;
      const version = uid(n);
      await send(`items/${at(owner)}/versions/detach`, { version });
      return itemById(id(version));
    },
    async deleteItem(n) {
      const before = await itemById(n);
      await send(`items/${at(uid(n))}/delete`);
      return { ...before, is_deleted: true };
    },
    async restoreItem(n) {
      await send(`items/${at(uid(n))}/restore`);
      return itemById(n);
    },
    async crop(n, body) {
      const raw = await data();
      const owner = find(raw, n);
      const shown = owner.versions.find((v) => v.uid === owner.shown) ?? owner;
      const box = [body.x / shown.width, body.y / shown.height, (body.x + body.w) / shown.width, (body.y + body.h) / shown.height].map((v) => Math.min(1, Math.max(0, v)));
      const made = await send(`items/${at(owner.uid)}/crop`, {
        box,
        target: body.target ?? "version",
        board: body.board_id !== void 0 ? uid(body.board_id) : "",
        width: body.output_width ?? 0,
        show: Boolean(body.make_canonical)
      });
      id(made.uid);
      return itemById(id(body.target ? owner.uid : made.uid));
    },
    // ---------------------------------------------------------------- the bin
    async trash(cursor) {
      const raw = await data();
      return page(raw.trash.map(binned), cursor, 60);
    },
    async purge(_force = false) {
      const raw = await data();
      for (const t of raw.trash) await send(`items/${at(t.uid)}/delete`, { forever: true });
      return { purged: raw.trash.length };
    },
    async purgeItem(n) {
      await send(`items/${at(uid(n))}/delete`, { forever: true });
    },
    // ---------------------------------------------------------------- boards
    async listBoards() {
      const raw = await data();
      return raw.boards.filter((b) => !b.automatic).map((b) => board(raw, b));
    },
    async getBoard(n) {
      const raw = await data();
      return board(raw, rawBoard(raw, n));
    },
    async createBoard(body) {
      const made = await send("boards", {
        name: body.name,
        description: body.description ?? "",
        dynamic: Boolean(body.is_dynamic),
        query: (body.query_tags ?? []).map((q) => uid(q.tag_id)),
        match_mode: body.query_tags?.[0]?.match_mode ?? "any"
      });
      return api.getBoard(id(`board:${made.uid}`));
    },
    async patchBoard(n, body) {
      const raw = await data();
      const change = { uid: rawBoard(raw, n).uid };
      if (body.name !== void 0) change.name = body.name;
      if (body.description !== void 0) change.description = body.description ?? "";
      if (body.cover_item_id !== void 0) change.cover = uid(body.cover_item_id);
      if (body.query_tags) {
        change.query = body.query_tags.map((q) => tag(raw, uid(q.tag_id)).name);
        change.match_mode = body.query_tags[0]?.match_mode ?? "any";
      }
      await send("boards/change", change);
      return api.getBoard(n);
    },
    async deleteBoard(n) {
      await send("boards/delete", { uid: uid(n) });
    },
    async setBoardItems(n, itemIds) {
      await send("boards/items", { uid: uid(n), order: itemIds.map(uid) });
      return api.getBoard(n);
    },
    async setSubboardTag(boardId, tag_, isActive) {
      const raw = await data();
      const b = rawBoard(raw, boardId);
      const name = tag(raw, uid(tag_)).name;
      const others = b.sub_tags.filter((t) => t.toLowerCase() !== name.toLowerCase());
      await send("boards/change", { uid: b.uid, sub_tags: isActive ? [...others, name] : others });
      return api.getBoard(boardId);
    },
    async boardTags(n) {
      const raw = await data();
      const names = new Set(boardItems(raw, rawBoard(raw, n)).flatMap((i) => i.tags));
      return [...names].sort((a, b) => a.localeCompare(b)).map((t) => tag(raw, t));
    },
    async boardCitation(n) {
      const raw = await data();
      const entries = boardItems(raw, rawBoard(raw, n)).map((i) => ({ item_id: id(i.uid), title: i.title || null, artist: null, creation_date: i.added_at.slice(0, 10), source: i.source_url || null }));
      return { entries, text: "" };
    },
    // ---------------------------------------------------------------- tags
    async listTags() {
      const raw = await data();
      return raw.keywords.map((k) => tag(raw, k.name));
    },
    async suggestTags(q, limit = 12) {
      const raw = await data();
      const count = usage(raw);
      const wanted = q.trim().toLowerCase();
      return raw.keywords.filter((k) => k.name.toLowerCase().includes(wanted)).map((k) => ({ ...tag(raw, k.name), usage_count: count.get(k.name.toLowerCase()) ?? 0 })).sort((a, b) => Number(b.name.toLowerCase().startsWith(wanted)) - Number(a.name.toLowerCase().startsWith(wanted)) || b.usage_count - a.usage_count).slice(0, limit);
    },
    async createTag(name, color, categoryId, linkUrl) {
      const raw = await data();
      await send("keywords", { keyword: name, color, category: categoryId ? category(raw, uid(categoryId))?.name : void 0, link_url: linkUrl });
      return tag(await data(), name);
    },
    async patchTag(n, body) {
      const raw = await data();
      const name = tag(raw, uid(n)).name;
      const change = { keyword: name };
      if (body.name !== void 0) change.name = body.name;
      if (body.color !== void 0) change.color = body.color;
      if (body.clear_category) change.category = "";
      else if (body.category_id !== void 0) change.category = category(raw, uid(body.category_id))?.name ?? "";
      if (body.link_url !== void 0) change.link_url = body.link_url;
      if (body.nsfw !== void 0) change.sensitive = body.nsfw;
      if (body.icon !== void 0) change.icon = body.icon ?? "";
      await send("keywords", change);
      return tag(await data(), body.name ?? name);
    },
    async deleteTag(n) {
      await send("keywords/delete", { keyword: tag(await data(), uid(n)).name });
    },
    async tagGraph() {
      const raw = await data();
      const count = usage(raw);
      const nodes = raw.keywords.map((k) => ({ ...tag(raw, k.name), usage_count: count.get(k.name.toLowerCase()) ?? 0 }));
      const weights = /* @__PURE__ */ new Map();
      for (const i of raw.items.filter((x) => allowed(x))) {
        const ids = i.tags.map(tagId).sort((a, b) => a - b);
        for (let a = 0; a < ids.length; a++) for (let b = a + 1; b < ids.length; b++) weights.set(`${ids[a]} ${ids[b]}`, (weights.get(`${ids[a]} ${ids[b]}`) ?? 0) + 1);
      }
      const kind = new Map(nodes.map((node) => [node.id, node.category?.id]));
      const hidden = raw.rules.map((r) => [catId(r.from_category), catId(r.to_category)]);
      const edges = [...weights].map(([key, weight]) => {
        const [source, target] = key.split(" ").map(Number);
        return { source, target, weight };
      }).filter((e) => !hidden.some(([a, b]) => kind.get(e.source) === a && kind.get(e.target) === b || kind.get(e.source) === b && kind.get(e.target) === a));
      return { nodes, edges };
    },
    async unusedTags() {
      const raw = await data();
      const count = usage(raw);
      return raw.keywords.filter((k) => !count.get(k.name.toLowerCase())).map((k) => tag(raw, k.name));
    },
    async mergeTag(n, intoTagId) {
      const raw = await data();
      const from = tag(raw, uid(n)).name;
      const moved = usage(raw).get(from.toLowerCase()) ?? 0;
      await send("keywords/merge", { keyword: from, into: tag(raw, uid(intoTagId)).name });
      return { merged_tag_id: n, into_tag_id: intoTagId, items_reassigned: moved };
    },
    async linkTag(n, tagName) {
      const raw = await data();
      const from = tag(raw, uid(n)).name.toLowerCase();
      const list = raw.items.filter((i) => i.tags.some((t) => t.toLowerCase() === from)).map((i) => i.uid);
      if (list.length) await send("bulk", { uids: list, add: [tagName] });
      const linked = tag(await data(), tagName);
      return { tag_id: n, linked_tag_id: linked.id, linked_tag: linked, items_tagged: list.length };
    },
    async clearTagColors() {
      const raw = await data();
      const coloured = raw.keywords.filter((k) => k.color);
      for (const k of coloured) await send("keywords", { keyword: k.name, color: "" });
      return { cleared: coloured.length };
    },
    // ---------------------------------------------------------------- categories and graph rules
    async listTagCategories() {
      const raw = await data();
      return raw.categories.map((c) => category(raw, c.name));
    },
    async createTagCategory(name, color, linksEnabled = false, icon2) {
      await send("categories", { category: name, color, links_enabled: linksEnabled, icon: icon2 ?? "" });
      return category(await data(), name);
    },
    async patchTagCategory(n, body) {
      const name = category(await data(), uid(n)).name;
      await send("categories", { category: name, ...body, ...body.icon === null ? { icon: "" } : {} });
      return category(await data(), body.name ?? name);
    },
    async deleteTagCategory(n) {
      await send("categories/delete", { category: category(await data(), uid(n)).name });
    },
    async listGraphRules() {
      const raw = await data();
      return raw.rules.map((r) => rule(raw, r));
    },
    async createGraphRule(from, to, via, name) {
      const raw = await data();
      const made = await send("rules", {
        name: name ?? "",
        from_category: category(raw, uid(from)).name,
        to_category: category(raw, uid(to)).name,
        via_category: category(raw, uid(via)).name
      });
      const after = await data();
      return rule(after, after.rules.find((r) => r.uid === made.uid));
    },
    async patchGraphRule(n, body) {
      const old = (await api.listGraphRules()).find((r) => r.id === n);
      const made = await api.createGraphRule(body.from_category_id ?? old.from_category.id, body.to_category_id ?? old.to_category.id, body.via_category_id ?? old.via_category.id, body.name ?? old.name);
      await api.deleteGraphRule(n);
      return made;
    },
    async deleteGraphRule(n) {
      await send(`rules/${at(uid(n))}/delete`);
    },
    // ---------------------------------------------------------------- links
    async listLinks() {
      const raw = await data();
      return raw.links.map((l) => {
        id(`link:${l.uid}`);
        return link(raw, l);
      }).filter((l) => local()["collection.nsfw_mode"] === /nsfw/i.test(l.group_name ?? ""));
    },
    async createLink(body) {
      const made = await send("links", { ...body, icon: body.icon ?? "", group_name: body.group_name ?? "" });
      const raw = await data();
      return link(raw, raw.links.find((l) => l.uid === made.uid));
    },
    async patchLink(n, body) {
      const key = uid(n);
      await send("links", { uid: key, ...Object.fromEntries(Object.entries(body).map(([k, v]) => [k, v ?? ""])) });
      const raw = await data();
      return link(raw, raw.links.find((l) => l.uid === key));
    },
    async deleteLink(n) {
      await send(`links/${at(uid(n))}/delete`);
    },
    async setLinkCover(n, file) {
      const key = uid(n);
      await send(`links/${at(key)}/cover`, fields({ file }));
      const raw = await data();
      return link(raw, raw.links.find((l) => l.uid === key));
    },
    // ---------------------------------------------------------------- settings: the profile is Curodav's, the rest is this browser's
    async getSettings() {
      const raw = await data();
      const p = raw.profile;
      const picture = (key) => key ? imageUrl(key, "", 1600) : null;
      return {
        ...local(),
        "profile.display_name": p.display_name || "Pineart",
        "profile.description": p.description || "",
        "profile.avatar_item_id": p.avatar ? id(p.avatar) : null,
        "profile.banner_item_id": p.banner ? id(p.banner) : null,
        "profile.avatar_url": picture(p.avatar),
        "profile.banner_url": picture(p.banner)
      };
    },
    async putSettings(values) {
      const profile = {};
      const mine = { ...local() };
      for (const [key, value] of Object.entries(values)) {
        if (key === "profile.display_name") profile.display_name = value;
        else if (key === "profile.description") profile.description = value ?? "";
        else if (key === "profile.avatar_item_id") profile.avatar = value ? uid(value) : "";
        else if (key === "profile.banner_item_id") profile.banner = value ? uid(value) : "";
        else mine[key] = value;
      }
      localStorage.setItem(LOCAL, JSON.stringify(mine));
      if (Object.keys(profile).length) await send("profile", profile);
      return api.getSettings();
    },
    async nearDuplicates() {
      const found = await request("near-duplicates");
      const raw = await data();
      const by = new Map(raw.items.map((i) => [i.uid, i]));
      return found.pairs.filter(([a, b]) => by.has(a) && by.has(b)).map(([a, b]) => ({ a: item(raw, by.get(a)), b: item(raw, by.get(b)), distance: 0 }));
    }
  };
  function usage(raw) {
    const count = /* @__PURE__ */ new Map();
    for (const i of raw.items) for (const t of i.tags) count.set(t.toLowerCase(), (count.get(t.toLowerCase()) ?? 0) + 1);
    return count;
  }

  // src/icons.ts
  var ICONS = {
    // Standard Feather `search` -- Curodav has no search/magnifying-glass icon
    // in its 188-icon set at all (confirmed by a full grep of every id); the
    // canonical Feather glyph fills the gap instead of a hand-authored one.
    search: '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    // Standard Feather `home` -- no Curodav equivalent (its own nav concepts
    // don't include a literal house glyph); added 2026-09-19 for the sidebar's
    // Feed item.
    home: '<path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
    // Standard Feather `compass` -- an alternative "Discover" glyph offered
    // alongside `search`/`globe` (2026-09-19: "other variants for this icon").
    compass: '<circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>',
    // = Curodav icon-settings
    settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    // Simplified from a 4-cell pinwheel to a 3-cell layout -- see module doc
    // comment.
    boards: '<path d="M4 6a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2l0 -12"/><path d="M12 4v16"/><path d="M12 12h8"/>',
    // = Curodav icon-calendar
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
    // = Curodav icon-shuffle
    shuffle: '<polyline points="16 3 21 3 21 8"/><line x1="4" y1="20" x2="21" y2="3"/><polyline points="21 16 21 21 16 21"/><line x1="15" y1="15" x2="21" y2="21"/><line x1="4" y1="4" x2="9" y2="9"/>',
    // = Curodav icon-download
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>',
    // = Curodav icon-upload
    upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>',
    // Standard Feather `crop` -- no Curodav equivalent.
    crop: '<path d="M6.13 1L6 16a2 2 0 0 0 2 2h15"/><path d="M1 6.13L16 6a2 2 0 0 1 2 2v15"/>',
    // Standard Feather `plus-square` -- no Curodav equivalent; matches this
    // icon's own "plus sign centered in a rectangle" concept exactly.
    addBoard: '<rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/>',
    // = Curodav icon-trash-2 (byte-identical geometry to icon-trash; picking
    // Curodav's newer/preferred one).
    trash: '<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/>',
    // Standard Feather `rotate-ccw` -- no Curodav equivalent (icon-repeat is
    // claimed by `refresh` below, and is a different concept anyway); this is
    // the universal undo glyph rather than an exact copy of the old "circular
    // arrow with a dot" shape.
    restore: '<path d="M1 4v6h6"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>',
    // = Curodav icon-x
    close: '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    // = Curodav icon-plus
    plus: '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    // = Curodav icon-sliders
    sliders: '<line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/>',
    // Kept from Tabler -- see module doc comment.
    drag: '<path d="M8 5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M8 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M8 19a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M14 5a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M14 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M14 19a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/>',
    // = Curodav icon-globe
    globe: '<circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    // = Curodav icon-image
    image: '<rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/>',
    // Custom composition -- Feather has no official palette glyph. Outer blob
    // stroked to match Feather's weight, three small filled accent dots (the
    // same fill-a-dot technique Feather itself uses in icons like
    // more-horizontal) standing in for the three colour spots.
    palette: '<path d="M12 22a10 10 0 1 1 0-20 8 8 0 0 1 8 8c0 2-1 3-3 3h-2a2 2 0 0 0 0 4c0 2.5-1.5 5-3 5z"/><circle cx="7.5" cy="10.5" r="1" fill="currentColor" stroke="none"/><circle cx="12" cy="7.5" r="1" fill="currentColor" stroke="none"/><circle cx="16.5" cy="10.5" r="1" fill="currentColor" stroke="none"/>',
    // = Curodav icon-star
    star: '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>',
    // = Curodav icon-bookmark
    bookmark: '<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    // = Curodav icon-external-link
    extlink: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
    // Standard Feather `link` -- no confirmed Curodav equivalent (unlike
    // extlink's "opens in a new tab" arrow, this is the plain chain-link glyph
    // used for the Links nav item, since the page is a list of links rather
    // than a single outbound jump).
    link: '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    // = Curodav icon-folder
    folder: '<path d="M4 4h5l2 3h9a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H4a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/>',
    // = Curodav icon-heart
    heart: '<path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/>',
    // = Curodav icon-layers
    layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    // = Curodav icon-camera
    camera: '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    // Kept hand-drawn, not Curodav's "more" -- see module doc comment
    // (orientation + fill-technique mismatch, not a safe swap).
    kebab: '<circle cx="12" cy="5" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/><circle cx="12" cy="19" r="1.6" fill="currentColor" stroke="none"/>',
    // = Curodav icon-edit-3 (closest structural match to this app's existing
    // open-pencil silhouette; icon-edit/icon-pencil are a different shape
    // family -- a document-box combo and a closed polygon, respectively).
    edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
    // = Curodav icon-tag
    tag: '<path d="M20.59 13.41 11 3.83A2 2 0 0 0 9.59 3H4a1 1 0 0 0-1 1v5.59a2 2 0 0 0 .59 1.41l9.58 9.59a2 2 0 0 0 2.83 0l4.59-4.59a2 2 0 0 0 0-2.83z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
    // = Curodav icon-crosshair (circle + 4 outside ticks, the same structural
    // idea as this app's old focus icon minus a filled center dot;
    // icon-target's concentric-ring bullseye is the wrong shape family).
    focus: '<circle cx="12" cy="12" r="10"/><line x1="22" y1="12" x2="18" y2="12"/><line x1="6" y1="12" x2="2" y2="12"/><line x1="12" y1="6" x2="12" y2="2"/><line x1="12" y1="22" x2="12" y2="18"/>',
    // = Curodav icon-merge (exact name match)
    merge: '<circle cx="18" cy="18" r="3"/><circle cx="6" cy="6" r="3"/><path d="M6 21V9a9 9 0 0 0 9 9"/>',
    // = Curodav icon-quote (exact name match)
    quote: '<path d="M9 7H5a1 1 0 0 0-1 1v4a1 1 0 0 0 1 1h2l-2 4"/><path d="M19 7h-4a1 1 0 0 0-1 1v4a1 1 0 0 0 1 1h2l-2 4"/>',
    // = Curodav icon-tool
    wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    // = Curodav icon-repeat
    refresh: '<polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/>',
    // Standard Feather `maximize` -- no Curodav equivalent; a 4-corner-bracket
    // frame glyph, an exact conceptual match for "scan/frame indicator".
    scan: '<path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>'
  };
  var DECORATIVE_ICON_KEYS = [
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
    "tag"
  ];
  function icon(name, small = false) {
    const body = ICONS[name] ?? ICONS.globe;
    return `<span class="micon${small ? " small" : ""}"><svg viewBox="0 0 24 24">${body}</svg></span>`;
  }

  // src/palette.ts
  var ACCENT_PRESETS = [
    { key: "blue", name: "Blue", hex: "#0070eb" },
    { key: "red", name: "Red", hex: "#e42735" },
    { key: "purple", name: "Purple", hex: "#7857ff" },
    { key: "green", name: "Green", hex: "#1b8849" },
    { key: "teal", name: "Teal", hex: "#0d8177" },
    { key: "orange", name: "Orange", hex: "#b95d18" },
    { key: "pink", name: "Pink", hex: "#d6336c" },
    { key: "indigo", name: "Indigo", hex: "#4c51bf" }
  ];
  var TAG_PALETTE = [
    "#6e6e73",
    // gray
    "#c2760f",
    // orange
    "#2a8a52",
    // green
    "#0071e3",
    // blue
    "#d44c47",
    // red
    "#8a5cb0",
    // purple
    "#a98600",
    // yellow
    "#976d57",
    // brown
    "#c14c8a",
    // pink
    "#6b8f00",
    // lime
    "#059c8f",
    // mint
    "#1a94a8",
    // teal
    "#0e93c4",
    // cyan
    "#4b49c8",
    // indigo
    "#c01f8f",
    // magenta
    "#475569"
    // slate
  ];

  // src/ui.ts
  function el(tag2, attrs = {}, html) {
    const node = document.createElement(tag2);
    for (const [key, value] of Object.entries(attrs)) {
      if (key === "class") node.className = value;
      else if (key === "style") node.style.cssText = value;
      else node.setAttribute(key, value);
    }
    if (html !== void 0) node.innerHTML = html;
    return node;
  }
  function qs(selector, root = document) {
    const found = root.querySelector(selector);
    if (!found) throw new Error(`Missing element: ${selector}`);
    return found;
  }
  function emptyStateMessage(text) {
    const message = el("p", { class: "empty-msg" });
    message.textContent = text;
    return message;
  }
  function toggleSwitch(checked, onChange2, ariaLabel) {
    const input = el("input", { type: "checkbox" });
    input.checked = checked;
    if (ariaLabel) input.setAttribute("aria-label", ariaLabel);
    if (onChange2) input.addEventListener("change", () => onChange2(input.checked));
    const element = el("label", { class: "switch" });
    element.append(input, el("span", { class: "slider" }));
    return { element, input };
  }
  function isTypingTarget(event) {
    const isField = (node) => {
      if (!node) return false;
      const tag2 = node.tagName;
      return tag2 === "INPUT" || tag2 === "TEXTAREA" || tag2 === "SELECT" || node.isContentEditable === true;
    };
    return isField(event.target) || isField(document.activeElement);
  }
  function installPasteTrimming() {
    document.addEventListener("paste", (event) => {
      const target = event.target;
      if (!target) return;
      const isField = target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable;
      if (!isField) return;
      const raw = event.clipboardData?.getData("text/plain");
      if (raw === void 0) return;
      const trimmed = raw.trim();
      if (trimmed === raw) return;
      event.preventDefault();
      if (!document.execCommand("insertText", false, trimmed)) {
        const field = target;
        const start = field.selectionStart ?? field.value.length;
        const end = field.selectionEnd ?? start;
        field.value = field.value.slice(0, start) + trimmed + field.value.slice(end);
        const caret = start + trimmed.length;
        field.setSelectionRange(caret, caret);
        field.dispatchEvent(new Event("input", { bubbles: true }));
      }
    });
  }
  function toast(message, kind = "info", action) {
    const stack = document.getElementById("toastStack");
    if (!stack) return;
    const node = el("div", { class: `toast${kind === "error" ? " error" : ""}` });
    node.textContent = message;
    if (action) {
      const button = el("button", { class: "toast-action", type: "button" });
      button.textContent = action.label;
      button.addEventListener("click", () => {
        node.remove();
        action.onClick();
      });
      node.append(button);
    }
    stack.appendChild(node);
    window.setTimeout(() => node.remove(), kind === "error" ? 6e3 : action ? 6e3 : 3e3);
  }
  var connectivityBanner = null;
  function setConnectivityBannerVisible(visible) {
    if (!connectivityBanner) {
      connectivityBanner = el("div", { class: "connectivity-banner", role: "status" });
      connectivityBanner.textContent = "Can't reach the server \u2014 checking your connection\u2026";
      document.body.append(connectivityBanner);
    }
    connectivityBanner.classList.toggle("visible", visible);
  }
  function renderErrorView(root, options) {
    const view = el("section", { class: "error-view" });
    view.innerHTML = icon("focus");
    const heading = el("h2");
    heading.textContent = options.title;
    const message = el("p");
    message.textContent = options.message;
    view.append(heading, message);
    if (options.action) {
      const button = el("button", { class: "btn btn-filled" });
      button.textContent = options.action.label;
      button.addEventListener("click", options.action.onClick);
      view.append(button);
    }
    root.replaceChildren(view);
  }
  function guard(fn) {
    return (...args) => {
      fn(...args).catch((error) => {
        toast(error instanceof Error ? error.message : String(error), "error");
      });
    };
  }
  function clearFieldErrors(container) {
    container.querySelectorAll(".has-error").forEach((node) => node.classList.remove("has-error"));
    container.querySelectorAll(".field-error").forEach((node) => node.remove());
  }
  function applyFieldErrors(container, error) {
    clearFieldErrors(container);
    const unmatched = [];
    let firstInvalid = null;
    for (const d of error.fieldErrors) {
      const fieldName = d.loc.length ? String(d.loc[d.loc.length - 1]) : null;
      const input = fieldName ? container.querySelector(`[name="${CSS.escape(fieldName)}"]`) : null;
      if (!input) {
        unmatched.push(fieldName ? `${fieldName}: ${d.msg}` : d.msg);
        continue;
      }
      input.classList.add("has-error");
      const hint = el("span", { class: "field-error" });
      hint.textContent = d.msg;
      input.insertAdjacentElement("afterend", hint);
      if (!firstInvalid) firstInvalid = input;
    }
    firstInvalid?.focus();
    return unmatched;
  }
  function guardForm(container, fn) {
    return () => {
      fn().catch((error) => {
        if (error instanceof ApiError && error.fieldErrors.length) {
          const unmatched = applyFieldErrors(container, error);
          if (unmatched.length) toast(unmatched.join("; "), "error");
          return;
        }
        toast(error instanceof Error ? error.message : String(error), "error");
      });
    };
  }
  function serialize() {
    let chain = Promise.resolve();
    return (fn) => {
      const run = chain.then(fn, fn);
      chain = run.then(
        () => void 0,
        () => void 0
      );
      return run;
    };
  }
  var modalIdSeq = 0;
  function openModal(options) {
    const backdrop = el("div", { class: "modal-backdrop active" });
    const modal = el("div", { class: "modal", role: "dialog", "aria-modal": "true" });
    if (options.maxWidth) modal.style.maxWidth = options.maxWidth;
    const closeBtn = el("button", { class: "close-btn", "aria-label": "Close" }, icon("close"));
    const sheetHandle = el("div", { class: "sheet-handle", "aria-hidden": "true" });
    const content = el("div", { class: "modal-content" });
    const body = el("div", { class: options.className ?? "simple-modal-body" });
    const footer = el("div", { class: "modal-footer" });
    let header;
    const titleId = `modal-title-${++modalIdSeq}`;
    if (options.title || options.customHeader) {
      header = el("div", { class: "modal-header" });
      if (options.title) {
        const h3 = el("h3");
        h3.textContent = options.title;
        h3.id = titleId;
        header.append(h3);
        modal.setAttribute("aria-labelledby", titleId);
      }
      content.append(header);
    }
    content.append(body, footer);
    modal.append(closeBtn, sheetHandle, content);
    backdrop.append(modal);
    document.body.append(backdrop);
    const titleObserver = new MutationObserver(() => {
      const heading = body.querySelector("h1, h2, h3");
      if (heading) {
        heading.id = titleId;
        modal.setAttribute("aria-labelledby", titleId);
        titleObserver.disconnect();
      }
    });
    if (!header) titleObserver.observe(body, { childList: true });
    closeBtn.focus();
    const previouslyFocused = document.activeElement;
    const close = () => {
      document.removeEventListener("keydown", onKey);
      titleObserver.disconnect();
      backdrop.remove();
      options.onClose?.();
      previouslyFocused?.focus?.();
    };
    const onKey = (event) => {
      if (event.key === "Escape") {
        close();
        return;
      }
      if (event.key === "Tab") {
        const focusable = Array.from(
          modal.querySelectorAll(
            'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        ).filter((node) => node.offsetParent !== null);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        const active = document.activeElement;
        if (event.shiftKey && active === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && active === last) {
          event.preventDefault();
          first.focus();
        } else if (!modal.contains(active)) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    let downOnBackdrop = false;
    backdrop.addEventListener("mousedown", (event) => {
      downOnBackdrop = event.target === backdrop;
    });
    closeBtn.addEventListener("click", close);
    backdrop.addEventListener("click", (event) => {
      if (event.target === backdrop && downOnBackdrop) close();
    });
    document.addEventListener("keydown", onKey);
    let dragPointerId = null;
    let dragStartY = 0;
    const isMobileSheet = () => window.matchMedia("(max-width: 640px)").matches;
    const resetDragState = () => {
      dragPointerId = null;
      modal.style.transition = "";
      modal.style.transform = "";
    };
    sheetHandle.addEventListener("pointerdown", (event) => {
      if (!isMobileSheet()) return;
      dragPointerId = event.pointerId;
      dragStartY = event.clientY;
      modal.style.transition = "none";
      sheetHandle.setPointerCapture(event.pointerId);
    });
    sheetHandle.addEventListener("pointermove", (event) => {
      if (dragPointerId !== event.pointerId) return;
      const delta = Math.max(0, event.clientY - dragStartY);
      modal.style.transform = `translateY(${delta}px)`;
    });
    const endDrag = (event) => {
      if (dragPointerId !== event.pointerId) return;
      const delta = Math.max(0, event.clientY - dragStartY);
      const dismissThreshold = modal.getBoundingClientRect().height * 0.25;
      modal.style.transition = "";
      if (delta > dismissThreshold) {
        modal.style.transform = "translateY(100%)";
        setTimeout(close, 180);
      } else {
        modal.style.transform = "";
      }
      dragPointerId = null;
    };
    sheetHandle.addEventListener("pointerup", endDrag);
    sheetHandle.addEventListener("pointercancel", (event) => {
      if (dragPointerId !== event.pointerId) return;
      resetDragState();
    });
    return { backdrop, content, header, body, footer, close };
  }
  function appendModalActions(modal, primary, secondary) {
    const cancel = el("button", { class: "btn btn-outlined", type: "button" });
    cancel.textContent = "Cancel";
    cancel.addEventListener("click", () => modal.close());
    modal.footer.append(cancel, el("div", { class: "spacer" }));
    if (secondary) modal.footer.append(secondary);
    modal.footer.append(primary);
    return cancel;
  }
  function appendModalCloseButton(modal, label = "Close") {
    const button = el("button", { class: "btn btn-outlined", type: "button" });
    button.textContent = label;
    button.addEventListener("click", () => modal.close());
    modal.footer.append(el("div", { class: "spacer" }), button);
    return button;
  }
  function confirmDialog(message, confirmLabel = "Confirm") {
    return new Promise((resolve) => {
      let settled = false;
      const modal = openModal({
        maxWidth: "400px",
        onClose: () => {
          if (!settled) resolve(false);
        }
      });
      const text = el("p", { class: "hint" });
      text.textContent = message;
      modal.body.append(text);
      const cancel = el("button", { class: "btn btn-outlined", type: "button" });
      cancel.textContent = "Cancel";
      const confirm = el("button", { class: "btn btn-error-tonal", type: "button" });
      confirm.textContent = confirmLabel;
      modal.footer.append(cancel, el("div", { class: "spacer" }), confirm);
      cancel.addEventListener("click", () => modal.close());
      confirm.addEventListener("click", () => {
        settled = true;
        resolve(true);
        modal.close();
      });
    });
  }
  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }
  function formatDate(iso) {
    return new Date(iso).toLocaleDateString(void 0, { year: "numeric", month: "short", day: "numeric" });
  }
  function hexToRgb(hex) {
    const clean = hex.replace("#", "");
    const full = clean.length === 3 ? clean.split("").map((c) => c + c).join("") : clean.padEnd(6, "0").slice(0, 6);
    const num = parseInt(full, 16);
    return [num >> 16 & 255, num >> 8 & 255, num & 255];
  }
  function srgbToLinear(channel) {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  }
  function readableTextColor(hex) {
    let clean = hex.trim();
    if (!/^#?[0-9a-f]{3}([0-9a-f]{3})?$/i.test(clean)) return "#fff";
    if (!clean.startsWith("#")) clean = `#${clean}`;
    const [r, g, b] = hexToRgb(clean);
    const linR = srgbToLinear(r);
    const linG = srgbToLinear(g);
    const linB = srgbToLinear(b);
    const luminance = 0.2126 * linR + 0.7152 * linG + 0.0722 * linB;
    const contrastWithWhite = 1.05 / (luminance + 0.05);
    const contrastWithBlack = (luminance + 0.05) / 0.05;
    return contrastWithWhite >= contrastWithBlack ? "#fff" : "#1a1a1a";
  }
  function tagColor(tag2) {
    return tag2.color || tag2.category?.color || TAG_PALETTE[tag2.id % TAG_PALETTE.length];
  }
  function tagIconKey(tag2) {
    return tag2?.icon || tag2?.category?.icon || null;
  }
  function appendTagLabel(container, tag2) {
    const key = tagIconKey(tag2);
    if (key) container.insertAdjacentHTML("beforeend", icon(key, true));
    container.append(document.createTextNode(tag2.name));
  }

  // src/components/actionMenu.ts
  var activeMenu = null;
  function closeActionMenu() {
    if (!activeMenu) return;
    const { panel, trigger, onClose } = activeMenu;
    panel.remove();
    trigger.setAttribute("aria-expanded", "false");
    activeMenu = null;
    onClose?.();
  }
  function buildPanel(options) {
    const panel = el("div", { class: "action-menu-panel", role: "menu" });
    if (options.ariaLabel) panel.setAttribute("aria-label", options.ariaLabel);
    if (options.renderContent) {
      options.renderContent(panel);
      return panel;
    }
    for (const section of options.sections ?? []) {
      const sectionEl = el("div", { class: "action-menu-section" });
      let iconRow = null;
      for (const item2 of section.items) {
        if (item2.dividerBefore) {
          sectionEl.append(el("div", { class: "action-menu-divider" }));
          iconRow = null;
        }
        const attrs = { class: "action-menu-item", role: "menuitem" };
        if (item2.danger) attrs.class += " danger";
        if (item2.selected) attrs.class += " selected";
        if (item2.href) attrs.href = item2.href;
        else attrs.type = "button";
        if (item2.icon && item2.iconRow) attrs.title = item2.label;
        const entry = el(item2.href ? "a" : "button", attrs);
        if (item2.icon) entry.insertAdjacentHTML("beforeend", icon(item2.icon, true));
        if (!(item2.icon && item2.iconRow)) entry.append(document.createTextNode(item2.label));
        entry.addEventListener("click", (event) => {
          if (!item2.href) event.preventDefault();
          closeActionMenu();
          options.onAction?.(item2.action);
        });
        if (item2.icon && item2.iconRow) {
          if (!iconRow) {
            iconRow = el("div", { class: "action-menu-icon-row" });
            sectionEl.append(iconRow);
          }
          iconRow.append(entry);
        } else {
          iconRow = null;
          sectionEl.append(entry);
        }
      }
      panel.append(sectionEl);
    }
    return panel;
  }
  function handleKeydown(event, panel, trigger) {
    const items = Array.from(panel.querySelectorAll(".action-menu-item"));
    const currentIndex = items.indexOf(document.activeElement);
    if (event.key === "Escape") {
      event.preventDefault();
      closeActionMenu();
      trigger.focus();
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      (items[currentIndex + 1] || items[0])?.focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      (items[currentIndex - 1] || items[items.length - 1])?.focus();
    } else if (event.key === "Home") {
      event.preventDefault();
      items[0]?.focus();
    } else if (event.key === "End") {
      event.preventDefault();
      items[items.length - 1]?.focus();
    }
  }
  function openActionMenu(options) {
    closeActionMenu();
    const { trigger } = options;
    const panel = buildPanel(options);
    document.body.append(panel);
    panel.style.visibility = "hidden";
    const box = options.anchor ?? trigger.getBoundingClientRect();
    if (options.matchTriggerWidth) panel.style.minWidth = `${box.right - box.left}px`;
    const panelBox = panel.getBoundingClientRect();
    let left = options.align === "left" ? box.left : box.right - panelBox.width;
    let top = box.bottom + 4;
    left = Math.max(8, Math.min(left, window.innerWidth - panelBox.width - 8));
    if (top + panelBox.height > window.innerHeight - 8) {
      top = Math.max(8, box.top - panelBox.height - 4);
    }
    panel.style.left = `${left}px`;
    panel.style.top = `${top}px`;
    panel.style.visibility = "";
    trigger.setAttribute("aria-haspopup", "true");
    trigger.setAttribute("aria-expanded", "true");
    panel.addEventListener("keydown", (event) => handleKeydown(event, panel, trigger));
    activeMenu = { trigger, panel, onClose: options.onClose };
  }
  function toggleActionMenu(options) {
    if (activeMenu?.trigger === options.trigger) closeActionMenu();
    else openActionMenu(options);
  }
  function isActionMenuOpenFor(trigger) {
    return activeMenu?.trigger === trigger;
  }
  document.addEventListener("click", (event) => {
    if (!activeMenu) return;
    const target = event.target;
    if (activeMenu.panel.contains(target) || activeMenu.trigger.contains(target)) return;
    closeActionMenu();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Tab") closeActionMenu();
  });
  document.addEventListener(
    "scroll",
    (event) => {
      if (event.target instanceof Node && activeMenu?.panel.contains(event.target)) return;
      closeActionMenu();
    },
    true
  );

  // src/components/addImagesMenu.ts
  function toggleAddImagesMenu(trigger) {
    const fileInput = qs("#uploadInput");
    const folderInput = qs("#folderInput");
    toggleActionMenu({
      trigger,
      ariaLabel: "Add images",
      sections: [
        {
          items: [
            { label: "Choose files\u2026", action: "files" },
            { label: "Import a whole folder\u2026", action: "folder" }
          ]
        }
      ],
      // Called synchronously from the item's own click handler (which closes the
      // menu, then calls this): browsers only open a file picker during a user
      // gesture, so deferring this (a timeout, an await) would silently do nothing.
      onAction: (action) => {
        if (action === "files") fileInput.click();
        else if (action === "folder") folderInput.click();
      }
    });
  }
  var wired = false;
  function initAddImages(onFiles) {
    if (wired) return;
    wired = true;
    const fileInput = qs("#uploadInput");
    const folderInput = qs("#folderInput");
    fileInput.addEventListener("change", () => {
      const files = Array.from(fileInput.files ?? []);
      fileInput.value = "";
      onFiles(files);
    });
    folderInput.addEventListener("change", () => {
      const files = Array.from(folderInput.files ?? []).filter((f) => f.type.startsWith("image/"));
      folderInput.value = "";
      onFiles(files);
    });
  }

  // src/components/select.ts
  function createSelect(initialOptions, current2, onChange2, opts = {}) {
    let options = [...initialOptions];
    const trigger = el("button", { type: "button", class: "custom-select" });
    trigger.setAttribute("aria-haspopup", "true");
    trigger.setAttribute("aria-expanded", "false");
    if (opts.ariaLabel) trigger.setAttribute("aria-label", opts.ariaLabel);
    if (opts.name) trigger.setAttribute("name", opts.name);
    const labelSpan = el("span", { class: "custom-select-label" });
    const chevron = el("span", { class: "custom-select-chevron" });
    chevron.setAttribute("aria-hidden", "true");
    trigger.append(labelSpan, chevron);
    let value = current2;
    const setLabel = () => {
      labelSpan.textContent = options.find((option) => option.value === value)?.label ?? value;
    };
    setLabel();
    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      if (isActionMenuOpenFor(trigger)) {
        closeActionMenu();
        return;
      }
      openActionMenu({
        trigger,
        align: "left",
        matchTriggerWidth: true,
        ariaLabel: opts.ariaLabel,
        sections: [
          {
            items: options.map(
              (option) => ({
                action: option.value,
                label: option.label,
                selected: option.value === value
              })
            )
          }
        ],
        onAction: (action) => {
          value = action;
          setLabel();
          onChange2?.(value);
        }
      });
    });
    return {
      element: trigger,
      getValue: () => value,
      getLabel: () => options.find((option) => option.value === value)?.label ?? value,
      setValue: (newValue) => {
        value = newValue;
        setLabel();
      },
      addOptions: (moreOptions) => {
        options.push(...moreOptions);
        setLabel();
      },
      setOptions: (newOptions, newValue) => {
        options = [...newOptions];
        if (newValue !== void 0) value = newValue;
        setLabel();
      }
    };
  }

  // src/components/tagInput.ts
  var TagInput = class {
    constructor(options = {}) {
      this.options = options;
      this.element = el("div", { class: "tag-input" });
      this.chipRow = el("div", { class: "tag-input-chips" });
      this.input = el("input", {
        type: "text",
        placeholder: options.placeholder ?? "Add a tag\u2026",
        autocomplete: "off",
        role: "combobox",
        "aria-expanded": "false"
      });
      this.menu = el("div", { class: "tag-suggestions", role: "listbox" });
      const field = el("div", { class: "tag-input-field" });
      field.append(this.input);
      this.element.append(this.chipRow, field);
      this.input.addEventListener("input", () => this.scheduleFetch());
      this.input.addEventListener("focus", () => this.scheduleFetch(0));
      this.input.addEventListener("keydown", (event) => this.onKeyDown(event));
      this.input.addEventListener("blur", () => {
        window.setTimeout(() => this.closeMenu(), 150);
      });
      this.repositionHandler = () => this.positionMenu();
    }
    element;
    input;
    chipRow;
    menu;
    suggestions = [];
    highlighted = -1;
    // Not just names: a committed chip needs the matching suggestion's color
    // and category (when it was picked from one — a brand-new tag typed for
    // the first time has neither yet) so `renderChips` can show it in its
    // real color instead of one flat accent for every tag, the way the
    // read-only chips elsewhere (item modal, tags editor) already do.
    chosen = [];
    requestId = 0;
    debounce;
    repositionHandler;
    get values() {
      return this.chosen.map((entry) => entry.name);
    }
    /** Anything typed but not yet committed, so a half-finished tag is not lost. */
    get pending() {
      return this.input.value.trim();
    }
    focus() {
      this.input.focus();
    }
    scheduleFetch(delay = 140) {
      window.clearTimeout(this.debounce);
      this.debounce = window.setTimeout(() => void this.fetchSuggestions(), delay);
    }
    async fetchSuggestions() {
      const query = this.input.value.trim();
      const id2 = ++this.requestId;
      try {
        const results = await api.suggestTags(query);
        if (id2 !== this.requestId) return;
        let filtered = results.filter(
          (tag2) => !this.chosen.some((entry) => entry.name === tag2.name)
        );
        const exact = filtered.some((tag2) => tag2.name.toLowerCase() === query.toLowerCase());
        if (query && !exact) filtered = filtered.slice(0, 1);
        this.suggestions = filtered;
        this.renderMenu(query);
      } catch {
        this.closeMenu();
      }
    }
    renderMenu(query) {
      this.menu.replaceChildren();
      this.highlighted = -1;
      const exact = this.suggestions.some((tag2) => tag2.name.toLowerCase() === query.toLowerCase());
      const rows = [];
      for (const [index, tag2] of this.suggestions.entries()) {
        const row = el("div", { class: "tag-suggestion", role: "option" });
        const dot = el("span", { class: "tag-dot" });
        dot.style.background = tagColor(tag2);
        const name = el("span", { class: "tag-suggestion-name" });
        name.textContent = tag2.name;
        const count = el("span", { class: "tag-suggestion-count" });
        count.textContent = tag2.usage_count ? String(tag2.usage_count) : "";
        row.append(dot, name, count);
        row.addEventListener("mousedown", (event) => {
          event.preventDefault();
          this.commit(tag2.name);
        });
        row.addEventListener("mouseenter", () => this.highlight(index));
        rows.push(row);
        this.menu.append(row);
      }
      if (this.options.allowCreate !== false && query && !exact) {
        const row = el("div", { class: "tag-suggestion create", role: "option" });
        row.textContent = `Create \u201C${query}\u201D`;
        row.addEventListener("mousedown", (event) => {
          event.preventDefault();
          this.commit(query);
        });
        this.menu.append(row);
        rows.push(row);
      }
      if (!rows.length) {
        this.closeMenu();
        return;
      }
      if (!this.menu.isConnected) document.body.append(this.menu);
      this.menu.classList.add("open");
      this.input.setAttribute("aria-expanded", "true");
      this.positionMenu();
      window.addEventListener("scroll", this.repositionHandler, true);
      window.addEventListener("resize", this.repositionHandler);
    }
    /** Pins the portaled menu directly under the input using live screen
     * coordinates, so it tracks the input no matter which clipped/scrolled
     * ancestor it's actually sitting in. */
    positionMenu() {
      const rect = this.input.getBoundingClientRect();
      this.menu.style.position = "fixed";
      this.menu.style.left = `${rect.left}px`;
      this.menu.style.top = `${rect.bottom + 4}px`;
      this.menu.style.width = `${rect.width}px`;
    }
    highlight(index) {
      const rows = [...this.menu.children];
      rows.forEach((row, i) => row.classList.toggle("active", i === index));
      this.highlighted = index;
    }
    onKeyDown(event) {
      const rows = [...this.menu.children];
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        if (!rows.length) return;
        event.preventDefault();
        const next = event.key === "ArrowDown" ? Math.min(this.highlighted + 1, rows.length - 1) : Math.max(this.highlighted - 1, 0);
        this.highlight(next);
        return;
      }
      if (event.key === "Enter") {
        event.preventDefault();
        const picked = this.highlighted >= 0 ? rows[this.highlighted] : null;
        if (picked?.classList.contains("create") || !picked) {
          if (this.pending) this.commit(this.pending);
        } else {
          this.commit(this.suggestions[this.highlighted].name);
        }
        return;
      }
      if (event.key === "Escape" && this.menu.classList.contains("open")) {
        event.stopPropagation();
        this.closeMenu();
        return;
      }
      if (event.key === "," && this.pending) {
        event.preventDefault();
        this.commit(this.pending);
      }
      if (event.key === "Backspace" && !this.input.value && this.chosen.length) {
        this.remove(this.chosen[this.chosen.length - 1].name);
      }
    }
    commit(name) {
      const clean = name.trim();
      if (!clean) return;
      const matched = this.suggestions.find((tag2) => tag2.name.toLowerCase() === clean.toLowerCase());
      this.input.value = "";
      this.closeMenu();
      if (this.options.chips === false) {
        this.options.onPick?.(clean);
        return;
      }
      if (!this.chosen.some((existing) => existing.name.toLowerCase() === clean.toLowerCase())) {
        this.chosen.push({ name: clean, tag: matched });
        this.renderChips();
        this.options.onChange?.(this.values);
      }
      this.input.focus();
    }
    remove(name) {
      this.chosen = this.chosen.filter((existing) => existing.name !== name);
      this.renderChips();
      this.options.onChange?.(this.values);
    }
    renderChips() {
      this.chipRow.replaceChildren();
      for (const entry of this.chosen) {
        const chip = el("span", { class: "chip active" });
        if (entry.tag) {
          const color = tagColor(entry.tag);
          chip.style.background = color;
          chip.style.borderColor = "transparent";
          chip.style.color = readableTextColor(color);
        }
        chip.append(entry.name);
        const remove = el("button", { type: "button", "aria-label": `Remove ${entry.name}` }, "\xD7");
        remove.addEventListener("click", () => this.remove(entry.name));
        chip.append(remove);
        this.chipRow.append(chip);
      }
    }
    closeMenu() {
      this.menu.classList.remove("open");
      this.menu.replaceChildren();
      this.highlighted = -1;
      this.input.setAttribute("aria-expanded", "false");
      window.removeEventListener("scroll", this.repositionHandler, true);
      window.removeEventListener("resize", this.repositionHandler);
      this.menu.remove();
    }
  };

  // src/components/uploadDialog.ts
  function openUploadDialog(files, onDone) {
    const modal = openModal({
      maxWidth: "460px",
      title: files.length === 1 ? "Add 1 image" : `Add ${files.length} images`
      // Object URLs are revoked on close: a folder import can create hundreds, and
      // each one pins its file in memory until released.
    });
    const total = files.reduce((sum, file) => sum + file.size, 0);
    const summary = el("p", { class: "hint" });
    summary.textContent = `${formatBytes(total)} in total`;
    const strip = el("div", { class: "upload-preview" });
    try {
      for (const file of files.slice(0, 8)) {
        const img = el("img", { alt: file.name });
        const reader = new FileReader();
        reader.onload = () => {
          img.src = String(reader.result);
        };
        reader.readAsDataURL(file);
        strip.append(img);
      }
    } catch {
      strip.replaceChildren();
    }
    if (files.length > 8) {
      const more = el("span", { class: "upload-more" });
      more.textContent = `+${files.length - 8}`;
      strip.append(more);
    }
    const tagLabel = el("label");
    tagLabel.textContent = "Tags";
    const tagInput = new TagInput({ placeholder: "Start typing \u2014 suggestions appear as you go" });
    const boardLabel = el("label");
    boardLabel.textContent = "Add to board";
    const boardSelect = createSelect([{ value: "", label: "None" }], "", void 0, { ariaLabel: "Add to board" });
    const confirm = el("button", { class: "btn btn-filled" });
    confirm.textContent = "Upload";
    const progress = el("p", { class: "hint", style: "margin-top:10px;" });
    progress.hidden = true;
    modal.body.append(summary, strip, tagLabel, tagInput.element, boardLabel, boardSelect.element, progress);
    const cancel = appendModalActions(modal, confirm);
    void api.listBoards().then((boards) => {
      boardSelect.addOptions(
        boards.filter((b) => !b.is_dynamic).map((board2) => ({ value: String(board2.id), label: board2.name }))
      );
    }).catch(() => void 0);
    confirm.addEventListener(
      "click",
      guard(async () => {
        confirm.disabled = true;
        cancel.disabled = true;
        progress.hidden = false;
        const tags = [...tagInput.values, tagInput.pending].filter(Boolean);
        const boardId = boardSelect.getValue() ? Number(boardSelect.getValue()) : void 0;
        const outcome = { created: 0, duplicates: 0, failed: [] };
        const BATCH = 25;
        try {
          for (let index = 0; index < files.length; index += BATCH) {
            progress.textContent = `Uploading ${Math.min(index + BATCH, files.length)} of ${files.length}\u2026`;
            const result = await api.bulkImport(files.slice(index, index + BATCH), {
              tags: tags.join(","),
              boardId
            });
            outcome.created += result.created.length;
            outcome.duplicates += result.duplicates.length;
            outcome.failed.push(...result.failed.map((entry) => ({ filename: entry.filename, reason: entry.error })));
            const done = Math.min(index + BATCH, files.length);
            const parts = [`${done} / ${files.length} processed`];
            if (outcome.duplicates) parts.push(`${outcome.duplicates} duplicate(s) skipped`);
            if (outcome.failed.length) parts.push(`${outcome.failed.length} failed`);
            progress.textContent = parts.join(", ");
          }
        } catch (error) {
          confirm.disabled = false;
          cancel.disabled = false;
          progress.hidden = true;
          throw error;
        }
        modal.close();
        onDone(outcome);
      })
    );
    tagInput.focus();
  }
  function reportUpload(outcome) {
    const parts = [`${outcome.created} added`];
    if (outcome.duplicates) parts.push(`${outcome.duplicates} already in the collection`);
    if (outcome.failed.length) parts.push(`${outcome.failed.length} rejected`);
    toast(parts.join(", "));
    if (outcome.failed.length) {
      const shown = outcome.failed.slice(0, 5).map((f) => `${f.filename} (${f.reason})`);
      const rest = outcome.failed.length - shown.length;
      toast(`Failed: ${shown.join("; ")}${rest > 0 ? `; and ${rest} more` : ""}`, "error");
    }
  }

  // src/router.ts
  var SETTINGS_TABS = ["profile", "appearance", "collection", "tags", "trash"];
  function parse2(hash) {
    const path = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
    if (path[0] === "links") return { view: "links" };
    if (path[0] === "board" && path[1]) return { view: "board", id: Number(path[1]) };
    if (path[0] === "settings") {
      const tab = path[1] && SETTINGS_TABS.includes(path[1]) ? path[1] : "profile";
      return { view: "settings", tab };
    }
    const sub = path[1] === "unorganized" ? "unorganized" : "organized";
    return { view: "boards", sub };
  }
  function href(route) {
    switch (route.view) {
      case "links":
        return "#/links";
      case "board":
        return `#/board/${route.id}`;
      case "settings":
        return `#/settings/${route.tab}`;
      case "boards":
        return `#/boards/${route.sub}`;
    }
  }
  function navigate(route) {
    const target = href(route);
    if (window.location.hash === target) window.dispatchEvent(new HashChangeEvent("hashchange"));
    else window.location.hash = target;
  }
  function onChange(handler) {
    window.addEventListener("hashchange", () => handler(parse2(window.location.hash)));
  }
  function current() {
    return parse2(window.location.hash);
  }

  // src/themes.ts
  var PINEART_ACCENT = "#e63946";
  var REDPINE = { key: "redpine", name: "Redpine", accent: PINEART_ACCENT, ink: "#fff" };
  function server() {
    try {
      return JSON.parse(document.getElementById("curodavThemes")?.textContent ?? "");
    } catch {
      return { own: "redpine", themes: [REDPINE] };
    }
  }
  var { own, themes } = server();
  var THEMES = themes;
  var themeKey = (picked) => picked === "pineart" ? "redpine" : picked;
  var themeFor = (picked) => THEMES.find((t) => t.key === (themeKey(picked) || own)) ?? REDPINE;

  // src/store.ts
  var Store = class {
    settings = null;
    tags = [];
    graphRules = [];
    /** Co-occurrence pairs from `/api/tags/graph`, as `"a-b"` keys in both
     * directions for O(1) "have these two tags ever appeared together?"
     * lookups — that's what search-filter gating (see `isConnected`) needs. */
    graphEdges = /* @__PURE__ */ new Set();
    listeners = /* @__PURE__ */ new Set();
    subscribe(listener) {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    }
    emit() {
      this.listeners.forEach((listener) => listener());
    }
    async loadSettings() {
      this.settings = await api.getSettings();
      this.applyTheme();
      this.emit();
      return this.settings;
    }
    async saveSettings(values) {
      this.settings = await api.putSettings(values);
      this.applyTheme();
      this.emit();
      return this.settings;
    }
    async loadTags() {
      this.tags = await api.listTags();
      this.emit();
      return this.tags;
    }
    /**
     * Graph rules and their underlying co-occurrence edges, used to gate one
     * tag category behind another in the search filter dropdown — e.g. don't
     * offer every Character tag in the collection, only the ones connected to
     * whatever Show is already in the query (architecture: same rule the tag
     * graph visualization uses to suppress redundant edges, applied here to
     * suppress premature suggestions instead).
     */
    async loadGraph() {
      const [rules, graph] = await Promise.all([api.listGraphRules(), api.tagGraph()]);
      this.graphRules = rules;
      const edges = /* @__PURE__ */ new Set();
      for (const edge of graph.edges) {
        edges.add(`${edge.source}-${edge.target}`);
        edges.add(`${edge.target}-${edge.source}`);
      }
      this.graphEdges = edges;
      this.emit();
    }
    isConnected(tagIdA, tagIdB) {
      return this.graphEdges.has(`${tagIdA}-${tagIdB}`);
    }
    /**
     * Applies theme and accent to the document, and mirrors both into
     * localStorage so the inline script in index.html can set them before first
     * paint on the next load. Without that mirror every reload flashes the light
     * theme before settings arrive.
     */
    applyTheme() {
      const mode = this.settings?.["appearance.theme"] ?? "system";
      const picked = this.settings?.["appearance.palette"] ?? "";
      const theme = themeFor(picked);
      const chosen = this.settings?.["appearance.accent_color"] ?? "";
      const own2 = !chosen || chosen === PINEART_ACCENT;
      const accent = own2 ? theme.accent : chosen;
      const dark = theme.key !== "white" && (theme.key === "black" || mode === "dark" || mode === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
      const root = document.documentElement;
      root.dataset.theme = dark ? "dark" : "light";
      root.dataset.palette = theme.key;
      root.style.setProperty("--color-accent", accent);
      root.style.setProperty("--color-on-accent", own2 ? theme.ink : "#fff");
      try {
        localStorage.setItem("artboard.theme", mode);
        localStorage.setItem("artboard.palette", picked);
        localStorage.setItem("artboard.accent", own2 ? "" : accent);
      } catch {
      }
    }
    // ---------------------------------------------------------------------
    // "Remember last-used context" (advance.md §13) — small persisted bits of
    // state that make repeat visits less repetitive: the last board picked in
    // "add to board", the last sort/filter combination in Unorganized, the
    // last crop aspect ratio used. None of this is server state (it's specific
    // to this browser, not this collection), so plain localStorage rather than
    // a settings round-trip is the right layer for it.
    // ---------------------------------------------------------------------
    readLocal(key) {
      try {
        return localStorage.getItem(key);
      } catch {
        return null;
      }
    }
    writeLocal(key, value) {
      try {
        localStorage.setItem(key, value);
      } catch {
      }
    }
    get lastBoardId() {
      const raw = this.readLocal("artboard.lastBoardId");
      return raw ? Number(raw) : null;
    }
    set lastBoardId(id2) {
      this.writeLocal("artboard.lastBoardId", String(id2));
    }
    /** Last sort/filter query string used in Unorganized — distinct from the
     * `sessionStorage` "pendingQuery" used for a one-off jump from elsewhere
     * (e.g. clicking a tag in the graph); this is the everyday "same as last
     * time" default for opening the tab with nothing else asking for a
     * specific query. */
    get lastUnorganizedQuery() {
      return this.readLocal("artboard.lastUnorganizedQuery") ?? "";
    }
    set lastUnorganizedQuery(query) {
      this.writeLocal("artboard.lastUnorganizedQuery", query);
    }
    get lastCropAspect() {
      return this.readLocal("artboard.lastCropAspect");
    }
    set lastCropAspect(aspect) {
      this.writeLocal("artboard.lastCropAspect", aspect);
    }
  };
  var store = new Store();
  window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (store.settings?.["appearance.theme"] === "system") store.applyTheme();
  });

  // src/components/cropModal.ts
  var PRESETS = {
    avatar: { title: "Crop for avatar", aspect: 1, round: true },
    banner: { title: "Crop for banner", aspect: 3.2, round: false },
    board_cover: { title: "Crop for board cover", aspect: 1.5, round: false }
  };
  var RATIO_CHOICES = [
    { label: "Free", value: "" },
    { label: "1:1", value: "1" },
    { label: "4:3", value: String(4 / 3) },
    { label: "3:2", value: String(3 / 2) },
    { label: "16:9", value: String(16 / 9) },
    { label: "3:4 (portrait)", value: String(3 / 4) },
    { label: "9:16 (portrait)", value: String(9 / 16) }
  ];
  function openCropModal(options) {
    const preset = options.target ? PRESETS[options.target] : null;
    const modal = openModal({ className: "crop-modal-body", maxWidth: "560px", title: preset ? preset.title : "Crop / resize" });
    const stage = el("div", { class: `crop-stage-wrap${preset?.round ? " crop-round" : ""}` });
    const frame = el("div", { class: "crop-frame" });
    const image = el("img", { src: options.item.urls.display, alt: "", draggable: "false" });
    const boxEl = el("div", { class: "crop-box" });
    const handle = el("div", { class: "crop-handle" });
    boxEl.append(handle);
    frame.append(image, boxEl);
    stage.append(frame);
    const box = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 };
    let aspect = preset?.aspect ?? Number(store.lastCropAspect ?? "") ?? 0;
    const draw = () => {
      boxEl.style.left = `${box.x * 100}%`;
      boxEl.style.top = `${box.y * 100}%`;
      boxEl.style.width = `${box.w * 100}%`;
      boxEl.style.height = `${box.h * 100}%`;
      syncResize();
    };
    const heightFor = (w) => w * options.item.width / aspect / options.item.height;
    const fit = () => {
      if (aspect) {
        box.w = 0.8;
        box.h = heightFor(box.w);
        if (box.h > 0.8) {
          box.h = 0.8;
          box.w = box.h * options.item.height * aspect / options.item.width;
        }
      } else {
        box.w = 0.8;
        box.h = 0.8;
      }
      box.x = (1 - box.w) / 2;
      box.y = (1 - box.h) / 2;
      draw();
    };
    boxEl.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      const sizing = event.target === handle;
      const start = { x: event.clientX, y: event.clientY, box: { ...box } };
      boxEl.setPointerCapture(event.pointerId);
      const move = (next) => {
        const rect = frame.getBoundingClientRect();
        const dx = (next.clientX - start.x) / rect.width;
        const dy = (next.clientY - start.y) / rect.height;
        if (!sizing) {
          box.x = Math.min(1 - box.w, Math.max(0, start.box.x + dx));
          box.y = Math.min(1 - box.h, Math.max(0, start.box.y + dy));
        } else {
          box.w = Math.min(1 - box.x, Math.max(0.05, start.box.w + dx));
          box.h = aspect ? heightFor(box.w) : Math.min(1 - box.y, Math.max(0.05, start.box.h + dy));
          if (box.h > 1 - box.y) {
            box.h = 1 - box.y;
            box.w = box.h * options.item.height * aspect / options.item.width;
          }
        }
        draw();
      };
      boxEl.addEventListener("pointermove", move);
      boxEl.addEventListener("lostpointercapture", () => boxEl.removeEventListener("pointermove", move), { once: true });
    });
    const apply = el("button", { class: "btn btn-filled" });
    apply.textContent = "Apply crop";
    const ratioRow = el("div", { class: "field-row", style: "margin-top:12px;" });
    const ratioLabel = el("label", { class: "hint" });
    ratioLabel.textContent = "Ratio";
    const ratioSelect = createSelect(RATIO_CHOICES, preset ? "" : store.lastCropAspect ?? "", (value) => {
      aspect = Number(value) || 0;
      store.lastCropAspect = value;
      fit();
    }, { ariaLabel: "Ratio" });
    ratioRow.append(ratioLabel, ratioSelect.element);
    ratioRow.hidden = !!preset;
    const canonicalRow = el("div", { class: "hint", style: "display:flex; gap:8px; align-items:center; margin-top:12px;" });
    const canonicalToggle = toggleSwitch(true, void 0, "Show this crop as the artwork's image");
    canonicalRow.append(canonicalToggle.element, document.createTextNode("Show this crop as the artwork's image"));
    if (preset) canonicalRow.hidden = true;
    const resizeRow = el("div", { class: "hint", style: "display:flex; gap:8px; align-items:center; margin-top:14px;" });
    const resizeSwitch = toggleSwitch(false, void 0, "Also resize the result");
    resizeRow.append(resizeSwitch.element, document.createTextNode("Also resize the result"));
    const sizeLine = el("div", { class: "hint", style: "display:flex; gap:8px; align-items:center;" });
    const slider = el("div", { class: "crop-size", role: "slider", tabindex: "0", "aria-label": "Output width" }, "<span></span>");
    const sizeText = el("span");
    sizeLine.append(slider, sizeText);
    let scale = 1;
    const selected = () => ({ w: Math.round(box.w * options.item.width), h: Math.round(box.h * options.item.height) });
    function syncResize() {
      sizeLine.style.display = resizeSwitch.input.checked ? "flex" : "none";
      const full = selected();
      const width = Math.max(1, Math.round(full.w * scale));
      slider.style.setProperty("--fill", `${scale * 100}%`);
      slider.setAttribute("aria-valuenow", String(width));
      sizeText.textContent = `${width} \xD7 ${Math.round(full.h * scale)} px`;
    }
    const setScale = (value) => {
      scale = Math.min(1, Math.max(0.1, value));
      syncResize();
    };
    slider.addEventListener("pointerdown", (event) => {
      const to = (x) => {
        const rect = slider.getBoundingClientRect();
        setScale((x - rect.left) / rect.width);
      };
      to(event.clientX);
      slider.setPointerCapture(event.pointerId);
      const move = (next) => to(next.clientX);
      slider.addEventListener("pointermove", move);
      slider.addEventListener("lostpointercapture", () => slider.removeEventListener("pointermove", move), { once: true });
    });
    slider.addEventListener("keydown", (event) => {
      const step = event.key === "ArrowLeft" ? -0.05 : event.key === "ArrowRight" ? 0.05 : 0;
      if (step) {
        event.preventDefault();
        setScale(scale + step);
      }
    });
    resizeSwitch.input.addEventListener("change", syncResize);
    modal.body.append(stage, ratioRow, canonicalRow, resizeRow, sizeLine);
    appendModalActions(modal, apply);
    fit();
    apply.addEventListener(
      "click",
      guard(async () => {
        apply.disabled = true;
        try {
          const full = selected();
          const derived = await api.crop(options.item.id, {
            x: Math.round(box.x * options.item.width),
            y: Math.round(box.y * options.item.height),
            w: full.w,
            h: full.h,
            target: options.target,
            ...options.boardId ? { board_id: options.boardId } : {},
            ...resizeSwitch.input.checked && scale < 1 ? { output_width: Math.round(full.w * scale) } : {},
            ...preset ? {} : { make_canonical: canonicalToggle.input.checked }
          });
          options.onDone(derived);
          modal.close();
        } finally {
          apply.disabled = false;
        }
      })
    );
  }

  // src/masonry.ts
  function gutter(container) {
    const raw = getComputedStyle(container).getPropertyValue("--gutter").trim();
    const parsed = Number.parseFloat(raw);
    return Number.isFinite(parsed) ? parsed : 14;
  }
  var MIN_COLUMNS = 2;
  function layout(container, entries, minColumnWidth = 190) {
    const visible = entries.filter((e) => e.el.style.display !== "none");
    if (!visible.length) {
      container.style.height = "0px";
      return;
    }
    const containerWidth = container.clientWidth;
    if (!containerWidth) return;
    const gap = gutter(container);
    const columns = Math.max(
      MIN_COLUMNS,
      Math.floor((containerWidth + gap) / (minColumnWidth + gap))
    );
    const columnWidth = (containerWidth - gap * (columns - 1)) / columns;
    const heights = new Array(columns).fill(0);
    for (const entry of visible) {
      let column = 0;
      for (let i = 1; i < columns; i++) if (heights[i] < heights[column]) column = i;
      const cardHeight = columnWidth / (entry.aspect || 1) + (entry.chrome ?? 0);
      entry.el.style.width = `${columnWidth}px`;
      entry.el.style.left = `${column * (columnWidth + gap)}px`;
      entry.el.style.top = `${heights[column]}px`;
      heights[column] += cardHeight + gap;
    }
    container.style.height = `${Math.max(0, ...heights)}px`;
  }
  function debounce(fn, ms) {
    let timer;
    return (...args) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => fn(...args), ms);
    };
  }
  function observe(container, relayout) {
    const observer = new ResizeObserver(debounce(relayout, 60));
    observer.observe(container);
    return () => observer.disconnect();
  }

  // src/components/card.ts
  function makeCard(item2, options = {}) {
    const card = el("div", { class: `card${options.draggable ? " drag-item" : ""}` });
    card.dataset.itemId = String(item2.id);
    const img = el("img", {
      class: "art",
      src: item2.urls.thumb,
      alt: item2.title ?? "",
      loading: "lazy",
      decoding: "async"
    });
    img.style.aspectRatio = `${item2.width} / ${item2.height}`;
    img.style.background = item2.dominant_color ?? "var(--color-surface-2)";
    const stopShimmer = () => img.classList.add("loaded");
    if (img.complete) stopShimmer();
    else img.addEventListener("load", stopShimmer, { once: true });
    card.append(img);
    const toggleSelection = () => {
      const selected = card.classList.toggle("selected");
      options.onToggleSelect?.(item2, selected);
    };
    if (options.draggable) {
      card.append(el("div", { class: "handle" }, icon("drag", true)));
    }
    const overlay = el("div", { class: "overlay" });
    if (options.overlayAction) {
      const action = el("button", { class: "save-btn", type: "button" });
      action.textContent = options.overlayAction.label;
      action.addEventListener("click", (event) => {
        event.stopPropagation();
        options.overlayAction?.onClick(item2);
      });
      overlay.append(action);
    }
    card.append(overlay);
    const menuActions = [];
    if (options.withSelect) menuActions.push({ action: "__bulk_select", label: "Bulk select" });
    (options.menuActions ?? []).forEach((action, index) => {
      menuActions.push(index === 0 && options.withSelect ? { ...action, dividerBefore: true } : action);
    });
    if (menuActions.length) {
      const wrap = el("div", { class: "kebab-wrap" });
      const button = el("button", { class: "kebab-btn", "aria-label": "More actions" }, icon("kebab", true));
      const menuItems = menuActions.map((action) => ({
        action: action.action,
        label: action.label,
        icon: action.icon,
        dividerBefore: action.dividerBefore,
        danger: action.danger,
        iconRow: Boolean(action.icon)
      }));
      const openMenu = (anchor) => {
        wrap.classList.add("open");
        openActionMenu({
          trigger: button,
          anchor,
          ariaLabel: "More actions",
          sections: [{ items: menuItems }],
          onAction: (action) => {
            if (action === "__bulk_select") toggleSelection();
            else options.onMenuAction?.(action, item2);
          },
          onClose: () => wrap.classList.remove("open")
        });
      };
      button.addEventListener("click", (event) => {
        event.stopPropagation();
        if (isActionMenuOpenFor(button)) closeActionMenu();
        else openMenu();
      });
      wrap.append(button);
      card.append(wrap);
      card.addEventListener("contextmenu", (event) => {
        event.preventDefault();
        const point = { top: event.clientY, bottom: event.clientY, left: event.clientX, right: event.clientX };
        openMenu(point);
      });
      let pressTimer = null;
      let pressStartX = 0;
      let pressStartY = 0;
      const LONG_PRESS_MS = 500;
      const MOVE_TOLERANCE = 10;
      const cancelPress = () => {
        if (pressTimer !== null) {
          clearTimeout(pressTimer);
          pressTimer = null;
        }
      };
      card.addEventListener(
        "touchstart",
        (event) => {
          if (event.touches.length !== 1) return;
          pressStartX = event.touches[0].clientX;
          pressStartY = event.touches[0].clientY;
          cancelPress();
          pressTimer = setTimeout(() => {
            pressTimer = null;
            if (navigator.vibrate) navigator.vibrate(15);
            const point = { top: pressStartY, bottom: pressStartY, left: pressStartX, right: pressStartX };
            openMenu(point);
          }, LONG_PRESS_MS);
        },
        { passive: true }
      );
      card.addEventListener(
        "touchmove",
        (event) => {
          const touch = event.touches[0];
          if (!touch) return;
          if (Math.abs(touch.clientX - pressStartX) > MOVE_TOLERANCE || Math.abs(touch.clientY - pressStartY) > MOVE_TOLERANCE) {
            cancelPress();
          }
        },
        { passive: true }
      );
      card.addEventListener("touchend", cancelPress);
      card.addEventListener("touchcancel", cancelPress);
    } else if (options.withSelect) {
      let pressTimer = null;
      let pressStartX = 0;
      let pressStartY = 0;
      const cancelPress = () => {
        if (pressTimer !== null) {
          clearTimeout(pressTimer);
          pressTimer = null;
        }
      };
      card.addEventListener(
        "touchstart",
        (event) => {
          if (event.touches.length !== 1) return;
          pressStartX = event.touches[0].clientX;
          pressStartY = event.touches[0].clientY;
          cancelPress();
          pressTimer = setTimeout(() => {
            pressTimer = null;
            if (navigator.vibrate) navigator.vibrate(15);
            if (!options.isSelecting?.()) toggleSelection();
          }, 500);
        },
        { passive: true }
      );
      card.addEventListener(
        "touchmove",
        (event) => {
          const touch = event.touches[0];
          if (!touch) return;
          if (Math.abs(touch.clientX - pressStartX) > 10 || Math.abs(touch.clientY - pressStartY) > 10) cancelPress();
        },
        { passive: true }
      );
      card.addEventListener("touchend", cancelPress);
      card.addEventListener("touchcancel", cancelPress);
    }
    const extra = options.extra?.(item2);
    if (extra) card.append(extra);
    card.addEventListener("click", (event) => {
      const target = event.target;
      if (target.closest(".kebab-wrap") || target.closest(".trash-actions") || target.closest(".save-btn")) return;
      if (options.withSelect && (event.ctrlKey || event.metaKey || event.shiftKey)) {
        event.preventDefault();
        if (options.onModifierSelect) options.onModifierSelect(item2, { shiftKey: event.shiftKey });
        else toggleSelection();
        return;
      }
      if (options.withSelect && options.isSelecting?.()) {
        toggleSelection();
        return;
      }
      options.onOpen?.(item2);
    });
    return card;
  }

  // src/components/grid.ts
  var Grid = class {
    constructor(options) {
      this.options = options;
      this.root = el("div");
      this.container = el("div", { class: "masonry" });
      this.emptyEl = emptyStateMessage(options.emptyMessage ?? "Nothing here yet.");
      this.emptyEl.hidden = true;
      this.loadMoreBtn = el("button", { class: "btn btn-outlined" });
      this.loadMoreBtn.textContent = "Load more";
      this.loadMoreBtn.addEventListener("click", guard(() => this.loadMore()));
      this.footer = el("div", { style: "display:flex; gap:10px; justify-content:center; margin-top:22px;" });
      this.footer.append(this.loadMoreBtn);
      this.sentinel = el("div", { "aria-hidden": "true", style: "height:1px;" });
      this.root.append(this.container, this.emptyEl, this.sentinel, this.footer);
      this.disconnect = observe(this.container, () => this.relayout());
      this.container.addEventListener("click", (event) => {
        if (event.target !== this.container || this.marqueeDidDrag) return;
        if (event.clientY < this.contentBottom()) return;
        this.clearSelection();
      });
      if (options.infiniteScroll !== false) {
        this.sentinelObserver = new IntersectionObserver(
          (entries) => {
            if (entries.some((entry) => entry.isIntersecting)) {
              void this.loadMore().catch(() => void 0);
            }
          },
          { rootMargin: "600px 0px" }
        );
      }
      if (this.options.withSelect) this.wireMarqueeSelect();
    }
    root;
    container;
    footer;
    loadMoreBtn;
    emptyEl;
    entries = [];
    cursor = null;
    disconnect = null;
    sentinelObserver = null;
    sentinel;
    /** True while a page request is in flight. */
    loading = false;
    /**
     * Bumped by every reload. A response whose generation is stale is discarded
     * rather than appended: without this, changing the search while a page is in
     * flight lets the old page land on top of the new results.
     */
    generation = 0;
    /**
     * Ids already on screen. Infinite scroll makes overlapping requests far more
     * likely than a button ever did, and an item arriving twice would be rendered
     * twice — so membership is checked rather than assumed.
     */
    seen = /* @__PURE__ */ new Set();
    /** No further pages exist; stops the observer re-requesting the last one. */
    exhausted = false;
    /** The last card clicked with a modifier key — the anchor a Shift+click
     * range extends from. */
    lastClickedId = null;
    /**
     * Guards against the sentinel auto-firing before the caller's own first
     * load ever runs. The sentinel sits in an empty grid, which trivially
     * "intersects" the viewport, so the observer can fire on the very next
     * paint — before a caller who awaits something (e.g. fetching the board's
     * own metadata) ever gets to call `reload()`. When that race lands, the
     * observer's `loadMore()` sets `loading = true` first, so the caller's
     * later `reload()` no-ops against guard #1 in `loadMore()`, and the
     * observer's own response then gets discarded as stale by guard #2 — the
     * net result being zero completed fetches and a grid that never loads
     * until "Load more" is clicked by hand. Observing starts only once the
     * caller has actually completed one load of its own.
     */
    observing = false;
    items = [];
    total = 0;
    /** True for the click immediately following a marquee drag — set so that
     * click's own empty-background deselect doesn't immediately undo what the
     * drag just selected. */
    marqueeDidDrag = false;
    /** Click-drag across empty grid area draws a selection box and selects
     * every card it overlaps — the standard file-manager rubber-band pattern,
     * additive to whatever was already selected. */
    wireMarqueeSelect() {
      const MOVE_THRESHOLD = 4;
      this.container.addEventListener("mousedown", (event) => {
        if (event.button !== 0 || event.target !== this.container) return;
        const containerBox = this.container.getBoundingClientRect();
        const startX = event.clientX;
        const startY = event.clientY;
        let moved = false;
        let box = null;
        const onMove = (moveEvent) => {
          const dx = moveEvent.clientX - startX;
          const dy = moveEvent.clientY - startY;
          if (!moved && Math.hypot(dx, dy) < MOVE_THRESHOLD) return;
          if (!moved) {
            moved = true;
            this.marqueeDidDrag = true;
            box = el("div", { class: "marquee-box" });
            this.container.append(box);
          }
          const left = Math.min(startX, moveEvent.clientX) - containerBox.left;
          const top = Math.min(startY, moveEvent.clientY) - containerBox.top;
          const width = Math.abs(dx);
          const height = Math.abs(dy);
          box.style.left = `${left}px`;
          box.style.top = `${top}px`;
          box.style.width = `${width}px`;
          box.style.height = `${height}px`;
          const marqueeRect = box.getBoundingClientRect();
          for (const entry of this.entries) {
            const cardRect = entry.el.getBoundingClientRect();
            const overlaps = !(cardRect.right < marqueeRect.left || cardRect.left > marqueeRect.right || cardRect.bottom < marqueeRect.top || cardRect.top > marqueeRect.bottom);
            entry.el.classList.toggle("marquee-hover", overlaps);
          }
        };
        const onUp = () => {
          document.removeEventListener("mousemove", onMove);
          document.removeEventListener("mouseup", onUp);
          if (moved) {
            for (const entry of this.entries) {
              if (!entry.el.classList.contains("marquee-hover")) continue;
              entry.el.classList.remove("marquee-hover");
              if (!entry.el.classList.contains("selected")) {
                entry.el.classList.add("selected");
                const item2 = this.items[this.entries.indexOf(entry)];
                if (item2) this.options.onToggleSelect?.(item2, true);
              }
            }
            box?.remove();
            setTimeout(() => this.marqueeDidDrag = false, 0);
          }
        };
        document.addEventListener("mousemove", onMove);
        document.addEventListener("mouseup", onUp);
      });
    }
    /** Arms the infinite-scroll observer. Idempotent, and safe to call before
     * the observer exists (infiniteScroll: false leaves it null). */
    startObserving() {
      if (this.observing || !this.sentinelObserver) return;
      this.observing = true;
      this.sentinelObserver.observe(this.sentinel);
    }
    get element() {
      return this.root;
    }
    get gridElement() {
      return this.container;
    }
    /** Add a button beside "Load more" instead of in a row of its own. */
    addFooterAction(node) {
      this.footer.append(node);
    }
    async reload() {
      this.generation += 1;
      this.cursor = null;
      this.exhausted = false;
      this.items = [];
      this.seen.clear();
      this.entries.length = 0;
      this.container.replaceChildren();
      await this.loadMore();
      this.startObserving();
    }
    async loadMore() {
      if (this.loading || this.exhausted) return;
      this.loading = true;
      const generation = this.generation;
      this.loadMoreBtn.disabled = true;
      try {
        const page2 = await this.options.fetchPage(this.cursor);
        if (generation !== this.generation) return;
        this.total = page2.total;
        this.cursor = page2.next_cursor;
        this.exhausted = !page2.next_cursor;
        this.append(page2.items);
        this.loadMoreBtn.hidden = this.exhausted;
        this.emptyEl.hidden = this.items.length > 0;
      } finally {
        this.loading = false;
        this.loadMoreBtn.disabled = false;
      }
    }
    /** Adds items already in hand (used by "Surprise me", which is not paginated). */
    setItems(items, total = items.length) {
      this.generation += 1;
      this.items = [];
      this.seen.clear();
      this.entries.length = 0;
      this.container.replaceChildren();
      this.cursor = null;
      this.exhausted = true;
      this.total = total;
      this.loadMoreBtn.hidden = true;
      this.append(items);
      this.emptyEl.hidden = items.length > 0;
      this.startObserving();
    }
    append(items) {
      let index = 0;
      for (const item2 of items) {
        if (this.seen.has(item2.id)) continue;
        this.seen.add(item2.id);
        const card = makeCard(item2, {
          ...this.options,
          onModifierSelect: (clickedItem, event) => this.modifierSelect(clickedItem, event)
        });
        card.style.setProperty("--card-delay", `${Math.min(index, 10) * 25}ms`);
        index += 1;
        this.container.append(card);
        this.entries.push({ el: card, aspect: item2.width / item2.height });
        this.items.push(item2);
      }
      this.relayout();
    }
    /** Shift+click extends a range selection from the last-clicked card to this
     * one; Ctrl/Cmd+click toggles just this one. Both work without first
     * entering "selecting" mode through the ⋮ menu. */
    modifierSelect(item2, event) {
      const index = this.items.findIndex((i) => i.id === item2.id);
      if (index < 0) return;
      if (event.shiftKey && this.lastClickedId !== null) {
        const lastIndex = this.items.findIndex((i) => i.id === this.lastClickedId);
        if (lastIndex >= 0) {
          const [lo, hi] = lastIndex < index ? [lastIndex, index] : [index, lastIndex];
          for (let i = lo; i <= hi; i++) {
            const entry2 = this.entries[i];
            if (entry2 && !entry2.el.classList.contains("selected")) {
              entry2.el.classList.add("selected");
              this.options.onToggleSelect?.(this.items[i], true);
            }
          }
          this.lastClickedId = item2.id;
          return;
        }
      }
      const entry = this.entries[index];
      if (entry) {
        const selected = entry.el.classList.toggle("selected");
        this.options.onToggleSelect?.(item2, selected);
      }
      this.lastClickedId = item2.id;
    }
    /** The lowest bottom edge among all currently rendered cards, in viewport
     * coordinates — used to tell a click below the grid's content apart from a
     * click in a gutter between cards, since both land on `this.container` as
     * their `event.target`. Returns `-Infinity` when the grid is empty, so any
     * click counts as "outside". */
    contentBottom() {
      let maxBottom = -Infinity;
      for (const entry of this.entries) {
        maxBottom = Math.max(maxBottom, entry.el.getBoundingClientRect().bottom);
      }
      return maxBottom;
    }
    /** Clears every selected card and notifies the caller for each — used by
     * both the empty-background click and the marquee's own "start fresh"
     * cases where nothing is being explicitly deselected one at a time. */
    clearSelection() {
      for (const entry of this.entries) {
        if (!entry.el.classList.contains("selected")) continue;
        entry.el.classList.remove("selected");
        const item2 = this.items[this.entries.indexOf(entry)];
        if (item2) this.options.onToggleSelect?.(item2, false);
      }
    }
    removeItem(id2) {
      const index = this.items.findIndex((i) => i.id === id2);
      if (index < 0) return;
      this.seen.delete(id2);
      this.items.splice(index, 1);
      const [entry] = this.entries.splice(index, 1);
      this.total = Math.max(0, this.total - 1);
      this.emptyEl.hidden = this.items.length > 0;
      entry.el.classList.add("card-leaving");
      entry.el.addEventListener(
        "transitionend",
        () => {
          entry.el.remove();
          this.relayout();
        },
        { once: true }
      );
      setTimeout(() => {
        if (entry.el.isConnected) {
          entry.el.remove();
          this.relayout();
        }
      }, 260);
      this.relayout();
    }
    /** Re-reads the DOM order into the model — used after a SortableJS drop. */
    syncOrderFromDom() {
      const order = Array.from(this.container.children).map(
        (child) => Number(child.dataset.itemId)
      );
      const byId = new Map(this.items.map((item2) => [item2.id, item2]));
      const entryById = new Map(this.entries.map((entry) => [Number(entry.el.dataset.itemId), entry]));
      this.items = order.map((id2) => byId.get(id2)).filter(Boolean);
      this.entries.length = 0;
      for (const id2 of order) {
        const entry = entryById.get(id2);
        if (entry) this.entries.push(entry);
      }
      this.relayout();
      return order;
    }
    relayout() {
      layout(this.container, this.entries, this.options.minColumnWidth ?? 190);
    }
    destroy() {
      this.disconnect?.();
      this.disconnect = null;
      this.sentinelObserver?.disconnect();
      this.sentinelObserver = null;
    }
  };

  // src/components/pickers.ts
  function pickBoard(options = {}) {
    return new Promise((resolve) => {
      let settled = false;
      const modal = openModal({
        maxWidth: "400px",
        title: "Add to board",
        onClose: () => {
          if (!settled) resolve(null);
        }
      });
      const list = el("div", { class: "checkbox-list" });
      modal.body.append(list);
      appendModalCloseButton(modal, "Cancel");
      const finish = (board2) => {
        settled = true;
        store.lastBoardId = board2.id;
        resolve(board2);
        modal.close();
      };
      api.listBoards().then((boards) => {
        const usable = options.excludeDynamic ? boards.filter((b) => !b.is_dynamic) : boards;
        if (!usable.length) {
          const empty = el("p", { class: "hint" });
          empty.textContent = options.excludeDynamic ? "No manual boards yet. Dynamic boards fill themselves from their tags, so items cannot be added to them by hand." : "No boards yet.";
          list.append(empty);
          return;
        }
        const lastId = store.lastBoardId;
        const ordered2 = lastId ? [...usable].sort((a, b) => a.id === lastId ? -1 : b.id === lastId ? 1 : 0) : usable;
        for (const board2 of ordered2) {
          const button = el("button", { class: "btn btn-outlined", style: "justify-content:flex-start;" });
          button.textContent = board2.id === lastId ? `${board2.name} \xB7 ${board2.item_count} (last used)` : `${board2.name} \xB7 ${board2.item_count}`;
          button.addEventListener("click", () => finish(board2));
          list.append(button);
        }
      }).catch(() => {
        const failed = el("p", { class: "hint" });
        failed.textContent = "Could not load boards.";
        list.append(failed);
      });
    });
  }
  function promptTags(title) {
    return new Promise((resolve) => {
      let settled = false;
      const modal = openModal({
        maxWidth: "420px",
        title,
        onClose: () => {
          if (!settled) resolve(null);
        }
      });
      const label = el("label");
      label.textContent = "Tags";
      const tagInput = new TagInput({ placeholder: "Start typing \u2014 suggestions appear as you go" });
      const submit = el("button", { class: "btn btn-filled" });
      submit.textContent = "Apply";
      modal.body.append(label, tagInput.element);
      appendModalActions(modal, submit);
      tagInput.focus();
      const commit = () => {
        const names = [...tagInput.values, tagInput.pending].filter(Boolean);
        if (!names.length) return;
        settled = true;
        resolve(names);
        modal.close();
      };
      submit.addEventListener("click", commit);
    });
  }
  function openTagsEditorModal(item2, onChanged) {
    const modal = openModal({ maxWidth: "420px", title: "Tags" });
    const chipRow = el("div", { style: "margin: 12px 0;" });
    const runTagEditSerially = serialize();
    function renderChips(target) {
      chipRow.replaceChildren();
      if (!target.tags.length) {
        const empty = el("span", { class: "hint" });
        empty.textContent = "No tags yet.";
        chipRow.append(empty);
      }
      for (const tag2 of target.tags) {
        const chip = el("span", { class: "tag-chip" });
        const color = tagColor(tag2);
        chip.style.background = color;
        chip.style.color = readableTextColor(color);
        appendTagLabel(chip, tag2);
        const removeBtn = el("button", { type: "button", "aria-label": `Remove ${tag2.name}` }, "\xD7");
        removeBtn.addEventListener(
          "click",
          guard(
            () => runTagEditSerially(async () => {
              const updated = await api.patchItem(target.id, {
                tags: target.tags.filter((t) => t.id !== tag2.id).map((t) => t.name)
              });
              Object.assign(target, updated);
              renderChips(target);
              onChanged?.(updated);
            })
          )
        );
        chip.append(removeBtn);
        chipRow.append(chip);
      }
    }
    const label = el("label");
    label.textContent = "Add a tag";
    const tagInput = new TagInput({
      chips: false,
      placeholder: "tag name",
      onPick: guard(
        (name) => runTagEditSerially(async () => {
          const updated = await api.patchItem(item2.id, {
            tags: [...item2.tags.map((t) => t.name), name]
          });
          Object.assign(item2, updated);
          renderChips(item2);
          onChanged?.(updated);
        })
      )
    });
    renderChips(item2);
    modal.body.append(chipRow, label, tagInput.element);
    appendModalCloseButton(modal, "Close");
    tagInput.focus();
  }

  // src/components/itemModal.ts
  function editableText(config) {
    const node = el(config.tag, { class: "editable", title: "Click to edit" });
    let current2 = config.value ?? "";
    const paint = () => {
      node.textContent = current2 || config.placeholder;
      node.classList.toggle("placeholder", !current2);
    };
    paint();
    node.addEventListener("click", () => {
      const input = config.multiline ? el("textarea", { rows: "2", style: "width:100%;" }) : el("input", { type: "text", style: "width:100%;" });
      input.value = current2;
      node.replaceWith(input);
      input.focus();
      input.select();
      let finished = false;
      const commit = guard(async () => {
        if (finished) return;
        finished = true;
        const value = input.value.trim();
        input.replaceWith(node);
        if (value !== current2) {
          current2 = value;
          paint();
          await config.onSave(value);
        }
        paint();
      });
      input.addEventListener("keydown", (event) => {
        const key = event.key;
        if (key === "Enter" && !config.multiline) {
          event.preventDefault();
          commit();
        }
        if (key === "Escape") {
          event.stopPropagation();
          finished = true;
          input.replaceWith(node);
          paint();
        }
      });
      input.addEventListener("blur", () => commit());
    });
    return node;
  }
  var ROLE_LABELS = {
    avatar: "Profile picture",
    banner: "Banner",
    board_cover: "Board cover"
  };
  function buildVersions(item2, onChanged, onCropNew) {
    const block = el("div", { class: "version-block" });
    const header = el("div", { class: "version-header" });
    const label = el("span", { class: "hint" });
    label.textContent = "Variants";
    const addInput = el("input", { type: "file", accept: "image/*" });
    addInput.hidden = true;
    const headerActions = el("div", { class: "version-header-actions" });
    const plusBtn = el(
      "button",
      { class: "icon-btn", title: "Crop or resize a copy of the main image", "aria-label": "Crop or resize a copy of the main image" },
      icon("crop", true)
    );
    plusBtn.addEventListener("click", () => onCropNew());
    const uploadBtn = el(
      "button",
      { class: "icon-btn", title: "Upload a file as a new variant", "aria-label": "Upload a file as a new variant" },
      icon("upload", true)
    );
    uploadBtn.addEventListener("click", () => addInput.click());
    headerActions.append(plusBtn, uploadBtn);
    header.append(label, headerActions);
    const strip = el("div", { class: "version-strip" });
    strip.hidden = true;
    block.append(header, strip, addInput);
    const paint = (data2) => {
      strip.replaceChildren();
      strip.hidden = false;
      label.textContent = data2.versions.length > 1 ? `Variants (${data2.versions.length})` : "Variants";
      const selectVersion = guard(async (versionId) => {
        const updated = await api.setCanonical(data2.artwork_id, versionId);
        paint(updated);
        const artwork = await api.getItem(data2.artwork_id);
        onChanged(artwork);
        toast("Displayed variant changed");
      });
      for (const version of data2.versions) {
        const cell = el("div", { class: "version-cell" });
        const isCanonical = version.id === data2.canonical_id;
        const isRoot = version.id === data2.artwork_id;
        if (isCanonical) cell.classList.add("canonical");
        const thumb = el("img", { src: version.urls.thumb, alt: "" });
        cell.append(thumb);
        const role = version.derivative_target ? ROLE_LABELS[version.derivative_target] : null;
        if (role) {
          const roleBadge = el("span", { class: "version-badge role" });
          roleBadge.textContent = role;
          cell.append(roleBadge);
        }
        const name = editableText({
          tag: "p",
          value: version.variant_label,
          placeholder: "Name this variant\u2026",
          multiline: false,
          onSave: async (value) => {
            const updated = await api.patchItem(version.id, { variant_label: value });
            version.variant_label = updated.variant_label;
          }
        });
        name.classList.add("version-name");
        cell.append(name);
        const caption = el("span", { class: "version-caption" });
        caption.textContent = `${version.width}\xD7${version.height} \xB7 ${formatBytes(version.filesize)}`;
        cell.append(caption);
        if (isCanonical) {
          const badge = el("span", { class: "version-badge" });
          badge.textContent = "shown";
          cell.append(badge);
        } else {
          cell.classList.add("selectable");
          cell.title = "Click to show this variant";
          cell.addEventListener("click", (event) => {
            if (event.target.closest(".editable, button")) return;
            selectVersion(version.id);
          });
        }
        if (!isRoot) {
          const del = el("button", { class: "btn btn-error-tonal", style: "font-size:11px; padding:4px 8px;" });
          del.textContent = "Delete";
          del.addEventListener(
            "click",
            guard(async () => {
              if (!await confirmDialog(
                "Delete this variant? The artwork's other files are not affected.",
                "Delete variant"
              )) {
                return;
              }
              await api.deleteItem(version.id);
              toast("Variant deleted");
              await load();
              const artwork = await api.getItem(data2.artwork_id);
              onChanged(artwork);
            })
          );
          cell.append(del);
        }
        strip.append(cell);
      }
    };
    const load = guard(async () => {
      const data2 = await api.listVersions(item2.id);
      if (data2.versions.length <= 1) {
        label.textContent = "Variants";
        strip.replaceChildren();
        strip.hidden = true;
        return;
      }
      paint(data2);
    });
    addInput.addEventListener("change", () => {
      const file = addInput.files?.[0];
      addInput.value = "";
      if (!file) return;
      void guard(async () => {
        const data2 = await api.addVersion(item2.id, file);
        paint(data2);
        toast("Variant added");
      })();
    });
    void load();
    return block;
  }
  function openItemModal(item2, options) {
    let current2 = item2;
    let index = options.siblings.findIndex((i) => i.id === item2.id);
    const runTagEditSerially = serialize();
    const modal = openModal({ className: "", onClose: () => document.removeEventListener("keydown", onKey) });
    modal.backdrop.classList.add("item-modal-backdrop");
    const imgPane = el("div", { class: "img-pane" });
    const infoPane = el("div", { class: "info-pane" });
    const rightCol = el("div", { class: "item-modal-right" });
    rightCol.append(infoPane);
    const contentRow = el("div", { class: "item-modal-content" });
    contentRow.append(imgPane, rightCol);
    const footer = el("div", { class: "modal-footer" });
    modal.content.remove();
    modal.backdrop.querySelector(".modal")?.classList.add("item-modal");
    modal.backdrop.querySelector(".modal")?.append(contentRow, footer);
    function onKey(event) {
      if (isTypingTarget(event)) return;
      if (!options.siblings.length) return;
      if (event.key === "ArrowRight" && index < options.siblings.length - 1) {
        index += 1;
        render2(options.siblings[index]);
      } else if (event.key === "ArrowLeft" && index > 0) {
        index -= 1;
        render2(options.siblings[index]);
      }
    }
    document.addEventListener("keydown", onKey);
    {
      let startX = 0;
      let startY = 0;
      let tracking = false;
      const SWIPE_THRESHOLD = 60;
      imgPane.addEventListener(
        "touchstart",
        (event) => {
          if (event.touches.length !== 1) return;
          startX = event.touches[0].clientX;
          startY = event.touches[0].clientY;
          tracking = true;
        },
        { passive: true }
      );
      imgPane.addEventListener(
        "touchend",
        (event) => {
          if (!tracking) return;
          tracking = false;
          const touch = event.changedTouches[0];
          if (!touch) return;
          const dx = touch.clientX - startX;
          const dy = touch.clientY - startY;
          if (Math.abs(dy) > Math.abs(dx) && dy > SWIPE_THRESHOLD) {
            modal.close();
          } else if (Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > SWIPE_THRESHOLD) {
            if (dx < 0 && options.siblings.length && index < options.siblings.length - 1) {
              index += 1;
              render2(options.siblings[index]);
            } else if (dx > 0 && options.siblings.length && index > 0) {
              index -= 1;
              render2(options.siblings[index]);
            }
          }
        },
        { passive: true }
      );
    }
    function render2(next) {
      current2 = next;
      imgPane.replaceChildren(
        el("img", { src: next.urls.display, alt: next.title ?? "" })
      );
      const heading = editableText({
        tag: "h3",
        value: next.title,
        placeholder: "Untitled \u2014 click to name it",
        multiline: false,
        onSave: async (value) => {
          const updated = await api.patchItem(next.id, { title: value });
          Object.assign(next, updated);
          options.onChanged?.(updated);
        }
      });
      const meta = el("p", { class: "meta" });
      meta.textContent = `${next.width} \xD7 ${next.height} \xB7 ${formatBytes(next.filesize)} \xB7 added ${formatDate(next.added_at)}`;
      const description = editableText({
        tag: "p",
        value: next.description,
        placeholder: "Add a description\u2026",
        multiline: true,
        onSave: async (value) => {
          const updated = await api.patchItem(next.id, { description: value });
          Object.assign(next, updated);
          options.onChanged?.(updated);
        }
      });
      description.className = "meta";
      const tagRow = el("div");
      renderTags(tagRow, next);
      const download = el(
        "a",
        {
          class: "icon-btn",
          href: next.urls.download,
          download: "",
          title: "Download",
          // `.icon-btn` is only ever icon-only elsewhere, so it never had to set
          // font-size or strip the anchor's default underline — both of which
          // `.btn` (see its own doc comment) already accounts for, but this
          // button deliberately isn't a `.btn` since it should stay borderless.
          style: "gap:6px; padding:9px 14px; border-radius:20px; font-size:13px; text-decoration:none;"
        },
        `${icon("download", true)} Download`
      );
      const openCropOnCopy = () => {
        openCropModal({
          item: next,
          target: null,
          onDone: guard(async () => {
            const refreshed = await api.getItem(next.id);
            Object.assign(next, refreshed);
            render2(next);
            options.onChanged?.(refreshed);
            toast("New variant created");
          })
        });
      };
      const addToBoard = el("button", { class: "btn btn-filled" }, `${icon("addBoard", true)} Add to board`);
      addToBoard.addEventListener(
        "click",
        guard(async () => {
          const board2 = await pickBoard({ excludeDynamic: true });
          if (!board2) return;
          await api.bulk({ item_ids: [next.id], action: "add_to_board", board_id: board2.id });
          toast(`Added to ${board2.name}`);
        })
      );
      const remove = el("button", { class: "delete-link", type: "button" });
      remove.textContent = "Delete";
      remove.addEventListener(
        "click",
        guard(async () => {
          if (!await confirmDialog("Move this item to the trash?", "Move to trash")) return;
          await api.deleteItem(next.id);
          options.onDeleted?.(next);
          toast("Moved to trash", "info", {
            label: "Undo",
            onClick: guard(async () => {
              await api.restoreItem(next.id);
              toast("Restored");
            })
          });
          modal.close();
        })
      );
      footer.replaceChildren(download, el("div", { class: "spacer" }), remove, addToBoard);
      const versionBlock = buildVersions(
        next,
        (updated) => {
          Object.assign(next, updated);
          render2(next);
          options.onChanged?.(updated);
        },
        openCropOnCopy
      );
      const recLabel = el("p", { style: "font-size:12.5px; color:var(--color-text-muted); margin-bottom:6px;" });
      recLabel.textContent = "More like this";
      const recStrip = el("div", { class: "rec-strip" });
      infoPane.replaceChildren(heading, meta, description, tagRow, versionBlock, recLabel, recStrip);
      api.recommendations(next.id).then((recommended) => {
        if (current2.id !== next.id) return;
        if (!recommended.length) {
          recLabel.textContent = "No related items yet \u2014 tag a few more and they will show up here.";
          return;
        }
        for (const rec of recommended) {
          const thumb = el("img", { src: rec.urls.thumb, alt: rec.title ?? "" });
          thumb.addEventListener("click", () => render2(rec));
          recStrip.append(thumb);
        }
      }).catch(() => {
        recLabel.textContent = "Could not load recommendations.";
      });
    }
    function renderTags(container, target) {
      container.replaceChildren();
      for (const tag2 of target.tags) {
        const chip = el("span", { class: "tag-chip" });
        const color = tagColor(tag2);
        chip.style.background = color;
        chip.style.color = readableTextColor(color);
        if (tag2.link_url) {
          const link2 = el("a", { href: tag2.link_url, target: "_blank", rel: "noopener" });
          appendTagLabel(link2, tag2);
          link2.title = tag2.link_url;
          const linkIcon = el("span");
          linkIcon.innerHTML = icon("extlink", true);
          chip.append(link2, linkIcon);
        } else {
          appendTagLabel(chip, tag2);
        }
        const removeBtn = el("button", { type: "button", "aria-label": `Remove ${tag2.name}` }, "\xD7");
        removeBtn.addEventListener(
          "click",
          guard(
            () => runTagEditSerially(async () => {
              const updated = await api.patchItem(target.id, {
                tags: target.tags.filter((t) => t.id !== tag2.id).map((t) => t.name)
              });
              Object.assign(target, updated);
              renderTags(container, target);
              options.onChanged?.(updated);
            })
          )
        );
        chip.append(removeBtn);
        container.append(chip);
      }
      const addTag = el("button", { class: "chip", style: "margin-top:4px;" }, "+ tag");
      addTag.addEventListener("click", () => {
        const tagInput = new TagInput({
          chips: false,
          placeholder: "tag name",
          onPick: guard(
            (name) => runTagEditSerially(async () => {
              const updated = await api.patchItem(target.id, {
                tags: [...target.tags.map((t) => t.name), name]
              });
              Object.assign(target, updated);
              renderTags(container, target);
              options.onChanged?.(updated);
            })
          )
        });
        tagInput.element.classList.add("inline");
        addTag.replaceWith(tagInput.element);
        tagInput.focus();
        tagInput.input.addEventListener("blur", () => {
          window.setTimeout(() => {
            if (tagInput.element.isConnected) tagInput.element.replaceWith(addTag);
          }, 200);
        });
      });
      container.append(addTag);
    }
    render2(current2);
  }

  // src/components/sortable.ts
  function sortableGrid(grid, handlers) {
    let held = null;
    let dragging = false;
    let from = { x: 0, y: 0 };
    let timer = 0;
    const cardAt = (target) => {
      let node = target;
      while (node && node.parentElement !== grid) node = node.parentElement;
      return node;
    };
    const start = () => {
      if (!held || dragging) return;
      dragging = true;
      held.classList.add("sortable-ghost");
      handlers.onStart();
    };
    const move = (event) => {
      if (!held) return;
      const far = Math.hypot(event.clientX - from.x, event.clientY - from.y) > 8;
      if (!dragging) {
        if (event.pointerType === "touch") {
          if (far) stop();
          return;
        }
        if (!far) return;
        start();
      }
      const over = cardAt(document.elementFromPoint(event.clientX, event.clientY));
      if (over && over !== held) {
        const after = Boolean(held.compareDocumentPosition(over) & Node.DOCUMENT_POSITION_FOLLOWING);
        grid.insertBefore(held, after ? over.nextSibling : over);
      }
    };
    const stop = () => {
      window.clearTimeout(timer);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      if (dragging) {
        held?.classList.remove("sortable-ghost");
        const swallow = (event) => {
          event.stopPropagation();
          event.preventDefault();
        };
        grid.addEventListener("click", swallow, { capture: true, once: true });
        window.setTimeout(() => grid.removeEventListener("click", swallow, { capture: true }), 50);
        handlers.onEnd(true);
      }
      held = null;
      dragging = false;
    };
    const down = (event) => {
      if (event.button !== 0 || event.target.closest("button")) return;
      held = cardAt(event.target);
      if (!held) return;
      from = { x: event.clientX, y: event.clientY };
      if (event.pointerType === "touch") timer = window.setTimeout(start, 350);
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", stop);
      window.addEventListener("pointercancel", stop);
    };
    const noNativeDrag = (event) => event.preventDefault();
    const noScroll = (event) => {
      if (dragging) event.preventDefault();
    };
    grid.addEventListener("pointerdown", down);
    grid.addEventListener("dragstart", noNativeDrag);
    grid.addEventListener("touchmove", noScroll, { passive: false });
    return () => {
      stop();
      grid.removeEventListener("pointerdown", down);
      grid.removeEventListener("dragstart", noNativeDrag);
      grid.removeEventListener("touchmove", noScroll);
    };
  }

  // src/components/searchBar.ts
  var SWATCHES = [
    { name: "red", hex: "#e63946" },
    { name: "orange", hex: "#f4a261" },
    { name: "gold", hex: "#e9c46a" },
    { name: "green", hex: "#588157" },
    { name: "teal", hex: "#2a9d8f" },
    { name: "blue", hex: "#457b9d" },
    { name: "purple", hex: "#6d597a" },
    { name: "black", hex: "#2b2b2b" }
  ];
  var ORIENTATIONS = ["portrait", "landscape", "square"];
  var TOKEN_PATTERN = /-?(tag|color|orientation):!?("[^"]+"|\S+)/gi;
  var SORT_LABELS = {
    random: "Random",
    added_at: "Date added",
    dimensions: "Dimensions",
    filesize: "File size",
    title: "Alphabetical"
  };
  var SearchBar = class {
    constructor(options) {
      this.options = options;
      this.sort = options.initialSort ?? "added_at";
      this.input = el("input", {
        type: "search",
        placeholder: "Search your collection\u2026 try tag:landscape"
      });
      if (options.initialValue) this.input.value = options.initialValue;
      const inputWrap = el("div", { class: "search-input-wrap" }, icon("search", true));
      inputWrap.append(this.input);
      const sortSelect = createSelect(
        Object.entries(SORT_LABELS).map(([value, label]) => ({ value, label })),
        this.sort,
        (value) => {
          this.sort = value;
          this.emit();
        },
        { ariaLabel: "Sort" }
      );
      this.sortSelect = sortSelect;
      const row = el("div", { class: "search-row" });
      row.append(inputWrap, sortSelect.element);
      this.tagFilter = el("input", {
        type: "text",
        class: "dropdown-search",
        placeholder: "Filter tags\u2026"
      });
      this.tagList = el("div", { class: "dropdown-tags" });
      const swatchRow = el("div", { class: "swatch-row" });
      for (const swatch of SWATCHES) {
        const dot = el("span", { class: "swatch", title: swatch.name });
        dot.dataset.color = swatch.name;
        dot.style.background = swatch.hex;
        dot.addEventListener("click", () => this.toggleToken("color", swatch.name));
        swatchRow.append(dot);
      }
      this.swatchRow = swatchRow;
      const orientRow = el("div", { class: "chip-row" });
      for (const orientation2 of ORIENTATIONS) {
        const chip = el("span", { class: "chip" });
        chip.dataset.orientation = orientation2;
        chip.textContent = orientation2[0].toUpperCase() + orientation2.slice(1);
        chip.addEventListener("click", () => this.toggleToken("orientation", orientation2));
        orientRow.append(chip);
      }
      this.orientRow = orientRow;
      this.dropdown = el("div", { class: "filter-dropdown" });
      const colorSection = el("div", { class: "dropdown-section" }, '<span class="fg-label">Color</span>');
      colorSection.append(swatchRow);
      const orientSection = el(
        "div",
        { class: "dropdown-section", style: "margin-bottom:0;" },
        '<span class="fg-label">Orientation</span>'
      );
      orientSection.append(orientRow);
      this.dropdown.append(
        this.tagFilter,
        this.tagList,
        el("div", { class: "dropdown-divider" }),
        colorSection,
        orientSection
      );
      const container = el("div", { class: "search-filter-container" });
      container.append(row, this.dropdown);
      this.element = el("div", { class: "filterbar" });
      this.element.append(container);
      this.input.addEventListener("focus", () => {
        this.dropdown.classList.add("open");
        this.renderTags();
      });
      document.addEventListener("click", (event) => {
        if (!container.contains(event.target)) this.dropdown.classList.remove("open");
      });
      this.tagFilter.addEventListener("input", () => this.renderTags());
      let debounceTimer;
      this.input.addEventListener("input", () => {
        window.clearTimeout(debounceTimer);
        debounceTimer = window.setTimeout(() => this.emit(), 250);
      });
      this.input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          window.clearTimeout(debounceTimer);
          this.emit();
        }
      });
      this.syncChipStates();
    }
    element;
    input;
    dropdown;
    tagList;
    tagFilter;
    swatchRow;
    orientRow;
    /** Guards against an older suggestion response overwriting a newer one. */
    suggestRequest = 0;
    sort;
    sortSelect;
    get value() {
      return this.input.value;
    }
    setValue(query) {
      this.input.value = query;
      this.emit();
    }
    /** Programmatic sort change (e.g. "Surprise me" forcing Random) — updates
     * the dropdown to match but, like `initialValue`, does not itself fire
     * `onChange`; the caller decides when to reload. */
    setSort(sort) {
      this.sort = sort;
      this.sortSelect.setValue(sort);
    }
    emit() {
      this.options.onChange(this.input.value.trim(), this.sort);
      this.syncChipStates();
    }
    /** True only for a *positive* match — a negated token (excluding this
     * value) is not "this value is selected", which is what every current
     * caller (chip/swatch highlighting) means by "active". */
    hasToken(key, value) {
      return this.tokens(key).some((t) => !t.negated && t.value === value.toLowerCase());
    }
    tokens(key) {
      const matches2 = this.input.value.matchAll(new RegExp(`(-)?${key}:(!)?("[^"]+"|\\S+)`, "gi"));
      return Array.from(matches2, (m) => ({
        value: m[3].replace(/"/g, "").toLowerCase(),
        negated: Boolean(m[1] || m[2])
      }));
    }
    /**
     * Toggle a token and rewrite the bar canonically: tokens first, free text
     * last, no duplicates.
     *
     * Appending and string-replacing in place (the obvious approach) drifts —
     * `tag:a foo tag:b` and `foo tag:a tag:b` are the same filter but look
     * different, and removing a token by substring can eat part of another one.
     * Rebuilding from the parsed state means the bar always reads the same way for
     * the same filter.
     */
    toggleToken(key, value) {
      const state = {
        tag: this.tokens("tag"),
        color: this.tokens("color"),
        orientation: this.tokens("orientation")
      };
      const list = state[key];
      const needle = value.toLowerCase();
      const index = list.findIndex((t) => !t.negated && t.value === needle);
      if (index >= 0) list.splice(index, 1);
      else list.push({ value: needle, negated: false });
      const freeText = this.input.value.replace(TOKEN_PATTERN, " ").split(/\s+/).filter(Boolean).join(" ");
      const format = (tokenKey, t) => {
        const prefix = t.negated ? "-" : "";
        const val = t.value.includes(" ") ? `"${t.value}"` : t.value;
        return `${prefix}${tokenKey}:${val}`;
      };
      const tokens = [
        ...state.tag.map((t) => format("tag", t)),
        ...state.color.map((t) => format("color", t)),
        ...state.orientation.map((t) => format("orientation", t))
      ];
      this.input.value = [...tokens, freeText].filter(Boolean).join(" ");
      this.emit();
    }
    /** Keeps every chip and swatch in step with whatever the bar currently says. */
    syncChipStates() {
      this.tagList.querySelectorAll(".chip[data-tag]").forEach((chip) => {
        chip.classList.toggle("active", this.hasToken("tag", chip.dataset.tag ?? ""));
      });
      this.swatchRow?.querySelectorAll(".swatch").forEach((dot) => {
        dot.classList.toggle("active", this.hasToken("color", dot.dataset.color ?? ""));
      });
      this.orientRow?.querySelectorAll(".chip").forEach((chip) => {
        chip.classList.toggle("active", this.hasToken("orientation", chip.dataset.orientation ?? ""));
      });
    }
    /**
     * Filtering goes through the suggestion endpoint rather than a substring test
     * over the cached list, so the dropdown tolerates typos, accents and word
     * order exactly like every other tag field — "hinata" and "shoyo" both surface
     * "Shōyō Hinata", and neither would have matched a naive `includes`.
     */
    renderTags() {
      const needle = this.tagFilter.value.trim();
      const requestId = ++this.suggestRequest;
      void api.suggestTags(needle, 60).then((matching) => {
        if (requestId !== this.suggestRequest) return;
        this.paintTags(matching);
      }).catch(() => this.paintTags(store.tags.map((tag2) => ({ ...tag2, usage_count: 0 }))));
    }
    /**
     * Graph rules gate one category behind another — e.g. a rule with
     * to=Character, via=Show means Character tags have nothing to do with the
     * search until a Show tag is already part of the query, and even then only
     * the Characters actually connected to *that* Show are worth offering, not
     * every Character in the collection. Same rule the tag graph visualization
     * uses to suppress a redundant edge; here it suppresses a premature
     * suggestion instead.
     */
    applyGraphGating(matching) {
      if (!store.graphRules.length) return matching;
      const selectedTags = this.tokens("tag").filter((t) => !t.negated).map((t) => store.tags.find((tag2) => tag2.slug === t.value)).filter((t) => Boolean(t));
      return matching.filter((tag2) => {
        const categoryId = tag2.category?.id;
        if (categoryId == null) return true;
        const gatingRules = store.graphRules.filter((rule2) => rule2.to_category.id === categoryId);
        if (!gatingRules.length) return true;
        const activeRule = gatingRules.find(
          (rule2) => selectedTags.some((selected) => selected.category?.id === rule2.via_category.id)
        );
        if (!activeRule) return false;
        const viaTagIds = selectedTags.filter((selected) => selected.category?.id === activeRule.via_category.id).map((selected) => selected.id);
        return viaTagIds.some((viaId) => store.isConnected(viaId, tag2.id));
      });
    }
    /**
     * Grouped by supercategory (Character, Show, Media type, …) rather than one
     * flat list, so a collection with a few hundred tags stays scannable. Tags
     * with no category fall into "Uncategorized", kept last so it reads as the
     * leftover bucket rather than competing with named categories for attention.
     */
    paintTags(rawMatching) {
      const matching = this.applyGraphGating(rawMatching);
      this.tagList.replaceChildren();
      if (!matching.length) {
        const empty = el("span", { class: "hint" });
        empty.textContent = !store.tags.length ? "No tags yet." : rawMatching.length ? "Some tags are hidden until a related tag is selected (e.g. pick a Show to see its Characters)." : "No tags match.";
        this.tagList.append(empty);
        return;
      }
      const UNCATEGORIZED = "\uFFFF:uncategorized";
      const groups = /* @__PURE__ */ new Map();
      for (const tag2 of matching) {
        const key = tag2.category ? `${tag2.category.position}:${tag2.category.slug}` : UNCATEGORIZED;
        const label = tag2.category?.name ?? "Uncategorized";
        if (!groups.has(key)) groups.set(key, { label, tags: [] });
        groups.get(key).tags.push(tag2);
      }
      for (const key of [...groups.keys()].sort()) {
        const group = groups.get(key);
        const header = el("span", { class: "dropdown-tag-group-label" });
        header.textContent = group.label;
        const row = el("div", { class: "chip-row" });
        for (const tag2 of group.tags) {
          const chip = el("span", { class: "chip" });
          chip.dataset.tag = tag2.slug;
          chip.textContent = tag2.name;
          chip.classList.toggle("active", this.hasToken("tag", tag2.slug));
          chip.addEventListener("click", () => this.toggleToken("tag", tag2.slug));
          row.append(chip);
        }
        this.tagList.append(header, row);
      }
    }
  };

  // src/components/tagsCheckboxDropdown.ts
  function createTagsCheckboxDropdown(initialItems, initialValues, onChange2, opts = {}) {
    let items = [...initialItems];
    let selected = new Set(initialValues);
    const trigger = el("button", { type: "button", class: "custom-select" });
    trigger.setAttribute("aria-haspopup", "true");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-label", opts.ariaLabel ?? "Tags");
    const labelSpan = el("span", { class: "custom-select-label" });
    const chevron = el("span", { class: "custom-select-chevron" });
    chevron.setAttribute("aria-hidden", "true");
    trigger.append(labelSpan, chevron);
    const setLabel = () => {
      labelSpan.textContent = selected.size ? `Tags (${selected.size})` : "Tags";
    };
    setLabel();
    function renderPanel(panel) {
      panel.replaceChildren();
      if (!items.length) {
        const empty = el("p", { class: "hint", style: "padding: var(--space-2);" });
        empty.textContent = opts.emptyMessage ?? "No tags exist yet.";
        panel.append(empty);
        return;
      }
      const list = el("div", { class: "action-menu-checkbox-list" });
      for (const item2 of items) {
        const row = el("label", { class: "action-menu-item action-menu-checkbox" });
        const checkbox = el("input", { type: "checkbox", value: String(item2.id) });
        checkbox.checked = selected.has(item2.id);
        checkbox.addEventListener("change", () => {
          if (checkbox.checked) selected.add(item2.id);
          else selected.delete(item2.id);
          setLabel();
          onChange2?.(Array.from(selected));
        });
        row.append(checkbox, document.createTextNode(item2.name));
        list.append(row);
      }
      panel.append(list);
    }
    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      if (isActionMenuOpenFor(trigger)) {
        closeActionMenu();
        return;
      }
      openActionMenu({
        trigger,
        align: "left",
        matchTriggerWidth: true,
        ariaLabel: opts.ariaLabel ?? "Tags",
        renderContent: renderPanel
      });
    });
    return {
      element: trigger,
      getValues: () => Array.from(selected),
      setValues: (ids) => {
        selected = new Set(ids);
        setLabel();
      },
      setItems: (newItems) => {
        items = [...newItems];
        const validIds = new Set(items.map((item2) => item2.id));
        selected = new Set([...selected].filter((id2) => validIds.has(id2)));
        setLabel();
        if (isActionMenuOpenFor(trigger)) closeActionMenu();
      }
    };
  }

  // src/views/boardDetail.ts
  function renderBoardDetail(root, boardId) {
    const section = el("section", { class: "view active" });
    const header = el("div", { class: "board-header" });
    const titleBlock = el("div");
    const title = el("h2", { class: "view-title", style: "margin-bottom:2px;" });
    const subtitle = el("p", { class: "view-desc", style: "margin-bottom:0;" });
    titleBlock.append(title, subtitle);
    const printBtn = el(
      "button",
      { class: "icon-btn print-keep", title: "Print board index", "aria-label": "Print board index" },
      icon("quote", true)
    );
    const settingsBtn = el(
      "button",
      { class: "icon-btn", title: "Board settings", "aria-label": "Board settings" },
      icon("sliders", true)
    );
    const headerActions = el("div", { class: "row-actions" });
    headerActions.append(printBtn, settingsBtn);
    header.append(titleBlock, headerActions);
    const subboardTabs = el("div", { class: "subboard-tabs" });
    const bulkBar = el("div", { class: "bulk-toolbar" });
    const bulkCount = el("span");
    const bulkTag = el("button", {}, "Add tag");
    const bulkBoard = el("button", {}, "Add to board");
    const bulkDelete = el("button", {}, "Delete");
    const bulkClear = el("button", {}, "Clear");
    bulkBar.append(bulkCount, bulkTag, bulkBoard, bulkDelete, bulkClear);
    let query = "";
    let sort = "added_at";
    const searchBar = new SearchBar({
      initialSort: sort,
      onChange: (nextQuery, nextSort) => {
        query = nextQuery;
        sort = nextSort;
        void grid.reload();
      }
    });
    section.append(header, subboardTabs, searchBar.element, bulkBar);
    root.replaceChildren(section);
    let board2 = null;
    let activeSubboard = null;
    let sortable = null;
    const selected = /* @__PURE__ */ new Set();
    function syncBulk() {
      bulkCount.textContent = `${selected.size} selected`;
      bulkBar.classList.toggle("active", selected.size > 0);
      grid.gridElement.classList.toggle("selecting", selected.size > 0);
    }
    function clearSelection() {
      selected.clear();
      grid.gridElement.querySelectorAll(".card.selected").forEach((c) => c.classList.remove("selected"));
      syncBulk();
    }
    const grid = new Grid({
      minColumnWidth: 190,
      withSelect: true,
      isSelecting: () => selected.size > 0,
      infiniteScroll: store.settings?.["collection.infinite_scroll"] !== false,
      emptyMessage: "This board is empty.",
      menuActions: [
        { action: "avatar", label: "Set as avatar" },
        { action: "banner", label: "Set as banner" },
        { action: "board_cover", label: "Set as this board's cover" },
        { action: "tags", label: "Edit tags", icon: "tag", dividerBefore: true },
        { action: "add_to_board", label: "Add to board", icon: "addBoard" },
        { action: "delete", label: "Delete photo", icon: "trash", danger: true }
      ],
      fetchPage: (cursor) => api.listItems({
        board: boardId,
        q: query,
        sort,
        cursor,
        ...activeSubboard ? { subboard_tag: [activeSubboard] } : {}
      }),
      onOpen: (item2) => openItemModal(item2, { siblings: grid.items, onDeleted: (i) => grid.removeItem(i.id) }),
      onToggleSelect: (item2, isSelected) => {
        if (isSelected) selected.add(item2.id);
        else selected.delete(item2.id);
        syncBulk();
      },
      onMenuAction: (action, item2) => {
        if (action === "avatar" || action === "banner" || action === "board_cover") {
          openCropModal({
            item: item2,
            target: action,
            ...action === "board_cover" ? { boardId } : {},
            onDone: guard(async () => {
              if (action === "board_cover") toast("Board cover updated");
              else {
                await store.loadSettings();
                toast(action === "avatar" ? "Avatar updated" : "Banner updated");
              }
              await refreshHeader();
            })
          });
          return;
        }
        if (action === "tags") {
          openTagsEditorModal(item2, (updated) => {
            const index = grid.items.findIndex((i) => i.id === updated.id);
            if (index >= 0) grid.items[index] = updated;
          });
          return;
        }
        if (action === "add_to_board") {
          void guard(async () => {
            const target = await pickBoard({ excludeDynamic: true });
            if (!target) return;
            await api.bulk({ item_ids: [item2.id], action: "add_to_board", board_id: target.id });
            toast(`Added to ${target.name}`);
          })();
          return;
        }
        if (action === "delete") {
          void guard(async () => {
            if (!await confirmDialog(`Move "${item2.title ?? "this photo"}" to the trash?`, "Move to trash")) return;
            await api.deleteItem(item2.id);
            grid.removeItem(item2.id);
            toast("Moved to trash", "info", {
              label: "Undo",
              onClick: guard(async () => {
                await api.restoreItem(item2.id);
                void grid.reload();
                toast("Restored");
              })
            });
          })();
        }
      }
    });
    section.append(grid.element);
    bulkClear.addEventListener("click", clearSelection);
    bulkTag.addEventListener(
      "click",
      guard(async () => {
        const tags = await promptTags("Tag selected items");
        if (!tags) return;
        await api.bulk({ item_ids: [...selected], action: "tag", tags });
        await store.loadTags();
        clearSelection();
        await grid.reload();
        toast("Tags added");
      })
    );
    bulkBoard.addEventListener(
      "click",
      guard(async () => {
        const target = await pickBoard({ excludeDynamic: true });
        if (!target) return;
        await api.bulk({ item_ids: [...selected], action: "add_to_board", board_id: target.id });
        clearSelection();
        toast(`Added to ${target.name}`);
      })
    );
    bulkDelete.addEventListener(
      "click",
      guard(async () => {
        if (!await confirmDialog(`Move ${selected.size} item(s) to the trash?`, "Move to trash")) return;
        const ids = [...selected];
        await api.bulk({ item_ids: ids, action: "delete" });
        ids.forEach((id2) => grid.removeItem(id2));
        clearSelection();
        toast(`Moved ${ids.length} item(s) to trash`, "info", {
          label: "Undo",
          onClick: guard(async () => {
            await api.bulk({ item_ids: ids, action: "restore" });
            void grid.reload();
            toast("Restored");
          })
        });
      })
    );
    async function refreshHeader() {
      board2 = await api.getBoard(boardId);
      title.textContent = board2.name;
      subtitle.textContent = `${board2.description ? `${board2.description} \xB7 ` : ""}${board2.item_count} pins \xB7 ${board2.is_dynamic ? "dynamic" : "hand-picked"}`;
      renderSubboardTabs();
      setupDragging();
    }
    function renderSubboardTabs() {
      subboardTabs.replaceChildren();
      const all = el("span", { class: `chip${activeSubboard === null ? " active" : ""}` });
      all.textContent = "All";
      all.addEventListener("click", () => {
        activeSubboard = null;
        renderSubboardTabs();
        void grid.reload();
      });
      subboardTabs.append(all);
      for (const tag2 of board2?.subboard_tags ?? []) {
        const chip = el("span", { class: `chip${activeSubboard === tag2.id ? " active" : ""}` });
        chip.textContent = tag2.name;
        chip.addEventListener("click", () => {
          activeSubboard = activeSubboard === tag2.id ? null : tag2.id;
          renderSubboardTabs();
          void grid.reload();
        });
        subboardTabs.append(chip);
      }
      const add = el("span", {
        class: "chip",
        style: "opacity:.6;",
        title: "Activate a tag as a subboard",
        "aria-label": "Activate a tag as a subboard"
      });
      add.textContent = "+";
      add.addEventListener("click", () => openSubboardPicker());
      subboardTabs.append(add);
    }
    function openSubboardPicker() {
      void api.boardTags(boardId).then((tags) => {
        const active = new Set((board2?.subboard_tags ?? []).map((t) => t.id));
        openTagToggleModal(tags, active, async (tag2, enabled) => {
          await api.setSubboardTag(boardId, tag2.id, enabled);
          await refreshHeader();
        });
      });
    }
    function setupDragging() {
      sortable?.();
      sortable = null;
      if (!board2 || board2.is_dynamic) return;
      sortable = sortableGrid(grid.gridElement, {
        onStart: () => grid.gridElement.classList.add("dragging"),
        onEnd: guard(async (moved) => {
          grid.gridElement.classList.remove("dragging");
          const order = grid.syncOrderFromDom();
          if (!moved) return;
          await api.setBoardItems(boardId, order);
          toast("Arrangement saved");
        })
      });
    }
    settingsBtn.addEventListener("click", () => {
      if (board2) openBoardSettingsModal(board2, refreshHeader, () => navigate({ view: "boards", sub: "organized" }));
    });
    printBtn.addEventListener(
      "click",
      guard(async () => {
        const citation = await api.boardCitation(boardId);
        const byId = new Map(citation.entries.map((entry) => [entry.item_id, entry]));
        const blocks = [];
        for (const card of Array.from(grid.gridElement.children)) {
          const id2 = Number(card.dataset.itemId);
          const entry = byId.get(id2);
          if (!entry) continue;
          const block = el("div", { class: "print-citation-block" });
          const lines = [entry.title || "Untitled"];
          if (entry.artist) lines.push(`Artist/Creator: ${entry.artist}`);
          if (entry.creation_date) lines.push(`Added: ${entry.creation_date}`);
          if (entry.source) lines.push(`Source: ${entry.source}`);
          block.innerHTML = lines.map((line) => `<div>${line}</div>`).join("");
          card.append(block);
          blocks.push(block);
        }
        grid.gridElement.classList.add("print-citations");
        const cleanup = () => {
          grid.gridElement.classList.remove("print-citations");
          blocks.forEach((b) => b.remove());
          window.removeEventListener("afterprint", cleanup);
        };
        window.addEventListener("afterprint", cleanup);
        window.print();
      })
    );
    void refreshHeader().then(() => grid.reload()).catch((error) => {
      if (error instanceof ApiError && error.status === 404) {
        renderErrorView(section, {
          title: "Board not found",
          message: "This board doesn't exist \u2014 it may have been deleted.",
          action: { label: "Back to boards", onClick: () => navigate({ view: "boards", sub: "organized" }) }
        });
        return;
      }
      toast(error instanceof Error ? error.message : String(error), "error");
    });
    return () => {
      sortable?.();
      grid.destroy();
    };
  }
  function openTagToggleModal(tags, active, onToggle) {
    const modal = openModal({ maxWidth: "380px", title: "Subboard tags" });
    const hint = el("p", { class: "hint" });
    hint.textContent = "Activating a tag adds a tab that filters this board down to items carrying it.";
    const list = el("div", { class: "checkbox-list", style: "margin-top:12px;" });
    for (const tag2 of tags) {
      const row = el("div", { style: "display:flex; align-items:center; gap:8px;" });
      const onToggleChange = guard(async (checked) => {
        await onToggle(tag2, checked);
      });
      const rowSwitch = toggleSwitch(active.has(tag2.id), onToggleChange, tag2.name);
      row.append(rowSwitch.element, document.createTextNode(tag2.name));
      list.append(row);
    }
    if (!tags.length) {
      const empty = el("p", { class: "hint" });
      empty.textContent = "No tags on this board's items yet.";
      list.append(empty);
    }
    modal.body.append(hint, list);
    appendModalCloseButton(modal, "Close");
  }
  function openBoardSettingsModal(board2, onSaved, onDeleted) {
    const modal = openModal({ className: "simple-modal-body", maxWidth: "440px", title: "Board settings" });
    let current2 = board2;
    const nameLabel = el("label");
    nameLabel.textContent = "Name";
    const nameInput = el("input", { type: "text" });
    nameInput.value = current2.name;
    const descLabel = el("label");
    descLabel.textContent = "Description";
    const descInput = el("textarea");
    descInput.value = current2.description ?? "";
    const saveDetails = guard(async () => {
      const name = nameInput.value.trim();
      if (!name) {
        toast("A board needs a name", "error");
        nameInput.value = current2.name;
        return;
      }
      current2 = await api.patchBoard(current2.id, { name, description: descInput.value.trim() || null });
      await onSaved();
      toast("Saved");
    });
    nameInput.addEventListener("change", saveDetails);
    descInput.addEventListener("change", saveDetails);
    let queryBlock = null;
    if (board2.is_dynamic) {
      queryBlock = el("div", { style: "margin-top:14px;" });
      const queryLabel = el("label");
      queryLabel.textContent = "Saved-search filters";
      const modeLabel = el("label", { style: "margin-top:10px;" });
      modeLabel.textContent = "Match";
      const tagsLabel = el("label", { style: "margin-top:10px;" });
      tagsLabel.textContent = "Tags";
      const checkedIds = new Set(board2.query_tags.map((t) => t.id));
      const tagsDropdown = createTagsCheckboxDropdown(
        store.tags.map((tag2) => ({ id: tag2.id, name: tag2.name })),
        [...checkedIds],
        () => void saveQuery(),
        { emptyMessage: "No tags exist yet." }
      );
      const saveQuery = guard(async () => {
        const tagIds = tagsDropdown.getValues();
        if (!tagIds.length) {
          toast("Pick at least one tag \u2014 a saved-search board with no tags matches nothing", "error");
          return;
        }
        const matchMode = modeSelect.getValue();
        current2 = await api.patchBoard(current2.id, {
          query_tags: tagIds.map((id2) => ({ tag_id: id2, match_mode: matchMode }))
        });
        await onSaved();
        toast("Saved");
      });
      const modeSelect = createSelect(
        [
          { value: "any", label: "Any of these tags (OR)" },
          { value: "all", label: "All of these tags (AND)" }
        ],
        board2.match_mode,
        () => void saveQuery(),
        { ariaLabel: "Match" }
      );
      queryBlock.append(queryLabel, modeLabel, modeSelect.element, tagsLabel, tagsDropdown.element);
      void store.loadTags().then(() => {
        tagsDropdown.setItems(store.tags.map((tag2) => ({ id: tag2.id, name: tag2.name })));
      });
    }
    modal.body.append(nameLabel, nameInput, descLabel, descInput);
    if (queryBlock) modal.body.append(queryBlock);
    const deleteBtn = el("button", { class: "delete-link", type: "button" });
    deleteBtn.textContent = "Delete board";
    deleteBtn.addEventListener(
      "click",
      guard(async () => {
        const confirmed = await confirmDialog(
          `Delete the board "${current2.name}"? The images in it are not deleted \u2014 only the board.`,
          "Delete board"
        );
        if (!confirmed) return;
        await api.deleteBoard(current2.id);
        modal.close();
        onDeleted();
        toast("Board deleted");
      })
    );
    modal.footer.append(deleteBtn);
    appendModalCloseButton(modal, "Close");
  }

  // src/components/boardModal.ts
  function openBoardCreateModal(onCreated) {
    const modal = openModal({ maxWidth: "420px", title: "New board" });
    const nameLabel = el("label");
    nameLabel.textContent = "Name";
    const nameInput = el("input", {
      type: "text",
      name: "name",
      placeholder: "e.g. Studies & Palettes"
    });
    const descLabel = el("label");
    descLabel.textContent = "Description";
    const descInput = el("textarea", { name: "description", rows: "2" });
    const dynamicRow = el("div", { class: "field-row", style: "margin-top:14px;" });
    const dynamicLabel = el("span");
    dynamicLabel.textContent = "Saved-search board";
    const dynamicSwitch = toggleSwitch(false, void 0, "Saved-search board");
    const dynamicToggle = dynamicSwitch.input;
    dynamicRow.append(dynamicLabel, dynamicSwitch.element);
    const dynamicHint = el("p", { class: "hint" });
    dynamicHint.textContent = "A saved-search board has no fixed contents: it always shows every item carrying the tags you pick, and updates itself as you tag things.";
    const queryBlock = el("div");
    queryBlock.hidden = true;
    const modeLabel = el("label");
    modeLabel.textContent = "Match";
    const modeSelect = createSelect(
      [
        { value: "any", label: "Any of these tags (OR)" },
        { value: "all", label: "All of these tags (AND)" }
      ],
      "any",
      void 0,
      { ariaLabel: "Match" }
    );
    const tagsLabel = el("label");
    tagsLabel.textContent = "Tags";
    const tagsDropdown = createTagsCheckboxDropdown(
      store.tags.map((tag2) => ({ id: tag2.id, name: tag2.name })),
      [],
      void 0,
      { emptyMessage: "No tags exist yet, so a saved-search board would be empty." }
    );
    queryBlock.append(modeLabel, modeSelect.element, tagsLabel, tagsDropdown.element);
    dynamicToggle.addEventListener("change", () => {
      queryBlock.hidden = !dynamicToggle.checked;
    });
    const create = el("button", { class: "btn btn-filled" });
    create.textContent = "Create board";
    modal.body.append(nameLabel, nameInput, descLabel, descInput, dynamicRow, dynamicHint, queryBlock);
    appendModalActions(modal, create);
    nameInput.focus();
    void store.loadTags().then(() => {
      tagsDropdown.setItems(store.tags.map((tag2) => ({ id: tag2.id, name: tag2.name })));
    });
    create.addEventListener(
      "click",
      guardForm(modal.body, async () => {
        const name = nameInput.value.trim();
        if (!name) {
          toast("A board needs a name", "error");
          return;
        }
        const isDynamic = dynamicToggle.checked;
        const tagIds = tagsDropdown.getValues();
        if (isDynamic && !tagIds.length) {
          toast("Pick at least one tag \u2014 a saved-search board with no tags matches nothing", "error");
          return;
        }
        create.disabled = true;
        try {
          await api.createBoard({
            name,
            description: descInput.value.trim() || null,
            is_dynamic: isDynamic,
            query_tags: isDynamic ? tagIds.map((id2) => ({ tag_id: id2, match_mode: modeSelect.getValue() })) : []
          });
          modal.close();
          onCreated();
          toast("Board created");
        } finally {
          create.disabled = false;
        }
      })
    );
  }

  // src/views/boards.ts
  function renderBoardsView(root, sub) {
    const section = el("section", { class: "view active" });
    const header = el("div", { class: "profile-header" });
    const banner = el("div", { class: "profile-banner" });
    const avatarWrap = el("div", { class: "profile-avatar-wrap" });
    const avatar = el("div", { class: "profile-avatar" });
    avatarWrap.append(avatar);
    const name = el("h2", { class: "profile-name" });
    const description = el("p", { class: "profile-desc" });
    header.append(banner, avatarWrap, name, description);
    const unorganized = el("div", { class: "subview" });
    const organized = el("div", { class: "subview" });
    section.append(header, unorganized, organized);
    root.replaceChildren(section);
    function applySub(next) {
      unorganized.classList.toggle("active", next === "unorganized");
      organized.classList.toggle("active", next === "organized");
      if (next === "unorganized") void grid.reload().catch((error) => toast(String(error), "error"));
    }
    function renderProfile() {
      const settings = store.settings;
      name.textContent = settings?.["profile.display_name"] ?? "Art Archive";
      description.textContent = settings?.["profile.description"] || "";
      banner.style.background = settings?.["profile.banner_url"] ? `url(${settings["profile.banner_url"]}) center/cover` : "linear-gradient(120deg, #6d597a, #457b9d, #264653)";
      avatar.style.background = settings?.["profile.avatar_url"] ? `url(${settings["profile.avatar_url"]}) center/cover` : "linear-gradient(135deg, #3a5a40, #588157)";
    }
    const pendingQuery = sessionStorage.getItem("artboard.pendingQuery") ?? "";
    sessionStorage.removeItem("artboard.pendingQuery");
    const initialQuery = pendingQuery || store.lastUnorganizedQuery;
    let query = initialQuery;
    let sort = "random";
    const searchBar = new SearchBar({
      initialSort: sort,
      initialValue: initialQuery,
      onChange: (nextQuery, nextSort) => {
        query = nextQuery;
        sort = nextSort;
        store.lastUnorganizedQuery = nextQuery;
        void grid.reload().catch((error) => toast(String(error), "error"));
      }
    });
    const bulkBar = el("div", { class: "bulk-toolbar" });
    const bulkCount = el("span");
    const bulkTag = el("button", {}, "Add tag");
    const bulkBoard = el("button", {}, "Add to board");
    const bulkDelete = el("button", {}, "Delete");
    const bulkClear = el("button", {}, "Clear");
    bulkBar.append(bulkCount, bulkTag, bulkBoard, bulkDelete, bulkClear);
    const BULK_MODE_KEY = "pineart.bulkSelectMode.unorganized";
    let bulkMode = sessionStorage.getItem(BULK_MODE_KEY) === "1";
    function setBulkMode(active) {
      bulkMode = active;
      try {
        if (active) sessionStorage.setItem(BULK_MODE_KEY, "1");
        else sessionStorage.removeItem(BULK_MODE_KEY);
      } catch {
      }
    }
    const selected = /* @__PURE__ */ new Set();
    function syncBulk() {
      bulkCount.textContent = `${selected.size} selected`;
      bulkBar.classList.toggle("active", bulkMode);
      grid.gridElement.classList.toggle("selecting", bulkMode);
    }
    function clearSelection() {
      selected.clear();
      grid.gridElement.querySelectorAll(".card.selected").forEach((c) => c.classList.remove("selected"));
      setBulkMode(false);
      syncBulk();
    }
    const grid = new Grid({
      minColumnWidth: 190,
      withSelect: true,
      infiniteScroll: store.settings?.["collection.infinite_scroll"] !== false,
      // Bulk mode itself gates opening an image, not merely "something is
      // selected" — otherwise deselecting the last item (or restoring the mode
      // after a refresh, before anything is re-selected) would let a plain
      // click open the photo instead of selecting it.
      isSelecting: () => bulkMode,
      emptyMessage: "No items match this search.",
      // Same action set as the board detail's ⋮ menu (minus "set as this
      // board's cover", which only makes sense inside one) — one menu learned
      // once and found everywhere, rather than the Feed's cards offering fewer
      // per-item actions than a board's do.
      menuActions: [
        { action: "avatar", label: "Set as avatar" },
        { action: "banner", label: "Set as banner" },
        { action: "tags", label: "Edit tags", icon: "tag", dividerBefore: true },
        { action: "add_to_board", label: "Add to board", icon: "addBoard" },
        { action: "delete", label: "Delete photo", icon: "trash", danger: true }
      ],
      // Random isn't a real backend sort key — it's the separate `random` flag.
      // The backend hands back a seeded shuffle whose `next_cursor` carries that
      // seed forward, so passing `cursor` through here (not omitting it) is
      // what makes "load more"/infinite scroll continue the same shuffle
      // instead of drawing a brand new one — and therefore repeating items —
      // on every page.
      fetchPage: (cursor) => sort === "random" ? api.listItems({ q: query, random: true, cursor }) : api.listItems({ q: query, sort, cursor }),
      onOpen: (item2) => openItemModal(item2, { siblings: grid.items, onDeleted: (i) => grid.removeItem(i.id) }),
      onToggleSelect: (item2, isSelected) => {
        if (isSelected) {
          selected.add(item2.id);
          setBulkMode(true);
        } else {
          selected.delete(item2.id);
        }
        syncBulk();
      },
      onMenuAction: (action, item2) => {
        if (action === "add_to_board") {
          void guard(async () => {
            const board2 = await pickBoard({ excludeDynamic: true });
            if (!board2) return;
            await api.bulk({ item_ids: [item2.id], action: "add_to_board", board_id: board2.id });
            toast(`Added to ${board2.name}`);
          })();
          return;
        }
        if (action === "tags") {
          openTagsEditorModal(item2, (updated) => {
            const index = grid.items.findIndex((i) => i.id === updated.id);
            if (index >= 0) grid.items[index] = updated;
          });
          return;
        }
        if (action === "delete") {
          void guard(async () => {
            if (!await confirmDialog(`Move "${item2.title ?? "this photo"}" to the trash?`, "Move to trash")) return;
            await api.deleteItem(item2.id);
            grid.removeItem(item2.id);
            toast("Moved to trash", "info", {
              label: "Undo",
              onClick: guard(async () => {
                await api.restoreItem(item2.id);
                void grid.reload();
                toast("Restored");
              })
            });
          })();
          return;
        }
        openCropModal({
          item: item2,
          target: action,
          onDone: guard(async () => {
            await store.loadSettings();
            renderProfile();
            toast(action === "avatar" ? "Avatar updated" : "Banner updated");
          })
        });
      }
    });
    syncBulk();
    bulkClear.addEventListener("click", clearSelection);
    bulkTag.addEventListener(
      "click",
      guard(async () => {
        const tags = await promptTags("Tag selected items");
        if (!tags) return;
        await api.bulk({ item_ids: [...selected], action: "tag", tags });
        await store.loadTags();
        clearSelection();
        await grid.reload();
        toast("Tags added");
      })
    );
    bulkBoard.addEventListener(
      "click",
      guard(async () => {
        const board2 = await pickBoard({ excludeDynamic: true });
        if (!board2) return;
        await api.bulk({ item_ids: [...selected], action: "add_to_board", board_id: board2.id });
        clearSelection();
        toast(`Added to ${board2.name}`);
      })
    );
    bulkDelete.addEventListener(
      "click",
      guard(async () => {
        if (!await confirmDialog(`Move ${selected.size} item(s) to the trash?`, "Move to trash")) return;
        const ids = [...selected];
        await api.bulk({ item_ids: ids, action: "delete" });
        ids.forEach((id2) => grid.removeItem(id2));
        clearSelection();
        toast(`Moved ${ids.length} item(s) to trash`, "info", {
          label: "Undo",
          onClick: guard(async () => {
            await api.bulk({ item_ids: ids, action: "restore" });
            void grid.reload();
            toast("Restored");
          })
        });
      })
    );
    const surprise = el("button", { class: "btn btn-tonal" }, `${icon("shuffle", true)} Surprise me`);
    surprise.addEventListener(
      "click",
      guard(async () => {
        sort = "random";
        searchBar.setSort("random");
        await grid.reload();
      })
    );
    grid.addFooterAction(surprise);
    unorganized.append(searchBar.element, bulkBar, grid.element);
    const boardsGrid = el("div", { class: "board-grid" });
    organized.append(boardsGrid);
    const untaggedDivider = el("hr", { class: "section-divider" });
    const untaggedTitle = el("h2", { class: "view-title", style: "margin:20px 0;" }, "Untagged");
    const untaggedGrid = new Grid({
      minColumnWidth: 190,
      infiniteScroll: store.settings?.["collection.infinite_scroll"] !== false,
      emptyMessage: "No untagged items.",
      menuActions: [
        { action: "tags", label: "Edit tags", icon: "tag" },
        { action: "add_to_board", label: "Add to board", icon: "addBoard" },
        { action: "delete", label: "Delete photo", icon: "trash", danger: true }
      ],
      fetchPage: (cursor) => api.untagged(cursor),
      onOpen: (item2) => openItemModal(item2, { siblings: untaggedGrid.items, onDeleted: (i) => untaggedGrid.removeItem(i.id) }),
      onMenuAction: (action, item2) => {
        if (action === "add_to_board") {
          void guard(async () => {
            const board2 = await pickBoard({ excludeDynamic: true });
            if (!board2) return;
            await api.bulk({ item_ids: [item2.id], action: "add_to_board", board_id: board2.id });
            toast(`Added to ${board2.name}`);
          })();
          return;
        }
        if (action === "tags") {
          openTagsEditorModal(item2, (updated) => {
            if (updated.tags.length > 0) untaggedGrid.removeItem(updated.id);
            else {
              const index = untaggedGrid.items.findIndex((i) => i.id === updated.id);
              if (index >= 0) untaggedGrid.items[index] = updated;
            }
          });
          return;
        }
        if (action === "delete") {
          void guard(async () => {
            if (!await confirmDialog(`Move "${item2.title ?? "this photo"}" to the trash?`, "Move to trash")) return;
            await api.deleteItem(item2.id);
            untaggedGrid.removeItem(item2.id);
            toast("Moved to trash", "info", {
              label: "Undo",
              onClick: guard(async () => {
                await api.restoreItem(item2.id);
                void untaggedGrid.reload();
                toast("Restored");
              })
            });
          })();
        }
      }
    });
    organized.append(untaggedDivider, untaggedTitle, untaggedGrid.element);
    const renderBoards = guard(async () => {
      const boards = await api.listBoards();
      boardsGrid.replaceChildren();
      for (const [index, board2] of boards.entries()) {
        const card = el("div", { class: "board-card" });
        card.style.setProperty("--card-delay", `${Math.min(index, 10) * 25}ms`);
        const cover = el("div", { class: "board-cover" });
        if (board2.cover_url) cover.style.backgroundImage = `url(${board2.cover_url})`;
        const title = el("div", { class: "board-name" });
        title.textContent = board2.name;
        if (board2.is_dynamic) {
          const badge = el("span", { class: "badge" });
          badge.textContent = "dynamic";
          title.append(badge);
        }
        const count = el("span", { class: "badge" });
        count.textContent = String(board2.item_count);
        title.append(count);
        const desc = el("div", { class: "board-desc" });
        desc.textContent = board2.description ?? "";
        card.append(cover, title, desc);
        card.addEventListener("click", () => navigate({ view: "board", id: board2.id }));
        boardsGrid.append(card);
      }
      const add = el("button", { class: "new-board-card" }, `${icon("plus")}<span>New board</span>`);
      add.addEventListener("click", () => openBoardCreateModal(() => renderBoards()));
      boardsGrid.append(add);
    });
    renderProfile();
    void renderBoards();
    void untaggedGrid.reload().catch((error) => toast(String(error), "error"));
    applySub(pendingQuery ? "unorganized" : sub);
    const unsubscribe = store.subscribe(renderProfile);
    return {
      setSub: applySub,
      destroy: () => {
        unsubscribe();
        grid.destroy();
        untaggedGrid.destroy();
      }
    };
  }

  // src/components/iconPicker.ts
  function createIconPicker(keys, initial, onPick, opts = {}) {
    const trigger = el("button", { type: "button", class: "icon-swatch-trigger" });
    trigger.setAttribute("aria-haspopup", "true");
    trigger.setAttribute("aria-expanded", "false");
    if (opts.ariaLabel) trigger.setAttribute("aria-label", opts.ariaLabel);
    let chosen = initial ?? null;
    const paint = () => {
      trigger.innerHTML = chosen ? icon(chosen, true) : "\u2014";
    };
    paint();
    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      if (isActionMenuOpenFor(trigger)) {
        closeActionMenu();
        return;
      }
      openActionMenu({
        trigger,
        align: "left",
        ariaLabel: opts.ariaLabel,
        renderContent: (panel) => {
          const grid = el("div", { class: "icon-swatch-grid" });
          if (opts.allowNone) {
            const noneSwatch = el("button", {
              type: "button",
              class: `action-menu-item icon-swatch-option${chosen === null ? " selected" : ""}`,
              title: "No icon",
              "aria-label": "No icon"
            });
            noneSwatch.textContent = "\u2014";
            noneSwatch.addEventListener("click", () => {
              chosen = null;
              paint();
              closeActionMenu();
              onPick?.(chosen);
            });
            grid.append(noneSwatch);
          }
          for (const key of keys) {
            const swatch = el("button", {
              type: "button",
              class: `action-menu-item icon-swatch-option${key === chosen ? " selected" : ""}`,
              title: key,
              "aria-label": key
            });
            swatch.insertAdjacentHTML("beforeend", icon(key, true));
            swatch.addEventListener("click", () => {
              chosen = key;
              paint();
              closeActionMenu();
              onPick?.(chosen);
            });
            grid.append(swatch);
          }
          panel.append(grid);
        }
      });
    });
    return {
      element: trigger,
      get: () => chosen,
      set: (key) => {
        chosen = key;
        paint();
      }
    };
  }

  // src/components/linkModal.ts
  function openLinkModal(link2, onSaved) {
    const modal = openModal({
      className: "link-modal-body",
      maxWidth: "400px",
      title: link2 ? "Edit link" : "Add link"
    });
    const nameLabel = el("label");
    nameLabel.textContent = "Name";
    const nameInput = el("input", { type: "text", name: "title", placeholder: "e.g. ArtStation" });
    nameInput.value = link2?.title ?? "";
    const urlLabel = el("label");
    urlLabel.textContent = "URL";
    const urlInput = el("input", { type: "text", name: "url", placeholder: "https://\u2026" });
    urlInput.value = link2?.url ?? "";
    const groupLabel = el("label");
    groupLabel.textContent = "Group";
    const groupInput = el("input", {
      type: "text",
      name: "group",
      placeholder: "e.g. Shops (optional)"
    });
    groupInput.value = link2?.group_name ?? "";
    const iconLabel = el("label");
    iconLabel.textContent = "Icon";
    const iconPicker = createIconPicker(DECORATIVE_ICON_KEYS, link2?.icon ?? "globe", void 0, { ariaLabel: "Icon" });
    const save = el("button", { class: "btn btn-filled" });
    save.textContent = "Save";
    let remove;
    if (link2) {
      remove = el("button", { class: "delete-link", type: "button" });
      remove.textContent = "Delete link";
      remove.addEventListener(
        "click",
        guard(async () => {
          if (!await confirmDialog(`Delete the "${link2.title}" link?`, "Delete")) return;
          await api.deleteLink(link2.id);
          modal.close();
          onSaved();
        })
      );
    }
    modal.body.append(nameLabel, nameInput, urlLabel, urlInput, groupLabel, groupInput, iconLabel, iconPicker.element);
    appendModalActions(modal, save, remove);
    save.addEventListener(
      "click",
      guardForm(modal.body, async () => {
        const title = nameInput.value.trim();
        let url = urlInput.value.trim();
        if (!title || !url) {
          toast("Name and URL are both required", "error");
          return;
        }
        if (!/^https?:\/\//i.test(url)) url = `https://${url}`;
        save.disabled = true;
        const chosenIcon = iconPicker.get() ?? "globe";
        const group_name = groupInput.value.trim() || null;
        try {
          if (link2) await api.patchLink(link2.id, { title, url, icon: chosenIcon, group_name });
          else await api.createLink({ title, url, icon: chosenIcon, group_name });
          modal.close();
          onSaved();
        } finally {
          save.disabled = false;
        }
      })
    );
    nameInput.focus();
  }

  // src/views/links.ts
  var UNGROUPED = "Ungrouped";
  var NSFW_GROUP_PATTERN = /nsfw/i;
  function groupLinks(links) {
    const groups = /* @__PURE__ */ new Map();
    for (const link2 of links) {
      const key = link2.group_name?.trim() || UNGROUPED;
      const bucket = groups.get(key);
      if (bucket) bucket.push(link2);
      else groups.set(key, [link2]);
    }
    return new Map(
      [...groups.entries()].sort(([a], [b]) => {
        if (a === UNGROUPED) return 1;
        if (b === UNGROUPED) return -1;
        return a.localeCompare(b);
      })
    );
  }
  function linkCard(link2, onChanged) {
    const card = el("div", { class: "status-card link-card" });
    const cover = el("div", { class: "link-card-cover" });
    if (link2.cover_url) cover.style.backgroundImage = `url(${link2.cover_url})`;
    else cover.innerHTML = icon("image", true);
    card.append(cover);
    const header = el("div", { class: "status-card-header" });
    header.append(el("span", { class: "status-card-title" }, `${icon(link2.icon ?? "globe", true)} ${link2.title}`));
    const coverInput = el("input", { type: "file", accept: "image/*" });
    coverInput.hidden = true;
    coverInput.addEventListener("click", (event) => event.stopPropagation());
    coverInput.addEventListener(
      "change",
      guard(async () => {
        const file = coverInput.files?.[0];
        coverInput.value = "";
        if (!file) return;
        await api.setLinkCover(link2.id, file);
        toast("Preview image updated");
        onChanged();
      })
    );
    const menuBtn = el("button", { class: "icon-btn", "aria-label": `${link2.title} actions` }, icon("kebab", true));
    menuBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleActionMenu({
        trigger: menuBtn,
        ariaLabel: `${link2.title} actions`,
        sections: [
          {
            items: [
              { action: "cover", label: "Upload custom image", icon: "upload" },
              { action: "edit", label: "Edit details", icon: "edit" }
            ]
          }
        ],
        onAction: (action) => {
          if (action === "cover") coverInput.click();
          else if (action === "edit") openLinkModal(link2, onChanged);
        }
      });
    });
    header.append(menuBtn);
    card.append(header, coverInput);
    if (link2.group_name?.trim()) {
      const groupLabel = el("p", { class: "status-card-desc link-card-group" });
      groupLabel.textContent = link2.group_name;
      card.append(groupLabel);
    }
    card.addEventListener("click", () => window.open(link2.url, "_blank", "noreferrer,noopener"));
    card.style.cursor = "pointer";
    return card;
  }
  function renderLinksView(root) {
    const section = el("section", { class: "view active" });
    const heading = el("h2", { class: "view-title" });
    heading.textContent = "Links";
    const description = el("p", { class: "view-desc" });
    description.textContent = "Outbound links to your shops, profiles and portfolios, grouped however you like.";
    const addBtn = el("button", { class: "btn btn-tonal" }, `${icon("plus", true)} Add link`);
    const headerRow = el("div", { style: "display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap;" });
    headerRow.append(description, addBtn);
    const body = el("div", { class: "links-body" });
    section.append(heading, headerRow, body);
    root.replaceChildren(section);
    const render2 = guard(async () => {
      const links = await api.listLinks();
      body.replaceChildren();
      const nsfwMode = Boolean(store.settings?.["collection.nsfw_mode"]);
      const visible = links.filter(
        (link2) => nsfwMode ? NSFW_GROUP_PATTERN.test(link2.group_name ?? "") : !NSFW_GROUP_PATTERN.test(link2.group_name ?? "")
      );
      if (!visible.length) {
        body.append(
          emptyStateMessage(
            nsfwMode ? "No NSFW-grouped links yet." : "No links yet \u2014 add one to get started."
          )
        );
        return;
      }
      for (const [groupName, groupItems] of groupLinks(visible)) {
        const groupSection = el("div", { class: "links-group" });
        const groupTitle = el("h3", { class: "links-group-title" });
        groupTitle.textContent = groupName;
        const grid = el("div", { class: "status-card-grid" });
        for (const link2 of groupItems) grid.append(linkCard(link2, () => void render2()));
        groupSection.append(groupTitle, grid);
        body.append(groupSection);
      }
    });
    addBtn.addEventListener("click", () => openLinkModal(null, () => void render2()));
    void render2();
    return () => void 0;
  }

  // src/components/colorPicker.ts
  function createColorPicker(current2, onChange2, ariaLabel = "Color", opts = {}) {
    const palette = opts.palette ?? TAG_PALETTE.map((hex) => ({ hex }));
    const trigger = el("button", { type: "button", class: "color-swatch-trigger" });
    trigger.setAttribute("aria-haspopup", "true");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-label", ariaLabel);
    let value = current2;
    const paint = () => {
      trigger.style.background = value;
    };
    paint();
    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      if (isActionMenuOpenFor(trigger)) {
        closeActionMenu();
        return;
      }
      openActionMenu({
        trigger,
        align: "left",
        ariaLabel,
        renderContent: (panel) => {
          const grid = el("div", { class: "color-swatch-grid" });
          for (const { hex, name } of palette) {
            const swatch = el("button", {
              type: "button",
              class: `action-menu-item color-swatch-option${hex === value ? " selected" : ""}`,
              style: `background:${hex};`,
              title: name ?? hex,
              "aria-label": name ?? hex
            });
            swatch.addEventListener("click", () => {
              value = hex;
              paint();
              closeActionMenu();
              onChange2?.(value);
            });
            grid.append(swatch);
          }
          panel.append(grid);
        }
      });
    });
    return {
      element: trigger,
      getValue: () => value,
      setValue: (hex) => {
        value = hex;
        paint();
      }
    };
  }

  // src/components/categoryModal.ts
  function openCategoryModal(category2, onSaved) {
    const modal = openModal({
      className: "simple-modal-body",
      maxWidth: "380px",
      title: category2 ? "Edit category" : "Add category"
    });
    const nameLabel = el("label");
    nameLabel.textContent = "Name";
    const nameInput = el("input", { type: "text", name: "name", placeholder: "e.g. Character" });
    nameInput.value = category2?.name ?? "";
    const appearanceRow = el("div", { class: "field-grid", style: "margin-top:14px;" });
    const colorCol = el("div");
    const colorLabel = el("label");
    colorLabel.textContent = "Color";
    const colorPicker = createColorPicker(category2?.color ?? "#457b9d", void 0, "Color");
    colorCol.append(colorLabel, colorPicker.element);
    const iconCol = el("div");
    const iconLabel = el("label");
    iconLabel.textContent = "Icon";
    const iconPicker = createIconPicker(DECORATIVE_ICON_KEYS, category2?.icon, void 0, {
      allowNone: true,
      ariaLabel: "Icon"
    });
    iconCol.append(iconLabel, iconPicker.element);
    appearanceRow.append(colorCol, iconCol);
    const linksRow = el("div", {
      style: "display:flex; align-items:center; gap:8px; font-size:13px; margin-top:14px;"
    });
    const links = toggleSwitch(category2?.links_enabled ?? false, void 0, "Tags can link out");
    const linksText = el("span");
    linksText.textContent = "Tags can link out (e.g. creator profiles)";
    linksRow.append(links.element, linksText);
    const save = el("button", { class: "btn btn-filled" });
    save.textContent = "Save";
    let remove;
    if (category2) {
      remove = el("button", { class: "delete-link", type: "button" });
      remove.textContent = "Delete category";
      remove.addEventListener(
        "click",
        guard(async () => {
          if (!await confirmDialog(
            `Delete "${category2.name}"? Tags under it become uncategorized \u2014 they are not deleted.`,
            "Delete"
          )) {
            return;
          }
          await api.deleteTagCategory(category2.id);
          modal.close();
          onSaved();
        })
      );
    }
    modal.body.append(nameLabel, nameInput, linksRow, appearanceRow);
    appendModalActions(modal, save, remove);
    save.addEventListener(
      "click",
      guardForm(modal.body, async () => {
        const name = nameInput.value.trim();
        if (!name) {
          toast("Name is required", "error");
          return;
        }
        save.disabled = true;
        const chosenIcon = iconPicker.get();
        try {
          if (category2) {
            await api.patchTagCategory(category2.id, {
              name,
              color: colorPicker.getValue(),
              links_enabled: links.input.checked,
              icon: chosenIcon
            });
          } else {
            await api.createTagCategory(name, colorPicker.getValue(), links.input.checked, chosenIcon);
          }
          modal.close();
          onSaved();
        } finally {
          save.disabled = false;
        }
      })
    );
    nameInput.focus();
  }

  // src/components/graphRuleModal.ts
  function categoryField(labelText, categories, selectedId, fieldName) {
    const label = el("label");
    label.textContent = labelText;
    const select = createSelect(
      categories.map((category2) => ({ value: String(category2.id), label: category2.name })),
      selectedId !== void 0 ? String(selectedId) : String(categories[0]?.id ?? ""),
      void 0,
      { ariaLabel: labelText, name: fieldName }
    );
    const row = el("div");
    row.append(label, select.element);
    return { row, select };
  }
  function openGraphRuleModal(rule2, categories, onSaved) {
    const modal = openModal({
      className: "simple-modal-body",
      maxWidth: "420px",
      title: rule2 ? "Edit rule" : "Add rule"
    });
    const nameLabel = el("label");
    nameLabel.textContent = "Name (optional)";
    const nameInput = el("input", {
      type: "text",
      name: "name",
      placeholder: "e.g. Hide Category\u2192Character"
    });
    nameInput.value = rule2 && rule2.name.includes(" \u2715 ") && rule2.name.includes(" via ") ? "" : rule2?.name ?? "";
    const from = categoryField("Don\u2019t connect", categories, rule2?.from_category.id, "from_category_id");
    const to = categoryField("to", categories, rule2?.to_category.id, "to_category_id");
    const via = categoryField("when connected via", categories, rule2?.via_category.id, "via_category_id");
    const hint = el("p", { class: "hint", style: "margin:10px 0;" });
    hint.textContent = "Hides the direct edge between the first two categories whenever a tag also connects through the third.";
    const save = el("button", { class: "btn btn-filled" });
    save.textContent = "Save";
    let remove;
    if (rule2) {
      remove = el("button", { class: "delete-link", type: "button" });
      remove.textContent = "Delete rule";
      remove.addEventListener(
        "click",
        guard(async () => {
          if (!await confirmDialog("Delete this rule?", "Delete")) return;
          await api.deleteGraphRule(rule2.id);
          modal.close();
          onSaved();
        })
      );
    }
    modal.body.append(nameLabel, nameInput, from.row, to.row, via.row, hint);
    appendModalActions(modal, save, remove);
    save.addEventListener(
      "click",
      guardForm(modal.body, async () => {
        const fromId = Number(from.select.getValue());
        const toId = Number(to.select.getValue());
        const viaId = Number(via.select.getValue());
        if (fromId === toId || fromId === viaId || toId === viaId) {
          toast("Pick three different categories", "error");
          return;
        }
        const name = nameInput.value.trim();
        save.disabled = true;
        try {
          if (rule2) {
            await api.patchGraphRule(rule2.id, {
              name,
              from_category_id: fromId,
              to_category_id: toId,
              via_category_id: viaId
            });
          } else {
            await api.createGraphRule(fromId, toId, viaId, name);
          }
          modal.close();
          onSaved();
        } finally {
          save.disabled = false;
        }
      })
    );
  }

  // src/components/force.ts
  function simulation(nodes, edges, width, height, initial, tick) {
    let forces = initial;
    let alpha = 1;
    let frame = 0;
    nodes.forEach((n, i) => {
      const angle = i * 2.4;
      const reach = 12 * Math.sqrt(i + 1);
      n.x = width / 2 + reach * Math.cos(angle);
      n.y = height / 2 + reach * Math.sin(angle);
      n.vx = 0;
      n.vy = 0;
    });
    const step = () => {
      for (let i = 0; i < nodes.length; i++) {
        const a = nodes[i];
        for (let j = i + 1; j < nodes.length; j++) {
          const b = nodes[j];
          let dx = b.x - a.x;
          let dy = b.y - a.y;
          if (!dx && !dy) {
            dx = 0.5 - Math.random();
            dy = 0.5 - Math.random();
          }
          const d2 = dx * dx + dy * dy;
          const push = forces.chargeStrength * alpha / Math.max(d2, 100);
          a.vx += dx * push;
          a.vy += dy * push;
          b.vx -= dx * push;
          b.vy -= dy * push;
          const room = a.radius + b.radius + 40;
          const d = Math.sqrt(d2);
          if (d < room) {
            const apart = (room - d) / Math.max(d, 1) * 0.2;
            a.vx -= dx * apart;
            a.vy -= dy * apart;
            b.vx += dx * apart;
            b.vy += dy * apart;
          }
        }
      }
      for (const edge of edges) {
        const a = edge.source;
        const b = edge.target;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const d = Math.max(1, Math.hypot(dx, dy));
        const rest = Math.max(50, forces.linkDistance - edge.weight * 6);
        const pull = (d - rest) / d * forces.linkStrength * alpha * 0.5;
        a.vx += dx * pull;
        a.vy += dy * pull;
        b.vx -= dx * pull;
        b.vy -= dy * pull;
      }
      for (const n of nodes) {
        n.vx += (width / 2 - n.x) * forces.centerStrength * alpha;
        n.vy += (height / 2 - n.y) * forces.centerStrength * alpha;
        n.vx *= 0.68;
        n.vy *= 0.68;
        if (n.fixed) {
          n.x = n.fixed.x;
          n.y = n.fixed.y;
          n.vx = 0;
          n.vy = 0;
        } else {
          n.x += n.vx;
          n.y += n.vy;
        }
      }
    };
    const run = () => {
      step();
      tick();
      alpha *= 0.99;
      frame = alpha > 5e-3 ? window.requestAnimationFrame(run) : 0;
    };
    const heat = (value) => {
      alpha = Math.max(alpha, value);
      if (!frame) frame = window.requestAnimationFrame(run);
    };
    return {
      start() {
        tick();
        heat(1);
      },
      heat,
      forces(next) {
        forces = next;
        heat(0.3);
      },
      stop() {
        window.cancelAnimationFrame(frame);
        frame = 0;
      }
    };
  }

  // src/components/tagGraph.ts
  var DEFAULT_GRAPH_FORCES = {
    chargeStrength: -420,
    linkDistance: 110,
    linkStrength: 0.2,
    // Matches settings_store.DEFAULTS. A tag with no edges at all is held only
    // by this force and pushed only by charge, so it needs to be strong enough
    // on its own — a lower value here let isolated tags drift toward the edge
    // of the canvas with nothing pulling them back.
    centerStrength: 0.1
  };
  function renderTagGraph(container, data2, onSelect, forces = DEFAULT_GRAPH_FORCES, options = {}) {
    container.replaceChildren();
    const width = container.clientWidth || 700;
    const height = container.clientHeight || 460;
    const categoryGroups = /* @__PURE__ */ new Map();
    if (options.showCategories) {
      for (const tagNode of data2.nodes) {
        if (!tagNode.category) continue;
        const group = categoryGroups.get(tagNode.category.id) ?? {
          category: tagNode.category,
          usage: 0,
          tagIds: []
        };
        group.usage += tagNode.usage_count;
        group.tagIds.push(tagNode.id);
        categoryGroups.set(tagNode.category.id, group);
      }
    }
    const maxUsage = Math.max(
      1,
      ...data2.nodes.map((n) => n.usage_count),
      ...[...categoryGroups.values()].map((g) => g.usage)
    );
    const nodes = data2.nodes.map((node) => ({
      ...node,
      kind: "tag",
      graphId: `t${node.id}`,
      radius: 12 + 18 * Math.sqrt(node.usage_count / maxUsage)
    }));
    const edges = data2.edges.map((edge) => ({
      source: `t${edge.source}`,
      target: `t${edge.target}`,
      weight: edge.weight,
      kind: "cooccurrence"
    }));
    for (const group of categoryGroups.values()) {
      nodes.push({
        kind: "category",
        graphId: `c${group.category.id}`,
        id: group.category.id,
        name: group.category.name,
        color: group.category.color,
        usage_count: group.usage,
        link_url: null,
        nsfw: false,
        icon: group.category.icon ?? null,
        categoryRecord: group.category,
        radius: 12 + 18 * Math.sqrt(group.usage / maxUsage)
      });
      for (const tagId2 of group.tagIds) {
        edges.push({ source: `c${group.category.id}`, target: `t${tagId2}`, weight: 1, kind: "category" });
      }
    }
    const NS = "http://www.w3.org/2000/svg";
    const make = (tag2, attrs = {}) => {
      const node = document.createElementNS(NS, tag2);
      for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
      return node;
    };
    const svg = make("svg", { width: "100%", height: "100%", viewBox: `0 0 ${width} ${height}` });
    const root = make("g");
    svg.append(root);
    container.append(svg);
    const view = { x: 0, y: 0, k: 1 };
    const applyView = () => root.setAttribute("transform", `translate(${view.x},${view.y}) scale(${view.k})`);
    const screen = (event) => {
      const matrix = svg.getScreenCTM();
      if (!matrix) return { x: event.clientX, y: event.clientY };
      const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
      return { x: point.x, y: point.y };
    };
    svg.addEventListener("wheel", (event) => {
      event.preventDefault();
      const at2 = screen(event);
      const k = Math.min(3, Math.max(0.4, view.k * Math.exp(-event.deltaY / 500)));
      view.x = at2.x - (at2.x - view.x) * k / view.k;
      view.y = at2.y - (at2.y - view.y) * k / view.k;
      view.k = k;
      applyView();
    }, { passive: false });
    svg.addEventListener("pointerdown", (event) => {
      if (event.target !== svg) return;
      const from = screen(event);
      const start = { x: view.x, y: view.y };
      svg.setPointerCapture(event.pointerId);
      const move = (next) => {
        const at2 = screen(next);
        view.x = start.x + at2.x - from.x;
        view.y = start.y + at2.y - from.y;
        applyView();
      };
      svg.addEventListener("pointermove", move);
      svg.addEventListener("lostpointercapture", () => svg.removeEventListener("pointermove", move), { once: true });
    });
    const recenterBtn = el(
      "button",
      { type: "button", class: "icon-btn graph-recenter-btn", title: "Recenter", "aria-label": "Recenter graph" },
      icon("focus", true)
    );
    recenterBtn.addEventListener("click", () => {
      Object.assign(view, { x: 0, y: 0, k: 1 });
      applyView();
    });
    container.append(recenterBtn);
    const linkLayer = make("g");
    const nodeLayer = make("g");
    root.append(linkLayer, nodeLayer);
    const byId = new Map(nodes.map((n) => [n.graphId, n]));
    const joined = edges.filter((e) => byId.has(e.source) && byId.has(e.target));
    for (const edge of joined) {
      edge.source = byId.get(edge.source);
      edge.target = byId.get(edge.target);
    }
    const lines = joined.map((edge) => {
      const source = edge.source;
      const line = make("line", { stroke: edge.kind === "category" ? source.color ?? "#999" : "#999", "stroke-width": 1.5 });
      line.style.strokeOpacity = edge.kind === "category" ? "0.35" : "0.45";
      if (edge.kind === "category") line.setAttribute("stroke-dasharray", "4,3");
      linkLayer.append(line);
      return line;
    });
    const sim = simulation(nodes, joined, width, height, forces, () => {
      joined.forEach((edge, i) => {
        const a = edge.source;
        const b = edge.target;
        lines[i].setAttribute("x1", String(a.x));
        lines[i].setAttribute("y1", String(a.y));
        lines[i].setAttribute("x2", String(b.x));
        lines[i].setAttribute("y2", String(b.y));
      });
      nodes.forEach((n, i) => groups[i].setAttribute("transform", `translate(${n.x},${n.y})`));
    });
    const groups = nodes.map((d) => {
      const group = make("g", { class: d.kind === "category" ? "graph-node graph-node--category" : "graph-node" });
      group.style.cursor = "pointer";
      const circle = make("circle", { r: d.radius });
      circle.style.fill = tagColor(d);
      if (d.kind === "category") {
        circle.style.stroke = "var(--color-surface)";
        circle.style.strokeWidth = "3";
      }
      const label = make("text", { dy: d.radius + 13, "text-anchor": "middle" });
      label.textContent = d.name;
      group.append(circle, label);
      nodeLayer.append(group);
      let wasDragged = false;
      group.addEventListener("pointerdown", (event) => {
        wasDragged = false;
        const from = screen(event);
        const start = { x: d.x, y: d.y };
        group.setPointerCapture(event.pointerId);
        d.fixed = { x: d.x, y: d.y };
        const move = (next) => {
          const at2 = screen(next);
          if (Math.hypot(at2.x - from.x, at2.y - from.y) > 3) wasDragged = true;
          d.fixed = { x: start.x + (at2.x - from.x) / view.k, y: start.y + (at2.y - from.y) / view.k };
          sim.heat(0.3);
        };
        group.addEventListener("pointermove", move);
        group.addEventListener("lostpointercapture", () => {
          group.removeEventListener("pointermove", move);
          d.fixed = void 0;
          if (wasDragged) return;
          if (d.kind === "category") {
            if (d.categoryRecord) options.onSelectCategory?.(d.categoryRecord);
          } else onSelect(d);
        }, { once: true });
      });
      group.addEventListener("pointerenter", () => {
        const near = /* @__PURE__ */ new Set([d]);
        for (const edge of joined) {
          if (edge.source === d) near.add(edge.target);
          if (edge.target === d) near.add(edge.source);
        }
        nodes.forEach((n, i) => {
          groups[i].style.opacity = near.has(n) ? "1" : "0.15";
        });
        joined.forEach((edge, i) => {
          lines[i].style.opacity = edge.source === d || edge.target === d ? "1" : "0.1";
        });
      });
      group.addEventListener("pointerleave", () => {
        groups.forEach((g) => {
          g.style.opacity = "1";
        });
        lines.forEach((l) => {
          l.style.opacity = "1";
        });
      });
      return group;
    });
    sim.start();
    return {
      updateNode(id2, changes) {
        const index = nodes.findIndex((n) => n.kind === "tag" && n.id === id2);
        if (index < 0) return;
        const target = nodes[index];
        if (changes.name !== void 0) target.name = changes.name;
        if (changes.color !== void 0) target.color = changes.color;
        if (changes.category !== void 0) target.category = changes.category;
        groups[index].querySelector("text").textContent = target.name;
        groups[index].querySelector("circle").style.fill = tagColor(target);
      },
      updateForces(next) {
        sim.forces(next);
      },
      destroy() {
        sim.stop();
        container.replaceChildren();
      }
    };
  }

  // src/views/settings.ts
  function graphForcesFromSettings() {
    const settings = store.settings;
    if (!settings) return DEFAULT_GRAPH_FORCES;
    return {
      chargeStrength: settings["tagGraph.charge_strength"] ?? DEFAULT_GRAPH_FORCES.chargeStrength,
      linkDistance: settings["tagGraph.link_distance"] ?? DEFAULT_GRAPH_FORCES.linkDistance,
      linkStrength: settings["tagGraph.link_strength"] ?? DEFAULT_GRAPH_FORCES.linkStrength,
      centerStrength: settings["tagGraph.center_strength"] ?? DEFAULT_GRAPH_FORCES.centerStrength
    };
  }
  function showCategoriesFromSettings() {
    return store.settings?.["tagGraph.show_categories"] ?? false;
  }
  var PANELS = [
    { id: "profile", label: "Profile", desc: "Your display name and description." },
    { id: "appearance", label: "Appearance", desc: "Choose a theme and an accent color." },
    { id: "collection", label: "Collection", desc: "How the collection browses and sorts." },
    { id: "tags", label: "Tags", desc: "The tag graph, categories, graph rules and cleanup tools." },
    { id: "trash", label: "Trash", desc: "Restore or permanently delete soft-deleted items." }
  ];
  function renderSettings(root, activeTab) {
    const section = el("section", { class: "view active settings-view" });
    const shell = el("div", { class: "settings-shell" });
    const nav = el("nav", { class: "settings-nav" });
    const content = el("div", { class: "settings-content" });
    shell.append(nav, content);
    section.append(shell);
    root.replaceChildren(section);
    const navButtons = /* @__PURE__ */ new Map();
    const panelEls = /* @__PURE__ */ new Map();
    for (const { id: id2, label } of PANELS) {
      const button = el("button", { type: "button", class: "settings-nav-item", "data-tab": id2 });
      button.textContent = label;
      button.addEventListener("click", () => navigate({ view: "settings", tab: id2 }));
      nav.append(button);
      navButtons.set(id2, button);
      const panel = el("div", { class: "subview settings-panel" });
      content.append(panel);
      panelEls.set(id2, panel);
    }
    const loadedSettings = store.settings;
    if (!loadedSettings) {
      content.replaceChildren(el("p", { class: "hint" }, "Settings are still loading\u2026"));
      return { destroy: () => void 0, setTab: () => void 0 };
    }
    const settings = loadedSettings;
    function panelHeader(panelInfo) {
      const form = el("div", { class: "settings-form" });
      const heading = el("h2", { class: "view-title" });
      heading.textContent = panelInfo.label;
      const desc = el("p", { class: "view-desc" });
      desc.textContent = panelInfo.desc;
      form.append(heading, desc);
      return form;
    }
    let graph = null;
    let trashGrid = null;
    let trashIntro = null;
    function buildProfilePanel(panel) {
      const info = PANELS.find((p) => p.id === "profile");
      const form = panelHeader(info);
      const col = el("div", { class: "field-col" });
      const nameLabel = el("label");
      nameLabel.textContent = "Name";
      const nameInput = el("input", { type: "text" });
      nameInput.value = settings["profile.display_name"];
      const descLabel = el("label");
      descLabel.textContent = "Description";
      const descInput = el("textarea", { rows: "2" });
      descInput.value = settings["profile.description"];
      col.append(nameLabel, nameInput, descLabel, descInput);
      const saveProfile = el("button", { class: "btn btn-filled btn-fixed" });
      saveProfile.textContent = "Save profile";
      saveProfile.addEventListener(
        "click",
        guard(async () => {
          await store.saveSettings({
            "profile.display_name": nameInput.value.trim(),
            "profile.description": descInput.value.trim()
          });
          toast("Profile saved");
        })
      );
      form.append(col, saveProfile);
      panel.append(form);
    }
    function buildAppearancePanel(panel) {
      const info = PANELS.find((p) => p.id === "appearance");
      const form = panelHeader(info);
      const themeRow = el("div", { class: "field-row" });
      const themeLabel = el("span");
      themeLabel.textContent = "Mode";
      const radioRow = el("div", { class: "radio-row" });
      for (const mode of ["light", "dark", "system"]) {
        const label = el("label");
        const radio = el("input", { type: "radio", name: "theme", value: mode });
        radio.checked = settings["appearance.theme"] === mode;
        radio.addEventListener(
          "change",
          guard(async () => {
            await store.saveSettings({ "appearance.theme": mode });
          })
        );
        label.append(radio, document.createTextNode(` ${mode[0].toUpperCase()}${mode.slice(1)}`));
        radioRow.append(label);
      }
      themeRow.append(themeLabel, radioRow);
      const accentRow = el("div", { class: "field-row" });
      const accentLabel = el("span");
      accentLabel.textContent = "Accent color";
      const accentPicker = () => createColorPicker(
        store.settings?.["appearance.accent_color"] || themeFor(store.settings?.["appearance.palette"] ?? "").accent,
        guard(async (hex) => {
          await store.saveSettings({ "appearance.accent_color": hex });
        }),
        "Accent color",
        { palette: ACCENT_PRESETS.map((preset) => ({ hex: preset.hex, name: preset.name })) }
      ).element;
      let accentControl = accentPicker();
      accentRow.append(accentLabel, accentControl);
      const paletteRow = el("div", { class: "field-row theme-row" });
      const paletteLabel = el("span");
      paletteLabel.textContent = "Theme";
      const swatches = el("div", { class: "theme-grid" });
      for (const theme of [{ key: "", name: "As Curodav is set", accent: "" }, ...THEMES]) {
        const button = el("button", { type: "button", class: "theme-choice" });
        const dot = el("span", { class: "theme-dot" });
        if (theme.accent) dot.style.background = theme.accent;
        button.append(dot, document.createTextNode(theme.name));
        button.setAttribute("aria-pressed", String(themeKey(store.settings?.["appearance.palette"] ?? "") === theme.key));
        button.addEventListener("click", guard(async () => {
          await store.saveSettings({ "appearance.palette": theme.key, "appearance.accent_color": "" });
          for (const other of Array.from(swatches.children)) other.setAttribute("aria-pressed", String(other === button));
          const next = accentPicker();
          accentControl.replaceWith(next);
          accentControl = next;
        }));
        swatches.append(button);
      }
      paletteRow.append(paletteLabel, swatches);
      form.append(paletteRow, themeRow, accentRow);
      panel.append(form);
    }
    function buildCollectionPanel(panel) {
      const info = PANELS.find((p) => p.id === "collection");
      const form = panelHeader(info);
      const browsing = el("div", { class: "settings-group" }, "<h4>Browsing</h4>");
      const pageRow = el("div", { class: "field-row" });
      const pageLabel = el("span");
      pageLabel.textContent = "Items per page";
      const pageInput = el("input", { type: "number", min: "1", max: "200" });
      pageInput.value = String(settings["collection.page_size"]);
      pageInput.addEventListener(
        "change",
        guard(async () => {
          await store.saveSettings({ "collection.page_size": Number(pageInput.value) });
          toast("Saved");
        })
      );
      pageRow.append(pageLabel, pageInput);
      const scrollRow = toggleRow(
        "Load more automatically while scrolling",
        settings["collection.infinite_scroll"] !== false,
        (value) => store.saveSettings({ "collection.infinite_scroll": value })
      );
      const sortRow = el("div", { class: "field-row" });
      const sortLabel = el("span");
      sortLabel.textContent = "Default sort";
      const commitSort = guard(async (value) => {
        await store.saveSettings({ "collection.default_sort": value });
        toast("Saved");
      });
      const sortSelect = createSelect(
        [
          { value: "added_at", label: "Date added" },
          { value: "dimensions", label: "Dimensions" },
          { value: "filesize", label: "File size" },
          { value: "title", label: "Alphabetical" }
        ],
        settings["collection.default_sort"],
        commitSort,
        { ariaLabel: "Default sort" }
      );
      sortRow.append(sortLabel, sortSelect.element);
      browsing.append(pageRow, sortRow, scrollRow);
      const privacy = el("div", { class: "settings-group" }, "<h4>Privacy</h4>");
      const nsfwRow = toggleRow(
        "Switch to NSFW mode",
        Boolean(settings["collection.nsfw_mode"]),
        (value) => store.saveSettings({ "collection.nsfw_mode": value })
      );
      const nsfwHint = el("p", { class: "hint", style: "margin-top:-4px;" });
      nsfwHint.textContent = 'Off shows everything except tags marked NSFW (Settings \u2192 Tags) and link groups with "NSFW" in their name. On shows only that content.';
      privacy.append(nsfwRow, nsfwHint);
      const cleanup = el("div", { class: "settings-group" }, "<h4>Cleanup</h4>");
      const duplicates = el("button", { type: "button", class: "btn btn-outlined btn-fixed" });
      duplicates.textContent = "Check duplicates";
      duplicates.addEventListener("click", openDuplicatesModal);
      cleanup.append(duplicates);
      form.append(browsing, privacy, cleanup);
      panel.append(form);
    }
    async function buildTagsPanel(panel) {
      const info = PANELS.find((p) => p.id === "tags");
      const heading = el("h2", { class: "view-title" });
      heading.textContent = info.label;
      const headingDesc = el("p", { class: "view-desc" });
      headingDesc.textContent = info.desc;
      panel.append(heading, headingDesc);
      const canvas = el("div", { id: "tagGraph" });
      const sidebar = el("div", { class: "tags-sidebar" });
      const sidebarTabs = el("div", { class: "tags-sidebar-tabs" });
      const sidebarPanels = /* @__PURE__ */ new Map();
      const SIDEBAR_TABS = [
        { id: "edit", label: "Edit tag" },
        { id: "categories", label: "Categories" },
        { id: "rules", label: "Rules & physics" },
        { id: "cleanup", label: "Cleanup" }
      ];
      for (const tab of SIDEBAR_TABS) {
        const button = el("button", { type: "button", "data-tab": tab.id });
        button.textContent = tab.label;
        button.addEventListener("click", () => activateSidebarTab(tab.id));
        sidebarTabs.append(button);
        const sidebarPanel = el("div", { class: "tags-sidebar-panel" });
        sidebarPanels.set(tab.id, sidebarPanel);
      }
      function activateSidebarTab(tabId) {
        sidebarTabs.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
        sidebarPanels.forEach((sidebarPanel, id2) => sidebarPanel.classList.toggle("active", id2 === tabId));
      }
      const showCategoriesRow = el("div", { class: "field-row" });
      const showCategoriesLabel = el("span");
      showCategoriesLabel.textContent = "Show categories in graph";
      const showCategoriesSwitch = toggleSwitch(showCategoriesFromSettings(), void 0, "Show categories in graph");
      showCategoriesRow.append(showCategoriesLabel, showCategoriesSwitch.element);
      showCategoriesSwitch.input.addEventListener(
        "change",
        guard(async () => {
          const showCategories = showCategoriesSwitch.input.checked;
          await store.saveSettings({ "tagGraph.show_categories": showCategories });
          await refreshGraph();
          toast(showCategories ? "Categories shown in graph" : "Categories hidden from graph");
        })
      );
      const physicsHint = el("p", { class: "view-desc", style: "margin-top:0;" });
      physicsHint.textContent = "Drag to preview against the graph above; the value saves when you let go.";
      function sliderRow(label, opts) {
        const row = el("div", { class: "field-row" });
        const labelEl = el("span");
        labelEl.textContent = label;
        const wrap = el("div", { class: "slider-wrap" });
        const input = el("input", {
          type: "range",
          min: String(opts.min),
          max: String(opts.max),
          step: String(opts.step)
        });
        const readout = el("span", { class: "hint slider-readout" });
        wrap.append(input, readout);
        row.append(labelEl, wrap);
        return { row, input, readout };
      }
      const spread = sliderRow("Spread (repulsion)", { min: -2e3, max: -1, step: 10 });
      const distance = sliderRow("Edge length", { min: 10, max: 600, step: 5 });
      const bondStrength = sliderRow("Bond strength", { min: 0, max: 3, step: 0.05 });
      const gravity = sliderRow("Center gravity", { min: 0, max: 1, step: 0.05 });
      const resetPhysicsBtn = el("button", { class: "btn btn-outlined btn-block", style: "margin-top:6px;" });
      resetPhysicsBtn.textContent = "Reset to defaults";
      function paintPhysicsSliders(forces) {
        spread.input.value = String(forces.chargeStrength);
        spread.readout.textContent = String(forces.chargeStrength);
        distance.input.value = String(forces.linkDistance);
        distance.readout.textContent = String(forces.linkDistance);
        bondStrength.input.value = String(forces.linkStrength);
        bondStrength.readout.textContent = forces.linkStrength.toFixed(2);
        gravity.input.value = String(forces.centerStrength);
        gravity.readout.textContent = forces.centerStrength.toFixed(2);
      }
      paintPhysicsSliders(graphForcesFromSettings());
      function currentSliderForces() {
        return {
          chargeStrength: Number(spread.input.value),
          linkDistance: Number(distance.input.value),
          linkStrength: Number(bondStrength.input.value),
          centerStrength: Number(gravity.input.value)
        };
      }
      for (const { input, readout } of [spread, distance, bondStrength, gravity]) {
        input.addEventListener("input", () => {
          readout.textContent = input === bondStrength.input || input === gravity.input ? Number(input.value).toFixed(2) : input.value;
          graph?.updateForces(currentSliderForces());
        });
        input.addEventListener(
          "change",
          guard(async () => {
            await store.saveSettings({
              "tagGraph.charge_strength": currentSliderForces().chargeStrength,
              "tagGraph.link_distance": currentSliderForces().linkDistance,
              "tagGraph.link_strength": currentSliderForces().linkStrength,
              "tagGraph.center_strength": currentSliderForces().centerStrength
            });
            toast("Graph physics saved");
          })
        );
      }
      resetPhysicsBtn.addEventListener(
        "click",
        guard(async () => {
          paintPhysicsSliders(DEFAULT_GRAPH_FORCES);
          graph?.updateForces(DEFAULT_GRAPH_FORCES);
          await store.saveSettings({
            "tagGraph.charge_strength": DEFAULT_GRAPH_FORCES.chargeStrength,
            "tagGraph.link_distance": DEFAULT_GRAPH_FORCES.linkDistance,
            "tagGraph.link_strength": DEFAULT_GRAPH_FORCES.linkStrength,
            "tagGraph.center_strength": DEFAULT_GRAPH_FORCES.centerStrength
          });
          toast("Graph physics reset");
        })
      );
      const categoriesHint = el("p", { class: "view-desc", style: "margin-top:0;" });
      categoriesHint.textContent = "Group tags into supercategories \u2014 Character, Show, Media type, or anything else. A tag's color follows its category unless it has one of its own; board search lists tags under these headings.";
      const categoryListEl = el("div", { class: "sidebar-list" });
      const addCategoryBtn = el("button", { class: "btn btn-outlined btn-block" }, `${icon("plus", true)} Add category`);
      const rulesHint = el("p", { class: "view-desc", style: "margin-top:0;" });
      rulesHint.textContent = 'Hide a direct edge between two categories when a tag on one side already connects through a third. Example: don\u2019t connect "Category" to "Character" when that character already connects via "Show".';
      const rulesList = el("div", { class: "sidebar-list" });
      const addRuleBtn = el("button", { class: "btn btn-outlined btn-block" }, `${icon("plus", true)} Add rule`);
      const editor = el("div");
      editor.hidden = true;
      const nameRow = el("div", { class: "field-col" });
      const nameLabel = el("label");
      nameLabel.textContent = "Name";
      const nameInput = el("input", { type: "text" });
      nameRow.append(nameLabel, nameInput);
      const categoryRow = el("div", { class: "field-col" });
      const categoryRowLabel = el("label");
      categoryRowLabel.textContent = "Category";
      let handleCategoryChange = () => {
      };
      const categorySelect = createSelect(
        [{ value: "", label: "\u2014 none \u2014" }],
        "",
        (value) => handleCategoryChange(value),
        { ariaLabel: "Category" }
      );
      categoryRow.append(categoryRowLabel, categorySelect.element);
      const linkRow = el("div", { class: "field-col" });
      const linkRowLabel = el("label");
      linkRowLabel.textContent = "Link";
      const linkInput = el("input", { type: "url", placeholder: "https://\u2026" });
      linkRow.append(linkRowLabel, linkInput);
      linkRow.hidden = true;
      const hideRow = el("div", { class: "field-row" });
      const hideRowLabel = el("span");
      hideRowLabel.textContent = "NSFW tag";
      const hideSwitch = toggleSwitch(false, void 0, "NSFW tag");
      const hideInput = hideSwitch.input;
      hideRow.append(hideRowLabel, hideSwitch.element);
      const hideHint = el("p", { class: "hint", style: "margin-top:-4px;" });
      hideHint.textContent = "Hidden from the Feed and boards by default \u2014 switch on NSFW mode in Collection settings to see it, or search for it by name.";
      const linkRowWrap = el("div", { class: "field-col", style: "margin-top:10px;" });
      const linkRowLabel2 = el("label");
      linkRowLabel2.textContent = "Link to (existing or new tag)";
      const linkToInput = new TagInput({
        chips: false,
        placeholder: "tag name",
        onPick: guard(async (name) => {
          if (!selectedTag) return;
          const result = await api.linkTag(selectedTag.id, name);
          await store.loadTags();
          toast(`Linked \u2014 ${result.items_tagged} item(s) also tagged "${result.linked_tag.name}"`);
        })
      });
      linkRowWrap.append(linkRowLabel2, linkToInput.element);
      const mergeRow = el("div", { class: "field-col", style: "margin-top:10px;" });
      const mergeRowLabel = el("label");
      mergeRowLabel.textContent = "Merge into";
      const mergeSelect = createSelect([], "", void 0, { ariaLabel: "Merge into" });
      mergeRow.append(mergeRowLabel, mergeSelect.element);
      const mergeBtn = el("button", {
        class: "btn btn-outlined btn-block",
        style: "margin-top:6px;"
      }, `${icon("merge", true)} Merge tag`);
      const appearanceRow = el("div", { class: "field-grid", style: "margin-top:14px;" });
      const colorCol = el("div");
      const colorLabel = el("span", { class: "hint", style: "display:block; margin-bottom:6px;" });
      colorLabel.textContent = "Color";
      let handleColorChange = () => {
      };
      const colorPicker = createColorPicker("#457b9d", (hex) => handleColorChange(hex), "Color");
      colorCol.append(colorLabel, colorPicker.element);
      const iconCol = el("div");
      const iconColLabel = el("span", { class: "hint", style: "display:block; margin-bottom:6px;" });
      iconColLabel.textContent = "Icon";
      const tagIconPicker = createIconPicker(
        DECORATIVE_ICON_KEYS,
        null,
        guard(async (key) => {
          if (!selectedTag) return;
          const updated = await api.patchTag(selectedTag.id, { icon: key });
          selectedTag.icon = updated.icon;
          await store.loadTags();
          toast(key ? "Tag icon updated" : "Tag icon cleared");
        }),
        { allowNone: true, ariaLabel: "Icon" }
      );
      iconCol.append(iconColLabel, tagIconPicker.element);
      appearanceRow.append(colorCol, iconCol);
      const viewImages = el("button", {
        class: "btn btn-tonal btn-block",
        style: "margin-top:14px;"
      }, `${icon("search", true)} View images`);
      const deleteTagBtn = el("button", {
        class: "btn btn-error-tonal btn-block",
        style: "margin-top:10px;"
      }, `${icon("trash", true)} Delete tag`);
      editor.append(
        // Identity, classification, behavior — the descriptive fields.
        nameRow,
        categoryRow,
        linkRow,
        hideRow,
        hideHint,
        // Appearance (color + icon) is the true last field, per the
        // "color and icons should always be at the end of the list" rule.
        appearanceRow,
        // Actions below this point, not fields — merge-into stays paired
        // with its own Merge button rather than separated by appearanceRow,
        // the same "pick a target, act on it immediately below" pattern as
        // View images/Delete tag. Link-to comes first, as the non-destructive
        // sibling of merge just below it.
        linkRowWrap,
        mergeRow,
        mergeBtn,
        viewImages,
        deleteTagBtn
      );
      const emptyHint = el("p", { class: "view-desc", style: "margin-top:0;" });
      emptyHint.textContent = "Click a tag in the graph to edit its name or color, or jump to its filtered collection.";
      sidebarPanels.get("edit").append(emptyHint, editor);
      sidebarPanels.get("categories").append(categoriesHint, categoryListEl, addCategoryBtn);
      sidebarPanels.get("rules").append(
        showCategoriesRow,
        el("div", { class: "tags-sidebar-divider" }),
        physicsHint,
        spread.row,
        distance.row,
        bondStrength.row,
        gravity.row,
        resetPhysicsBtn,
        el("div", { class: "tags-sidebar-divider" }),
        rulesHint,
        rulesList,
        addRuleBtn
      );
      const unusedHint = el("p", { class: "view-desc", style: "margin-top:0;" });
      unusedHint.textContent = "Tags with no items attached. Safe to delete \u2014 nothing references them.";
      const unusedList = el("div", { class: "sidebar-list" });
      const refreshUnusedBtn = el("button", { class: "btn btn-outlined btn-block" }, `${icon("refresh", true)} Refresh`);
      async function renderUnusedTags() {
        unusedList.replaceChildren();
        const unused = await api.unusedTags();
        if (!unused.length) {
          unusedList.append(el("span", { class: "hint" }, "No orphaned tags."));
          return;
        }
        for (const tag2 of unused) {
          const row = el("div", { class: "sidebar-list-row" });
          const name = el("span", { class: "row-name" });
          name.textContent = tag2.name;
          const removeBtn = el(
            "button",
            { type: "button", "aria-label": `Delete ${tag2.name}` },
            icon("trash", true)
          );
          removeBtn.addEventListener(
            "click",
            guard(async () => {
              await api.deleteTag(tag2.id);
              await renderUnusedTags();
              await store.loadTags();
              toast(`"${tag2.name}" deleted`);
            })
          );
          const actions = el("div", { class: "row-actions" });
          actions.append(removeBtn);
          row.append(name, actions);
          unusedList.append(row);
        }
      }
      refreshUnusedBtn.addEventListener("click", guard(renderUnusedTags));
      const dupeHint = el("p", { class: "view-desc" });
      dupeHint.textContent = "Items that entered the collection before perceptual-hash dedup existed, or separate uploads of the same picture, don't get caught automatically. This scans everything currently in the collection for close matches.";
      const dupeList = el("div", { class: "sidebar-list" });
      const scanDupesBtn = el(
        "button",
        { class: "btn btn-outlined btn-block" },
        `${icon("scan", true)} Scan for near-duplicates`
      );
      scanDupesBtn.addEventListener("click", guard(() => renderNearDuplicatesInto(dupeList)));
      const clearColorsHint = el("p", { class: "view-desc" });
      clearColorsHint.textContent = "Removes every color assigned directly to a tag. Category colors are untouched \u2014 affected tags fall back to their category's color, or the default palette.";
      const clearColorsBtn = el(
        "button",
        { class: "btn btn-outlined btn-block" },
        `${icon("palette", true)} Clear all tag colors`
      );
      clearColorsBtn.addEventListener(
        "click",
        guard(async () => {
          const ok = await confirmDialog(
            "Remove every color assigned directly to a tag? Category colors are untouched. This cannot be undone.",
            "Clear colors"
          );
          if (!ok) return;
          const result = await api.clearTagColors();
          await store.loadTags();
          if (selectedTag) {
            selectedTag.color = null;
            colorPicker.setValue("#457b9d");
          }
          await refreshGraph();
          toast(`Cleared color from ${result.cleared} tag(s)`);
        })
      );
      sidebarPanels.get("cleanup").append(
        unusedHint,
        unusedList,
        refreshUnusedBtn,
        el("div", { class: "tags-sidebar-divider" }),
        dupeHint,
        dupeList,
        scanDupesBtn,
        el("div", { class: "tags-sidebar-divider" }),
        clearColorsHint,
        clearColorsBtn
      );
      void renderUnusedTags();
      sidebar.append(sidebarTabs, ...sidebarPanels.values());
      activateSidebarTab("edit");
      const graphCol = el("div", { class: "tags-graph-col" });
      graphCol.append(canvas);
      const layout2 = el("div", { class: "tags-layout" });
      layout2.append(graphCol, sidebar);
      panel.append(layout2);
      let categories = [];
      function renderCategoryList() {
        categoryListEl.replaceChildren();
        if (!categories.length) {
          const hint = el("span", { class: "hint" });
          hint.textContent = "No categories yet.";
          categoryListEl.append(hint);
          return;
        }
        for (const category2 of categories) {
          const row = el("div", { class: "sidebar-list-row" });
          const name = el("span", { class: "row-name" });
          const dot = el("span", { class: "tag-dot" });
          dot.style.background = category2.color;
          name.append(dot);
          if (category2.icon) name.insertAdjacentHTML("beforeend", icon(category2.icon, true));
          name.append(document.createTextNode(category2.name));
          if (category2.links_enabled) name.insertAdjacentHTML("beforeend", icon("extlink", true));
          const actions = el("div", { class: "row-actions" });
          const editBtn = el("button", { type: "button", "aria-label": `Edit ${category2.name}` }, icon("edit", true));
          editBtn.addEventListener("click", () => {
            openCategoryModal(category2, guard(async () => {
              await loadCategories();
              await refreshGraph();
            }));
          });
          const removeBtn = el("button", { type: "button", "aria-label": `Delete ${category2.name}` }, icon("trash", true));
          removeBtn.addEventListener(
            "click",
            guard(async () => {
              const ok = await confirmDialog(
                `Delete "${category2.name}"? Tags under it become uncategorized \u2014 they are not deleted.`,
                "Delete"
              );
              if (!ok) return;
              await api.deleteTagCategory(category2.id);
              await loadCategories();
              await refreshGraph();
              toast("Category deleted");
            })
          );
          actions.append(editBtn, removeBtn);
          row.append(name, actions);
          categoryListEl.append(row);
        }
      }
      function refreshCategorySelect(currentId) {
        categorySelect.setOptions(
          [
            { value: "", label: "\u2014 none \u2014" },
            ...categories.map((category2) => ({ value: String(category2.id), label: category2.name }))
          ],
          currentId ? String(currentId) : ""
        );
      }
      async function renderGraphRules() {
        rulesList.replaceChildren();
        addRuleBtn.disabled = categories.length < 3;
        if (categories.length < 3) {
          const hint = el("span", { class: "hint" });
          hint.textContent = "Add at least three categories to write a rule.";
          rulesList.append(hint);
          return;
        }
        const rules = await api.listGraphRules();
        if (!rules.length) {
          const hint = el("span", { class: "hint" });
          hint.textContent = "No rules yet \u2014 every co-occurrence draws an edge.";
          rulesList.append(hint);
          return;
        }
        for (const rule2 of rules) {
          const row = el("div", { class: "sidebar-list-row" });
          const name = el("span", { class: "row-name" });
          name.textContent = rule2.name;
          const actions = el("div", { class: "row-actions" });
          const editBtn = el("button", { type: "button", "aria-label": `Edit ${rule2.name}` }, icon("edit", true));
          editBtn.addEventListener("click", () => {
            openGraphRuleModal(rule2, categories, guard(async () => {
              await renderGraphRules();
              await refreshGraph();
            }));
          });
          const removeBtn = el("button", { type: "button", "aria-label": `Delete ${rule2.name}` }, icon("trash", true));
          removeBtn.addEventListener(
            "click",
            guard(async () => {
              if (!await confirmDialog(`Delete the "${rule2.name}" rule?`, "Delete")) return;
              await api.deleteGraphRule(rule2.id);
              await renderGraphRules();
              await refreshGraph();
              toast("Rule deleted");
            })
          );
          actions.append(editBtn, removeBtn);
          row.append(name, actions);
          rulesList.append(row);
        }
      }
      addRuleBtn.addEventListener("click", () => {
        openGraphRuleModal(null, categories, guard(async () => {
          await renderGraphRules();
          await refreshGraph();
        }));
      });
      addCategoryBtn.addEventListener("click", () => {
        openCategoryModal(null, guard(async () => {
          await loadCategories();
          await refreshGraph();
        }));
      });
      async function loadCategories() {
        categories = await api.listTagCategories();
        renderCategoryList();
        if (!editor.hidden) refreshCategorySelect(selectedTag?.category?.id ?? null);
        await renderGraphRules();
      }
      let selectedTag = null;
      let refreshGraph = async () => {
      };
      const data2 = await api.tagGraph();
      await loadCategories();
      if (!data2.nodes.length) {
        canvas.replaceChildren(
          el("p", { class: "empty-msg" }, "No tags yet \u2014 tag a few items and the graph will fill in.")
        );
        return;
      }
      function tagGraphOptions() {
        return {
          showCategories: showCategoriesFromSettings(),
          onSelectCategory: (category2) => {
            openCategoryModal(category2, guard(async () => {
              await loadCategories();
              await refreshGraph();
            }));
          }
        };
      }
      refreshGraph = async () => {
        const fresh = await api.tagGraph();
        graph?.destroy();
        graph = renderTagGraph(canvas, fresh, select, graphForcesFromSettings(), tagGraphOptions());
      };
      const select = (node) => {
        selectedTag = node;
        editor.hidden = false;
        emptyHint.hidden = true;
        activateSidebarTab("edit");
        nameInput.value = node.name;
        colorPicker.setValue(node.color ?? "#457b9d");
        refreshCategorySelect(node.category?.id ?? null);
        linkRow.hidden = !node.category?.links_enabled;
        linkInput.value = node.link_url ?? "";
        hideInput.checked = node.nsfw ?? false;
        tagIconPicker.set(node.icon ?? null);
        const mergeTargets = store.tags.filter((other) => other.id !== node.id);
        mergeSelect.setOptions(
          mergeTargets.map((other) => ({ value: String(other.id), label: other.name })),
          mergeTargets[0] ? String(mergeTargets[0].id) : ""
        );
      };
      graph = renderTagGraph(canvas, data2, select, graphForcesFromSettings(), tagGraphOptions());
      nameInput.addEventListener(
        "change",
        guard(async () => {
          if (!selectedTag) return;
          const updated = await api.patchTag(selectedTag.id, { name: nameInput.value.trim() });
          graph?.updateNode(selectedTag.id, { name: updated.name });
          selectedTag.name = updated.name;
          await store.loadTags();
          toast("Tag renamed");
        })
      );
      handleColorChange = guard(async (hex) => {
        if (!selectedTag) return;
        const updated = await api.patchTag(selectedTag.id, { color: hex });
        graph?.updateNode(selectedTag.id, { color: updated.color ?? void 0 });
        selectedTag.color = updated.color;
        await store.loadTags();
        toast("Tag color updated");
      });
      handleCategoryChange = guard(async (value) => {
        if (!selectedTag) return;
        const updated = await api.patchTag(
          selectedTag.id,
          value ? { category_id: Number(value) } : { clear_category: true }
        );
        graph?.updateNode(selectedTag.id, { color: updated.color, category: updated.category });
        selectedTag.category = updated.category;
        linkRow.hidden = !updated.category?.links_enabled;
        await store.loadTags();
        toast("Category updated");
      });
      linkInput.addEventListener(
        "change",
        guard(async () => {
          if (!selectedTag) return;
          const updated = await api.patchTag(selectedTag.id, { link_url: linkInput.value.trim() });
          selectedTag.link_url = updated.link_url;
          linkInput.value = updated.link_url ?? "";
          await store.loadTags();
          toast("Link updated");
        })
      );
      hideInput.addEventListener(
        "change",
        guard(async () => {
          if (!selectedTag) return;
          const updated = await api.patchTag(selectedTag.id, { nsfw: hideInput.checked });
          selectedTag.nsfw = updated.nsfw;
          toast(hideInput.checked ? "Marked as NSFW" : "No longer marked as NSFW");
        })
      );
      viewImages.addEventListener("click", () => {
        if (!selectedTag) return;
        const slug = store.tags.find((t) => t.id === selectedTag.id)?.slug ?? selectedTag.name;
        sessionStorage.setItem("artboard.pendingQuery", `tag:${slug}`);
        navigate({ view: "boards", sub: "unorganized" });
      });
      mergeBtn.addEventListener(
        "click",
        guard(async () => {
          if (!selectedTag) return;
          const targetId = Number(mergeSelect.getValue());
          if (!targetId) {
            toast("Add another tag first \u2014 there's nothing to merge into yet");
            return;
          }
          const targetName = mergeSelect.getLabel() || "that tag";
          const ok = await confirmDialog(
            `Merge "${selectedTag.name}" into "${targetName}"? Every item carrying "${selectedTag.name}" will carry "${targetName}" instead, and "${selectedTag.name}" is deleted. This cannot be undone.`,
            "Merge tag"
          );
          if (!ok) return;
          const result = await api.mergeTag(selectedTag.id, targetId);
          selectedTag = null;
          editor.hidden = true;
          emptyHint.hidden = false;
          await store.loadTags();
          await refreshGraph();
          toast(`Merged \u2014 ${result.items_reassigned} item(s) reassigned`);
        })
      );
      deleteTagBtn.addEventListener(
        "click",
        guard(async () => {
          if (!selectedTag) return;
          const ok = await confirmDialog(
            `Permanently delete the "${selectedTag.name}" tag? It is removed from every item that carries it. This cannot be undone.`,
            "Delete tag"
          );
          if (!ok) return;
          await api.deleteTag(selectedTag.id);
          selectedTag = null;
          editor.hidden = true;
          emptyHint.hidden = false;
          await store.loadTags();
          await refreshGraph();
          toast("Tag deleted");
        })
      );
    }
    async function buildTrashPanel(panel) {
      const info = PANELS.find((p) => p.id === "trash");
      const heading = el("h2", { class: "view-title" });
      heading.textContent = info.label;
      const retention = store.settings?.["storage.trash_retention_days"] ?? 30;
      trashIntro = el("p", { class: "view-desc" });
      trashIntro.textContent = `Soft-deleted items. Retained ${retention} days before permanent purge.`;
      const purgeRow = el("div", { style: "display:flex; gap:10px; margin-bottom:16px;" });
      const purgeExpired = el("button", { class: "btn btn-outlined btn-fixed" });
      purgeExpired.textContent = "Purge expired now";
      const purgeAll = el("button", { class: "btn btn-error-tonal btn-fixed" });
      purgeAll.textContent = "Empty trash";
      purgeRow.append(purgeExpired, purgeAll);
      trashGrid = new Grid({
        minColumnWidth: 190,
        emptyMessage: "The trash is empty.",
        fetchPage: (cursor) => api.trash(cursor),
        extra: (item2) => {
          const actions = el("div", { class: "trash-actions" });
          const restore = el("button", { class: "btn btn-tonal" }, `${icon("restore", true)} Restore`);
          restore.addEventListener(
            "click",
            guard(async () => {
              await api.restoreItem(item2.id);
              trashGrid?.removeItem(item2.id);
              toast("Restored");
            })
          );
          const purge = el("button", { class: "btn btn-error-tonal" }, `${icon("trash", true)} Purge`);
          purge.addEventListener(
            "click",
            guard(async () => {
              const ok = await confirmDialog(
                "Permanently delete this image? The file is removed from disk and this cannot be undone.",
                "Delete permanently"
              );
              if (!ok) return;
              await api.purgeItem(item2.id);
              trashGrid?.removeItem(item2.id);
              toast("Permanently deleted");
            })
          );
          actions.append(restore, purge);
          return actions;
        }
      });
      trashGrid.gridElement.classList.add("trash-masonry");
      purgeExpired.addEventListener(
        "click",
        guard(async () => {
          const result = await api.purge(false);
          await trashGrid?.reload();
          toast(`Purged ${result.purged} item(s) past the retention window`);
        })
      );
      purgeAll.addEventListener(
        "click",
        guard(async () => {
          const ok = await confirmDialog(
            "Permanently delete everything in the trash? The image files are removed from disk and this cannot be undone.",
            "Empty trash"
          );
          if (!ok) return;
          const result = await api.purge(true);
          await trashGrid?.reload();
          toast(`Permanently deleted ${result.purged} item(s)`);
        })
      );
      panel.append(heading, trashIntro, purgeRow, trashGrid.element);
      await trashGrid.reload();
      trashGrid.gridElement.querySelectorAll(".card").forEach((card) => card.classList.add("trash-card"));
    }
    const built = /* @__PURE__ */ new Set();
    async function ensureBuilt(tab) {
      if (tab === "trash") {
        if (built.has("trash")) {
          const retention = store.settings?.["storage.trash_retention_days"] ?? 30;
          if (trashIntro) trashIntro.textContent = `Soft-deleted items. Retained ${retention} days before permanent purge.`;
          await trashGrid?.reload();
          return;
        }
        built.add("trash");
        await buildTrashPanel(panelEls.get("trash"));
        return;
      }
      if (built.has(tab)) return;
      built.add(tab);
      switch (tab) {
        case "profile":
          buildProfilePanel(panelEls.get("profile"));
          break;
        case "appearance":
          buildAppearancePanel(panelEls.get("appearance"));
          break;
        case "collection":
          buildCollectionPanel(panelEls.get("collection"));
          break;
        case "tags":
          await buildTagsPanel(panelEls.get("tags"));
          break;
      }
    }
    function setTab(tab) {
      const resolved = SETTINGS_TABS.includes(tab) ? tab : "profile";
      for (const { id: id2 } of PANELS) {
        navButtons.get(id2).classList.toggle("active", id2 === resolved);
        panelEls.get(id2).classList.toggle("active", id2 === resolved);
      }
      shell.classList.toggle("settings-shell--wide", resolved === "tags" || resolved === "trash");
      void ensureBuilt(resolved);
    }
    setTab(activeTab);
    return {
      destroy: () => {
        graph?.destroy();
        trashGrid?.destroy();
      },
      setTab
    };
  }
  function groupNearDuplicates(pairs) {
    const parent = /* @__PURE__ */ new Map();
    const itemsById = /* @__PURE__ */ new Map();
    const find2 = (id2) => {
      let root = id2;
      while (parent.get(root) !== root) root = parent.get(root);
      let cursor = id2;
      while (parent.get(cursor) !== root) {
        const next = parent.get(cursor);
        parent.set(cursor, root);
        cursor = next;
      }
      return root;
    };
    for (const pair of pairs) {
      for (const item2 of [pair.a, pair.b]) {
        if (!parent.has(item2.id)) {
          parent.set(item2.id, item2.id);
          itemsById.set(item2.id, item2);
        }
      }
      const rootA = find2(pair.a.id);
      const rootB = find2(pair.b.id);
      if (rootA !== rootB) parent.set(rootA, rootB);
    }
    const groups = /* @__PURE__ */ new Map();
    for (const id2 of parent.keys()) {
      const root = find2(id2);
      const list = groups.get(root);
      if (list) list.push(itemsById.get(id2));
      else groups.set(root, [itemsById.get(id2)]);
    }
    return [...groups.values()];
  }
  function highestQuality(items) {
    return [...items].sort((a, b) => b.width * b.height - a.width * a.height || b.filesize - a.filesize)[0];
  }
  async function renderNearDuplicatesInto(container, toolbarSlot) {
    container.replaceChildren(el("span", { class: "hint" }, "Scanning\u2026"));
    const pairs = await api.nearDuplicates();
    container.replaceChildren();
    if (!pairs.length) {
      container.append(el("span", { class: "hint" }, "No near-duplicates found."));
      return;
    }
    const groups = groupNearDuplicates(pairs).sort((a, b) => b.length - a.length);
    const resolvers = [];
    const extraCount = groups.reduce((sum, group) => sum + group.length - 1, 0);
    const resolveAllBtn = el(
      "button",
      { class: "btn btn-tonal btn-fixed" },
      `${icon("trash", true)} Trash all extras (${extraCount})`
    );
    resolveAllBtn.addEventListener(
      "click",
      guard(async () => {
        const pending = [...resolvers];
        resolvers.length = 0;
        resolveAllBtn.remove();
        const counts = await Promise.all(pending.map((resolve) => resolve()));
        const total = counts.reduce((sum, n) => sum + n, 0);
        toast(total === 1 ? "Moved 1 duplicate to trash" : `Moved ${total} duplicates to trash`);
      })
    );
    let removeToolbar;
    if (toolbarSlot) {
      resolveAllBtn.style.marginRight = "auto";
      toolbarSlot.prepend(resolveAllBtn);
      removeToolbar = () => resolveAllBtn.remove();
    } else {
      const toolbar = el("div", { class: "duplicates-toolbar row-actions" });
      toolbar.append(resolveAllBtn);
      container.append(toolbar);
      removeToolbar = () => toolbar.remove();
    }
    for (const group of groups) {
      let paintSelection2 = function() {
        for (const [id2, thumbEl] of thumbEls) thumbEl.classList.toggle("selected", id2 === keptId);
      };
      var paintSelection = paintSelection2;
      const best = highestQuality(group);
      let keptId = best.id;
      const row = el("div", { class: "dupe-group" });
      const count = el("p", { class: "hint", style: "margin:0 0 8px;" });
      count.textContent = group.length === 2 ? "2 copies of the same picture \u2014 pick one to keep, the other goes to trash." : `${group.length} copies of the same picture \u2014 pick one to keep, the rest go to trash.`;
      const thumbs = el("div", { class: "dupe-group-thumbs" });
      const thumbEls = /* @__PURE__ */ new Map();
      for (const item2 of group) {
        const thumb = el("div", {
          class: "dupe-group-thumb",
          role: "radio",
          tabindex: "0",
          "aria-label": `Keep ${item2.title ?? "this copy"}`
        });
        const img = el("img", { src: item2.urls.thumb, loading: "lazy", alt: item2.title ?? "" });
        const meta = el("div", { class: "dupe-group-meta" });
        meta.textContent = `${item2.width}\xD7${item2.height}`;
        const preview = el(
          "button",
          { type: "button", class: "dupe-group-preview", title: "Open full size", "aria-label": "Open full size" },
          icon("search", true)
        );
        preview.addEventListener("click", (event) => {
          event.stopPropagation();
          openItemModal(item2, { siblings: group });
        });
        thumb.append(img, preview, meta);
        if (item2.id === best.id) thumb.append(el("span", { class: "quality-badge" }, "Highest quality"));
        const select = () => {
          keptId = item2.id;
          paintSelection2();
        };
        thumb.addEventListener("click", select);
        thumb.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            select();
          }
        });
        thumbEls.set(item2.id, thumb);
        thumbs.append(thumb);
      }
      paintSelection2();
      const resolveGroup = async () => {
        const toTrash = group.filter((item2) => item2.id !== keptId);
        await Promise.all(toTrash.map((item2) => api.deleteItem(item2.id)));
        const index = resolvers.indexOf(resolveGroup);
        if (index !== -1) resolvers.splice(index, 1);
        row.remove();
        if (!resolvers.length) removeToolbar();
        return toTrash.length;
      };
      resolvers.push(resolveGroup);
      const actions = el("div", { class: "row-actions", style: "margin-top:10px;" });
      const resolve = el("button", { class: "btn btn-tonal btn-fixed" }, "Keep selected, trash the rest");
      resolve.addEventListener(
        "click",
        guard(async () => {
          const trashedCount = await resolveGroup();
          toast(trashedCount === 1 ? "Moved 1 duplicate to trash" : `Moved ${trashedCount} duplicates to trash`);
        })
      );
      actions.append(resolve);
      row.append(count, thumbs, actions);
      container.append(row);
    }
  }
  function openDuplicatesModal() {
    const modal = openModal({ maxWidth: "640px", className: "duplicates-modal-body", customHeader: true });
    const heading = el("h3");
    heading.textContent = "Check & merge duplicates";
    const subhead = el("p", { class: "hint" });
    subhead.textContent = "Pick which copy to keep for each match below \u2014 the rest move to trash.";
    modal.header?.append(heading, subhead);
    const list = el("div", { class: "sidebar-list" });
    modal.body.append(list);
    appendModalCloseButton(modal, "Close");
    void renderNearDuplicatesInto(list, modal.footer);
  }
  function toggleRow(label, value, onChange2) {
    const row = el("div", { class: "field-row" });
    const text = el("span");
    text.textContent = label;
    const commit = guard(async (checked) => {
      await onChange2(checked);
      toast("Saved");
    });
    row.append(text, toggleSwitch(value, commit, label).element);
    return row;
  }

  // src/main.ts
  var app = qs("#app");
  var bottomTabbar = qs("#bottomTabbar");
  var teardown = null;
  var boardsHandle = null;
  var settingsHandle = null;
  var authenticated = true;
  function render(route) {
    if (route.view === "boards" && boardsHandle) {
      window.scrollTo(0, 0);
      boardsHandle.setSub(route.sub);
      syncNav(route);
      return;
    }
    if (route.view === "settings" && settingsHandle) {
      window.scrollTo(0, 0);
      settingsHandle.setTab(route.tab);
      syncNav(route);
      return;
    }
    teardown?.();
    teardown = null;
    boardsHandle = null;
    settingsHandle = null;
    window.scrollTo(0, 0);
    switch (route.view) {
      case "boards":
        boardsHandle = renderBoardsView(app, route.sub);
        teardown = boardsHandle.destroy;
        break;
      case "board":
        teardown = renderBoardDetail(app, route.id);
        break;
      case "settings":
        settingsHandle = renderSettings(app, route.tab);
        teardown = settingsHandle.destroy;
        break;
      case "links":
        teardown = renderLinksView(app);
        break;
    }
    syncNav(route);
  }
  function syncNav(route) {
    const activeView = route.view === "board" ? "boards" : route.view;
    const activeSub = route.view === "boards" ? route.sub : route.view === "board" ? "organized" : void 0;
    for (const button of document.querySelectorAll("[data-view]")) {
      const matchesView = button.dataset.view === activeView;
      const matchesSub = !button.dataset.sub || button.dataset.sub === activeSub;
      button.classList.toggle("active", matchesView && matchesSub);
    }
  }
  var NAV_ITEMS = [
    ["boards", "Feed", "home", "unorganized"],
    ["boards", "Boards", "boards", "organized"],
    ["links", "Links", "link", void 0],
    ["settings", "Settings", "settings", void 0]
  ];
  function buildNav() {
    qs("#settingsBtn").innerHTML = icon("settings");
    const addImagesBtn = qs("#addImagesBtn");
    addImagesBtn.innerHTML = icon("upload");
    addImagesBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleAddImagesMenu(addImagesBtn);
    });
    for (const [view, , iconName, sub] of NAV_ITEMS) {
      if (view === "settings") continue;
      const selector = sub ? `#topNav [data-view="${view}"][data-sub="${sub}"]` : `#topNav [data-view="${view}"]`;
      const button = document.querySelector(selector);
      if (button) button.innerHTML = icon(iconName);
    }
    for (const [view, label, iconName, sub] of NAV_ITEMS) {
      const button = el("button", sub ? { "data-view": view, "data-sub": sub } : { "data-view": view });
      button.innerHTML = `${icon(iconName)}<span>${label}</span>`;
      bottomTabbar.append(button);
    }
    document.querySelectorAll("[data-view]").forEach((button) => {
      button.addEventListener("click", () => {
        const view = button.dataset.view;
        if (view === "links") navigate({ view: "links" });
        else if (view === "settings") navigate({ view: "settings", tab: "profile" });
        else navigate({ view: "boards", sub: button.dataset.sub ?? "organized" });
      });
    });
  }
  function setupUploads() {
    const handleFiles = (files) => {
      if (!files.length) return;
      openUploadDialog(files, (outcome) => {
        reportUpload(outcome);
        void store.loadTags();
        navigate(current());
      });
    };
    initAddImages(handleFiles);
    setupDropTarget(handleFiles);
  }
  function setupSwipeNav() {
    const PAGES = [
      { view: "boards", sub: "unorganized" },
      { view: "boards", sub: "organized" },
      { view: "links" },
      { view: "settings", tab: "profile" }
    ];
    const pageIndex = (route) => {
      switch (route.view) {
        case "boards":
          return route.sub === "unorganized" ? 0 : 1;
        case "links":
          return 2;
        case "settings":
          return 3;
        default:
          return -1;
      }
    };
    const SWIPE_THRESHOLD = 70;
    const IGNORE_SELECTOR = "input, textarea, select, .custom-select, .filter-dropdown";
    let startX = 0;
    let startY = 0;
    let tracking = false;
    app.addEventListener(
      "touchstart",
      (event) => {
        tracking = false;
        if (!authenticated || event.touches.length !== 1 || window.innerWidth > 640) return;
        if (event.target.closest(IGNORE_SELECTOR)) return;
        startX = event.touches[0].clientX;
        startY = event.touches[0].clientY;
        tracking = true;
      },
      { passive: true }
    );
    app.addEventListener(
      "touchend",
      (event) => {
        if (!tracking) return;
        tracking = false;
        const touch = event.changedTouches[0];
        if (!touch) return;
        const dx = touch.clientX - startX;
        const dy = touch.clientY - startY;
        if (Math.abs(dx) <= Math.abs(dy) || Math.abs(dx) < SWIPE_THRESHOLD) return;
        const current2 = pageIndex(current());
        if (current2 < 0) return;
        const next = current2 + (dx < 0 ? 1 : -1);
        if (next >= 0 && next < PAGES.length) navigate(PAGES[next]);
      },
      { passive: true }
    );
  }
  var chromeBuilt = false;
  function setupDropTarget(onFiles) {
    let depth = 0;
    const overlay = el("div", { class: "drop-overlay" });
    overlay.innerHTML = `${icon("upload")}<span>Drop images to add them to your collection</span>`;
    const show = () => {
      if (!overlay.isConnected && authenticated) document.body.append(overlay);
    };
    const hide = () => {
      depth = 0;
      overlay.remove();
    };
    const carriesFiles = (event) => Array.from(event.dataTransfer?.types ?? []).includes("Files");
    window.addEventListener("dragenter", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      depth += 1;
      show();
    });
    window.addEventListener("dragover", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
    });
    window.addEventListener("dragleave", (event) => {
      if (!carriesFiles(event)) return;
      depth -= 1;
      if (depth <= 0) hide();
    });
    window.addEventListener("drop", (event) => {
      if (!carriesFiles(event)) return;
      event.preventDefault();
      hide();
      if (!authenticated) return;
      const dropped = Array.from(event.dataTransfer?.files ?? []);
      const images = dropped.filter((file) => file.type.startsWith("image/"));
      if (!images.length) {
        const looksLikeFolder = dropped.some((file) => !file.type && !file.size);
        toast(
          looksLikeFolder ? "Dropping a folder is not supported \u2014 use Add images \u2192 Import a whole folder." : "Those files are not images.",
          "error"
        );
        return;
      }
      if (images.length < dropped.length) {
        toast(`Ignoring ${dropped.length - images.length} non-image file(s)`);
      }
      onFiles(images);
    });
  }
  var reconnectTimer = null;
  function watchForReconnect() {
    if (reconnectTimer !== null) return;
    reconnectTimer = setInterval(() => {
      void api.health().then(() => {
        if (reconnectTimer !== null) {
          clearInterval(reconnectTimer);
          reconnectTimer = null;
        }
        setConnectivityBannerVisible(false);
        toast("Connection restored");
      }).catch(() => void 0);
    }, 4e3);
  }
  async function boot() {
    if (!chromeBuilt) {
      chromeBuilt = true;
      installPasteTrimming();
      buildNav();
      setupUploads();
      setupSwipeNav();
      onChange(render);
      setConnectivityHandler((online) => {
        setConnectivityBannerVisible(!online);
        if (!online) watchForReconnect();
      });
    }
    try {
      await Promise.all([store.loadSettings(), store.loadTags(), store.loadGraph().catch(() => void 0)]);
    } catch {
      renderErrorView(app, {
        title: "Can't reach the server",
        message: "The collection could not be loaded. Check that Curodav is running, then try again.",
        action: { label: "Retry", onClick: () => void boot() }
      });
      return;
    }
    render(current());
  }
  window.addEventListener("error", (event) => {
    if (!app.children.length) {
      renderErrorView(app, {
        title: "Something went wrong",
        message: "The app hit an unexpected error. Reloading usually fixes this.",
        action: { label: "Reload", onClick: () => window.location.reload() }
      });
    }
    console.error(event.error ?? event.message);
  });
  void boot();
})();
