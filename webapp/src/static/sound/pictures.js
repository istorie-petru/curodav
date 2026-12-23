/* Sound's picture choices (playlist picture, song and album cover, artist picture): "From this computer" or "From Pineart",
   the kit's cd.picture (István, 2026-12-17). */
(function () {
  "use strict";
  const S = window.ccSound;
  if (!S) return;
  S.choosePicture = (input, anchor) => cd.picture(input, anchor, anchor.closest(".modal-body") ? { after: anchor.closest(".field, .vi-row") || anchor } : {});
})();
