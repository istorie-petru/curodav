/* Films and series in Curodav Sound. The picture plays in its own full window; where it was left is kept on the server.
   A file the browser cannot open is repackaged there first (the picture is copied, never converted). */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  const { h, icon, iconButton, empty, toast, send, many, openMenu, closeMenu } = S;
  const cinema = document.getElementById("cinema"), video = cinema.querySelector("video");
  let data = null, loading = null, playing = null, savedAt = 0, poll = 0;

  function load() {
    loading = loading || fetch("/sound/data/videos", { headers: { Accept: "application/json" } })
      .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((found) => { data = found; })
      .finally(() => { loading = null; });
    return loading;
  }
  // A view draws what is known at once and is drawn again when the fresh list arrives.
  let fresh = "";
  function view(draw) {
    return (...args) => {
      if (fresh !== location.hash) {
        fresh = location.hash;
        const known = JSON.stringify(data);
        // Drawn again only when something changed.
        load().then(() => { if (JSON.stringify(data) !== known && location.hash === fresh) S.render(); }).catch(() => toast("The videos could not be loaded", { variant: "error" }));
      }
      return data ? draw(...args) : [empty("Looking for your videos…")];
    };
  }

  const entry = (v) => data.library[(v.show || v.title).toLowerCase()];
  const poster = (v) => {
    const box = h("span", { class: "snd-art snd-poster" }, icon("film"));
    const img = h("img", { alt: "", loading: "lazy", src: (entry(v) && entry(v).cover) || "/sound/video/" + v.id + "/poster?v=" + v.version });
    img.addEventListener("error", () => img.remove());
    box.append(img);
    return box;
  };
  const label = (v) => (v.kind === "episode" ? "S" + v.season + " · E" + v.episode : v.year);
  const length = (seconds) => (seconds ? (seconds >= 3600 ? Math.floor(seconds / 3600) + " h " : "") + Math.max(1, Math.round((seconds % 3600) / 60)) + " min" : "");
  const bar = (v) => {
    if (!v.position || !v.duration) return null;
    const fill = h("span", {});
    fill.style.width = Math.min(100, (v.position / v.duration) * 100) + "%";
    return h("span", { class: "snd-track" }, fill);
  };
  const card = (v, name, sub, onclick) => h("button", { type: "button", class: "snd-tile snd-film", onclick }, poster(v), h("span", {}, name), h("span", { class: "snd-sub" }, sub), bar(v));
  const films = () => data.items.filter((v) => v.kind === "film");
  const episodes = () => data.items.filter((v) => v.kind === "episode");
  const shows = () => {
    const found = new Map();
    for (const v of episodes()) { if (!found.has(v.show)) found.set(v.show, []); found.get(v.show).push(v); }
    return found;
  };
  const going = (list) => list.filter((v) => v.position > 0 && !v.watched).sort((a, b) => b.played_at.localeCompare(a.played_at));
  // Where a show goes on: the episode left half way, else the first not watched after the last one played.
  function nextOf(list) {
    const half = going(list)[0];
    if (half) return half;
    const last = list.reduce((found, v, i) => (v.watched && (found < 0 || v.played_at > list[found].played_at) ? i : found), -1);
    return list.slice(last + 1).find((v) => !v.watched) || list.find((v) => !v.watched) || list[0];
  }
  const none = () => empty("No videos yet. Put them in Collections, Videos in the explorer, or sync a Videos folder.");
  const continuing = (list) => (going(list).length ? [h("h2", {}, "Continue watching"), h("div", { class: "snd-films" }, going(list).slice(0, 8).map((v) =>
    card(v, v.show || v.title, v.kind === "episode" ? label(v) : length(v.duration - v.position) + " left", () => open(v))))] : []);

  Object.assign(S.views, {
    films: view(() => {
      const list = films();
      if (!list.length) return [none()];
      return [...continuing(list), h("h2", {}, "Films"), h("div", { class: "snd-films" }, list.map((v) =>
        card(v, v.title, [v.year, v.watched ? "watched" : "", v.play === "unsupported" ? "cannot be played" : ""].filter(Boolean).join(" · "), () => open(v))))];
    }),
    series: view(() => {
      const all = shows();
      if (!all.size) return [none()];
      return [...continuing(episodes()), h("h2", {}, "Series"), h("div", { class: "snd-films" }, [...all].map(([name, list]) =>
        card({ ...list[0], position: 0 }, name, many(list.length, "episode"), () => { location.hash = "#/show/" + encodeURIComponent(name); })))];
    }),
    show: view((name) => {
      const list = shows().get(name);
      if (!list) return [empty("That series is not in your videos")];
      const next = nextOf(list), linked = entry(list[0]);
      const out = [h("div", { class: "snd-head" }, poster(list[0]), h("div", {}, h("div", { class: "snd-kind" }, "Series"), h("h1", {}, name),
        h("div", { class: "snd-sub" }, many(list.length, "episode") + " · " + list.filter((v) => v.watched).length + " watched"))),
        h("div", { class: "snd-actions" }, h("button", { type: "button", class: "btn primary", onclick: () => open(next) }, icon("play"), " " + (next.position ? "Resume " : "Play ") + label(next)),
          linked ? h("a", { class: "btn", href: linked.url }, "Open in Library") : null)];
      for (const season of [...new Set(list.map((v) => v.season))]) {
        out.push(h("h2", {}, "Season " + season), h("div", {}, list.filter((v) => v.season === season).map((v) => h("div", { class: "snd-episode" },
          h("button", { type: "button", class: "snd-title", onclick: () => open(v) },
            h("span", {}, v.episode + ". " + (v.title || "Episode " + v.episode)),
            h("span", { class: "snd-sub" }, [length(v.duration), v.watched ? "watched" : v.position ? length(v.duration - v.position) + " left" : "", v.play === "unsupported" ? "cannot be played" : ""].filter(Boolean).join(" · ")),
            bar(v)),
          iconButton("More", "more", (e) => openMenu(e.currentTarget, [[v.watched ? "Mark as not watched" : "Mark as watched",
            () => send("/sound/video/" + v.id + "/place", { watched: !v.watched }).then(load).then(S.render).catch(() => toast("It could not be saved", { variant: "error" }))]]))))));
      }
      return out;
    }),
  });

  // ---------------------------------------------------------------- the player
  const $ = (s) => cinema.querySelector(s);
  const status = (text) => { $("[data-cinema-status]").textContent = text || ""; $("[data-cinema-status]").hidden = !text; };
  const following = () => {
    if (!playing || playing.kind !== "episode") return null;
    const list = shows().get(playing.show) || [];
    return list[list.findIndex((v) => v.id === playing.id) + 1] || null;
  };

  async function open(v) {
    if (v.play === "unsupported") { toast("A browser cannot play this picture format, and the server does not convert pictures", { variant: "error" }); return; }
    save();
    S.pauseMusic();
    window.clearTimeout(poll);
    playing = v;
    cinema.hidden = false;
    video.removeAttribute("src");
    video.replaceChildren();
    video.load();
    $("[data-cinema-title]").textContent = v.show ? v.show + " · " + label(v) + (v.title ? " · " + v.title : "") : v.title;
    $('[data-video="next"]').hidden = !following();
    $('[data-video="subtitles"]').hidden = !v.subtitles.length;
    status("Loading…");
    controls.wake();
    try {
      const found = await (await fetch("/sound/video/" + v.id + "/state")).json();
      // The server may only now have read inside the file: its length, subtitles and whether it can be played.
      Object.assign(v, found.item);
      if (playing !== v) return;
      $('[data-video="subtitles"]').hidden = !v.subtitles.length;
      if (v.play === "unsupported") { status("A browser cannot play this picture format, and the server does not convert pictures."); return; }
      let state = found.state;
      if (state !== "ready") state = (await send("/sound/video/" + v.id + "/prepare")).state;
      wait(v, state);
    } catch (e) { status("This video could not be prepared. The disk may be full, or ffmpeg missing."); }
  }
  async function wait(v, state) {
    if (playing !== v) return;
    if (state === "ready") { start(v); return; }
    if (state !== "running") { status(state === "none" ? "This video could not be prepared." : state); return; }
    status("Preparing this video for your browser. This happens once and can take a few minutes.");
    poll = window.setTimeout(async () => {
      try { wait(v, (await (await fetch("/sound/video/" + v.id + "/state")).json()).state); } catch (e) { wait(v, "running"); }
    }, 2000);
  }
  function start(v) {
    status("");
    for (const s of v.subtitles) video.append(h("track", { kind: "subtitles", label: s.label, src: "/sound/video/" + v.id + "/subtitles/" + s.id, "data-id": s.id }));
    video.src = "/sound/video/" + v.id + "/file";
    if (v.position) video.addEventListener("loadedmetadata", () => { video.currentTime = v.position; }, { once: true });
    video.play().catch(() => controls.paint());
  }
  video.addEventListener("error", () => {
    if (!playing || !video.getAttribute("src")) return;
    status(playing.hevc ? "This browser cannot play HEVC. Another browser or device may." : "This browser cannot play this video.");
  });

  function save() {
    if (!playing || !video.getAttribute("src") || !video.duration || !video.currentTime) return;
    const v = playing, position = video.currentTime;
    v.position = position >= v.duration * 0.9 ? 0 : position;
    v.watched = v.watched || position >= video.duration * 0.9;
    v.played_at = new Date().toISOString();
    send("/sound/video/" + v.id + "/place", { position, duration: video.duration }).catch(() => {});
  }
  function close() {
    if (cinema.hidden) return;
    save();
    window.clearTimeout(poll);
    video.pause();
    video.removeAttribute("src");
    video.load();
    playing = null;
    cinema.hidden = true;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    S.render();
  }

  video.addEventListener("timeupdate", () => { if (Date.now() - savedAt > 10000) { savedAt = Date.now(); save(); } });
  video.addEventListener("pause", save);
  video.addEventListener("ended", () => { const next = following(); save(); if (next) open(next); });
  window.addEventListener("pagehide", save);

  // The buttons, the bar, the keys and the fading are the shared video controls (ui/video.js), as in the explorer.
  const controls = window.CCUI.video(video, {
    controls: cinema, stage: cinema, active: () => !cinema.hidden, idleClass: "idle", idleMs: 3000,
    action(what, b) {
      if (what === "close") close();
      else if (what === "next") { const next = following(); if (next) open(next); }
      else if (what === "subtitles") {
        const tracks = [...video.querySelectorAll("track")];
        openMenu(b, [["Off", () => tracks.forEach((t) => { t.track.mode = "disabled"; })],
          ...tracks.map((t) => [t.label, () => tracks.forEach((other) => { other.track.mode = other === t ? "showing" : "disabled"; })])], cinema);
      }
    },
  });
  document.addEventListener("keydown", (e) => {
    if (!cinema.hidden && e.key === "Escape") { closeMenu(); close(); }
  });
  window.addEventListener("hashchange", () => { fresh = ""; close(); });
})();
