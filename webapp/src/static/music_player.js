/* The music player bar: plays a queue of tracks from the Music module and keeps the queue and position in this tab's
   session storage, so the next page picks the music up where it was. The explorer starts it through window.ccMusic.play. */
(function () {
    const bar = document.getElementById("music-player");
    if (!bar) return;
    const KEY = "cc-music";
    const audio = new Audio();
    audio.preload = "metadata";
    let queue = [], index = 0;
    const $ = (sel) => bar.querySelector(sel);
    const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };

    function save() {
        try {
            sessionStorage.setItem(KEY, JSON.stringify({ queue, index, time: audio.currentTime || 0, playing: !audio.paused }));
        } catch (e) { /* storage blocked: the music stops at the next page */ }
    }

    function paint() {
        const t = queue[index];
        bar.hidden = !t;
        document.body.classList.toggle("has-music-player", !!t);
        if (!t) return;
        $("[data-player-title]").textContent = t.title;
        $("[data-player-sub]").textContent = t.sub || "";
        const art = $("[data-player-art]");
        art.hidden = !t.art;
        $("[data-player-blank]").hidden = !!t.art;
        if (t.art) art.src = t.art;
        const playing = !audio.paused;
        $('[data-player-show="paused"]').hidden = playing;
        $('[data-player-show="playing"]').hidden = !playing;
        const toggle = $('[data-player="toggle"]');
        toggle.title = toggle.ariaLabel = playing ? "Pause" : "Play";
    }

    function load(i, at, autoplay) {
        if (i < 0 || i >= queue.length) return;
        index = i;
        audio.src = queue[i].src || "/music/track/" + queue[i].id + "/stream";
        if (at) audio.addEventListener("loadedmetadata", () => { audio.currentTime = at; }, { once: true });
        if (autoplay) audio.play().catch(() => paint());
        paint();
        save();
    }

    function progress() {
        const length = audio.duration || 0;
        $("[data-player-time]").textContent = clock(audio.currentTime);
        $("[data-player-length]").textContent = clock(length);
        const pct = length ? (audio.currentTime / length) * 100 : 0;
        $("[data-player-fill]").style.width = pct + "%";
        $("[data-player-seek]").setAttribute("aria-valuenow", String(Math.round(pct)));
    }

    audio.addEventListener("timeupdate", () => { progress(); if (Math.floor(audio.currentTime) % 5 === 0) save(); });
    audio.addEventListener("play", () => { paint(); save(); });
    audio.addEventListener("pause", () => { paint(); save(); });
    audio.addEventListener("ended", () => { if (index + 1 < queue.length) load(index + 1, 0, true); else { paint(); save(); } });
    window.addEventListener("pagehide", save);

    bar.addEventListener("click", (event) => {
        const btn = event.target.closest("[data-player]");
        if (!btn) return;
        const what = btn.dataset.player;
        if (what === "toggle") { if (audio.paused) audio.play().catch(() => {}); else audio.pause(); }
        else if (what === "next") load(index + 1, 0, true);
        else if (what === "prev") { if (audio.currentTime > 3 || index === 0) audio.currentTime = 0; else load(index - 1, 0, true); }
        else if (what === "close") { audio.pause(); audio.removeAttribute("src"); queue = []; save(); paint(); }
    });

    const seek = $("[data-player-seek]");
    function seekTo(clientX) {
        const box = seek.getBoundingClientRect();
        if (audio.duration) audio.currentTime = Math.min(1, Math.max(0, (clientX - box.left) / box.width)) * audio.duration;
    }
    seek.addEventListener("pointerdown", (event) => {
        seekTo(event.clientX);
        seek.setPointerCapture(event.pointerId);
        const move = (e) => seekTo(e.clientX);
        seek.addEventListener("pointermove", move);
        seek.addEventListener("pointerup", () => seek.removeEventListener("pointermove", move), { once: true });
    });
    seek.addEventListener("keydown", (event) => {
        const step = { ArrowLeft: -5, ArrowRight: 5 }[event.key];
        if (step) { event.preventDefault(); audio.currentTime = Math.max(0, audio.currentTime + step); }
    });

    window.ccMusic = {
        play(tracks, start) { queue = tracks; load(start || 0, 0, true); },
        pause() { audio.pause(); },
    };

    try {
        const kept = JSON.parse(sessionStorage.getItem(KEY) || "null");
        if (kept && kept.queue && kept.queue.length) { queue = kept.queue; load(kept.index || 0, kept.time || 0, kept.playing); }
    } catch (e) { /* nothing kept */ }
})();
