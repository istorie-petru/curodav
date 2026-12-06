// The avatar menu of the web apps that do not load the main app's scripts (Sound, Pineart): the same markup as the main
// app's header (templates/_header_profile.html), opened through the shared floating menu.
// Feature document: curodav-notes/documentation/plan-unified-web-ui-2026-12-06.md
(function () {
  document.querySelectorAll(".header-profile").forEach((root) => {
    const trigger = root.querySelector(".header-profile-trigger");
    const source = root.querySelector(".profile-menu");
    if (!trigger || !source || trigger.dataset.bound) return;
    trigger.dataset.bound = "1";
    trigger.setAttribute("aria-haspopup", "true");
    trigger.setAttribute("aria-expanded", "false");
    trigger.addEventListener("click", (e) => {
      e.stopPropagation();
      if (CCUI.menu.isOpenFor(trigger)) {
        CCUI.menu.close();
        return;
      }
      CCUI.menu.open({
        anchor: trigger,
        className: "profile-menu",
        render: (panel) => {
          panel.append(...[...source.children].map((node) => node.cloneNode(true)));
          panel.addEventListener("click", (event) => { if (event.target.closest("a, button")) CCUI.menu.close(); });
        },
      });
    });
  });
})();
