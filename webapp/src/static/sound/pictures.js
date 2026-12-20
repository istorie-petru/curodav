/* Sound's picture pickers (István, 2026-12-17): every picture choice (playlist picture, song and album cover, artist
   picture) offers "From this computer" or "From Pineart" through the shared ui/pineart_pick.js. In a window the
   pictures open under the field; on a page they get a window of their own. */
(function () {
  "use strict";
  const S = window.ccSound;
  const P = window.CCPineartPick;

  S.choosePicture = (input, anchor) => {
    const after = anchor.closest(".modal-body") ? (anchor.closest(".field, .snd-add-album-head") || anchor) : null;
    P.choose(input, anchor, { after, ownWindow: (panel) => S.win({ title: "From Pineart", wide: true, body: [panel] }).close.bind(null, true) });
  };

  // The upload boxes in Sound's windows (playlist picture, song cover): a press asks where the picture comes from.
  document.addEventListener("click", (e) => {
    const zone = e.target.closest && e.target.closest("body.snd [data-upload-zone]");
    if (!zone) return;
    const input = zone.querySelector('input[type="file"].square-upload-input');
    if (!input || P.direct(input)) return;  // "From this computer": the file chooser opens as before
    e.preventDefault();
    S.choosePicture(input, zone);
  }, true);
})();
