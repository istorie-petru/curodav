const PREFIX = "/api/v1";
const RENEW = 60_000; // a token is renewed when less than this is left of it
const say = (text) => (typeof globalThis.t === "function" ? globalThis.t(text) : text);

/** What went wrong, in words fit for a toast. `status` is 0 when nothing answered; `signedOut` when this browser is no longer signed in. */
export class CurodavError extends Error {
  constructor(message, { status = 0, code = "", kind = "server", signedOut = false } = {}) {
    super(message);
    this.name = "CurodavError";
    Object.assign(this, { status, code, kind, signedOut });
  }
}

let leaving = false; // a page being left cuts its requests off: nothing failed
globalThis.addEventListener?.("pagehide", () => { leaving = true; });
globalThis.addEventListener?.("pageshow", () => { leaving = false; });

class Client {
  #app; #tokenUrl; #media; #renewal = 0; #token = ""; #until = 0; #asking = null; #problems = new Map(); #telling = 0; #tell;

  /** @param {{app: string, tokenUrl?: string, problems?: string}} options `app` names the web app whose token this page uses; an app
   *  beside the hub gives its tokens itself (`tokenUrl`) and hears of what failed itself (`problems`, a path of the API). With `media` the page's pictures, songs and videos come from the API too:
   *  they are opened by a cookie that arrives with the token, so the token is renewed in time even while the page asks for nothing. */
  constructor({ app, tokenUrl = "/web-token/" + app, problems = "/problems", media = false }) {
    this.#app = app;
    this.#media = media;
    this.#tell = PREFIX + problems;
    this.#tokenUrl = tokenUrl;
  }

  async #newToken() {
    let resp;
    try {
      resp = await fetch(this.#tokenUrl, { method: "POST", headers: { Accept: "application/json", "X-Requested-With": "fetch" }, credentials: "same-origin", cache: "no-store" });
    } catch (e) {
      this.#problem("POST", this.#tokenUrl, "network", String(e && e.message));
      throw new CurodavError(say("Curodav did not answer. Check the connection and try again."), { kind: "network" });
    }
    if (resp.redirected || resp.status === 401) throw new CurodavError(say("You are signed out. Sign in again."), { status: 401, code: "signed_out", kind: "token", signedOut: true });
    const made = resp.ok ? await resp.json().catch(() => null) : null;
    if (!made || !made.token) {
      this.#problem("POST", this.#tokenUrl, "token", "answered " + resp.status);
      throw new CurodavError(say("The page could not connect to Curodav. Try again."), { status: resp.status, kind: "token" });
    }
    this.#token = made.token;
    this.#until = Date.now() + made.expires_in * 1000;
    if (this.#media) this.#renewLater(made.expires_in * 1000 - RENEW);
    return made.token;
  }

  #renewLater(wait) {
    clearTimeout(this.#renewal);
    this.#renewal = setTimeout(() => { this.#ready().catch((e) => { if (!e.signedOut) this.#renewLater(RENEW); }); }, wait);
  }

  /** The page's token, asked for once however many calls wait for it. */
  #ready() {
    if (this.#token && Date.now() < this.#until - RENEW) return Promise.resolve(this.#token);
    this.#asking ||= this.#newToken().finally(() => { this.#asking = null; });
    return this.#asking;
  }

  /**
   * One call, answered with the Response itself once it is good.
   * @param {string} operation @param {Record<string, any>} [params] @param {any} [body]
   * @param {RequestInit & {timeout?: number, fetch?: Function}} [options] `timeout` in milliseconds; there is none by itself, since some work takes minutes. `fetch` sends it instead (cd.send.by, which tells how much has gone)
   * @returns {Promise<Response>}
   */
  async response(operation, params, body, options = {}) {
    const [method, template, sends] = OPERATIONS[operation], rest = { ...params };
    let path = PREFIX + template.replace(/\{(\w+)\}/g, (_, name) => { const value = rest[name]; delete rest[name]; return encodeURIComponent(value); });
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(rest)) for (const v of Array.isArray(value) ? value : [value]) if (v !== undefined && v !== null) query.append(name, v);
    const headers = new Headers({ Accept: "application/json", ...options.headers });
    let content;
    if (sends === "form") content = body instanceof FormData ? body : form(body);
    else if (sends === "bytes") content = body;
    else if (sends === "json") { content = JSON.stringify(body ?? {}); headers.set("Content-Type", "application/json"); }
    const ask = path + (query.size ? "?" + query : "");
    for (let again = false; ; again = true) {
      headers.set("Authorization", "Bearer " + await this.#ready());
      const used = this.#token;
      let resp;
      try {
        const signal = options.signal ?? (options.timeout ? AbortSignal.timeout(options.timeout) : undefined);
        resp = await (options.fetch || fetch)(ask, { ...options, method, headers, body: content, signal, credentials: "omit" });
      } catch (e) {
        if (e && e.name === "AbortError") throw e; // the page itself gave up on it
        const slow = e && e.name === "TimeoutError";
        this.#problem(method, path, slow ? "timeout" : "network", String(e && e.message));
        throw new CurodavError(say("Curodav did not answer. Check the connection and try again."), { kind: slow ? "timeout" : "network" });
      }
      if (resp.ok || resp.status === 304) return resp;
      if (resp.status === 401 && !again) { // ended early (a sign-out elsewhere, a restarted server): once more with a new one
        if (this.#token === used) this.#until = 0;
        continue;
      }
      throw await failure(resp);
    }
  }

  /** One call, answered with its JSON, its file as a Blob, or null. */
  async call(operation, params, body, options) {
    const resp = await this.response(operation, params, body, options), gives = OPERATIONS[operation][3];
    if (gives === "none" || resp.status === 204) return null;
    try {
      return gives === "file" ? await resp.blob() : await resp.json();
    } catch (e) {
      if (e && e.name === "AbortError") throw e;
      this.#problem(OPERATIONS[operation][0], PREFIX + OPERATIONS[operation][1], "unreadable", String(e && e.message));
      throw new CurodavError(say("The answer from Curodav could not be read. Try again."), { status: resp.status, kind: "unreadable" });
    }
  }

  // What the server cannot see by itself goes to its log (Settings, Logs) a moment later; it is kept while nothing can be reached.
  #problem(method, path, kind, reason) {
    if (leaving) return;
    const key = method + path + kind, had = this.#problems.get(key);
    if (had) had.times++;
    else if (this.#problems.size < 20) this.#problems.set(key, { method, path, kind, reason, times: 1 });
    this.#tellSoon(4000);
  }

  #tellSoon(wait) {
    clearTimeout(this.#telling);
    this.#telling = setTimeout(async () => {
      const problems = [...this.#problems.values()];
      if (!problems.length) return;
      try {
        const token = await this.#ready();
        const resp = await fetch(this.#tell, { method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + token }, body: JSON.stringify({ problems }), credentials: "omit", keepalive: true });
        if (resp.ok) this.#problems.clear(); else this.#tellSoon(60_000);
      } catch (e) { this.#tellSoon(Math.min(wait * 4, 300_000)); }
    }, wait);
  }
}

function form(fields) {
  const made = new FormData();
  for (const [name, value] of Object.entries(fields || {})) if (value !== undefined && value !== null) made.append(name, value);
  return made;
}

async function failure(resp) {
  const body = await resp.json().catch(() => null), detail = body?.detail ?? body;
  const told = resp.status < 500 || resp.status === 502 ? (typeof detail === "string" ? detail : detail?.message) : "";
  return new CurodavError(told ? say(told) : resp.status < 500 ? say("Curodav could not do that.") : say("Something went wrong on the server. Settings, Logs says what."),
    { status: resp.status, code: detail?.error ?? "" });
}
