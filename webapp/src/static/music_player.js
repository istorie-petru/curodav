/* The music player bar: plays a queue of tracks from the Music module and keeps the queue and position in this tab's
   session storage, so the next page picks the music up where it was. The explorer starts it through window.ccMusic.play.
   The playing itself is the shared player (ui/player.js) that Curodav Sound runs too; this file only paints the bar. */
(function () {
    const bar = document.getElementById("music-player");
    if (!bar || !window.CCUI || !window.CCUI.player) return;
    const player = window.CCUI.player({
        key: "cc-music",
        storage: "session",
        keep: (p) => ({ queue: p.queue, index: p.index, time: p.audio.currentTime || 0, playing: !p.audio.paused }),
    });
    const audio = player.audio;
    const $ = (sel) => bar.querySelector(sel);

    function paint() {
        const t = player.current();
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
        toggle.title = playing ? window.t("Pause") : "Play";
        toggle.setAttribute("aria-label", toggle.title);
    }

    function progress() {
        const length = audio.duration || 0;
        $("[data-player-time]").textContent = player.clock(audio.currentTime);
        $("[data-player-length]").textContent = player.clock(length);
        const pct = length ? (audio.currentTime / length) * 100 : 0;
        $("[data-player-fill]").style.width = pct + "%";
        $("[data-player-seek]").setAttribute("aria-valuenow", String(Math.round(pct)));
    }

    player.on("change", paint);
    player.on("state", paint);
    player.on("time", progress);
    player.on("broken", () => { if (window.CCUI.toast) window.CCUI.toast("This song could not be played", { variant: "error" }); });

    bar.addEventListener("click", (event) => {
        const btn = event.target.closest("[data-player]");
        if (!btn) return;
        const what = btn.dataset.player;
        if (what === "toggle") player.toggle();
        else if (what === "next") player.next(false);
        else if (what === "prev") player.previous();
        else if (what === "close") player.clear();
    });
    player.slider($("[data-player-seek]"), () => audio.currentTime / (audio.duration || 1), player.seek, () => 5 / (audio.duration || 100));

    window.ccMusic = {
        play(tracks, start) { player.play(tracks || [], start || 0, false); },
        pause() { audio.pause(); },
        player,
    };

    const kept = player.kept();
    if (kept && kept.queue && kept.queue.length) player.resume(kept.queue, kept.index, kept.time, kept.playing);
})();
