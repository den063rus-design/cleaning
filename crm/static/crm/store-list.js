document.addEventListener("DOMContentLoaded", () => {
  const storageKey = "cleaning-open-store-details";
  const setOpen = (storeId, open, animate = true) => {
    const button = document.querySelector(`[data-store-toggle="${storeId}"]`);
    const row = document.querySelector(`[data-store-details="${storeId}"]`);
    const mainRow = document.querySelector(`[data-store-row="${storeId}"]`);
    const panel = row?.querySelector(".store-staff-panel");
    if (!button || !row || !panel) return;

    button.setAttribute("aria-expanded", String(open));
    mainRow?.classList.toggle("is-expanded", open);
    if (open) {
      row.hidden = false;
      if (animate && panel.animate) {
        panel.animate(
          [{ opacity: 0, transform: "translateY(-7px)" }, { opacity: 1, transform: "translateY(0)" }],
          { duration: 190, easing: "ease-out" },
        );
      }
      return;
    }

    if (animate && panel.animate && !row.hidden) {
      const animation = panel.animate(
        [{ opacity: 1, transform: "translateY(0)" }, { opacity: 0, transform: "translateY(-7px)" }],
        { duration: 150, easing: "ease-in" },
      );
      animation.onfinish = () => { row.hidden = true; };
    } else {
      row.hidden = true;
    }
  };

  document.querySelectorAll("[data-store-toggle]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      setOpen(button.dataset.storeToggle, button.getAttribute("aria-expanded") !== "true");
    });
  });

  document.querySelectorAll("[data-store-row]").forEach((row) => {
    row.addEventListener("click", (event) => {
      if (event.target.closest("a,button,input,select,textarea")) return;
      const storeId = row.dataset.storeRow;
      const button = row.querySelector("[data-store-toggle]");
      setOpen(storeId, button?.getAttribute("aria-expanded") !== "true");
    });
  });

  const savedStores = sessionStorage.getItem(storageKey);
  if (savedStores) {
    sessionStorage.removeItem(storageKey);
    savedStores.split(",").filter(Boolean).forEach((storeId) => setOpen(storeId, true, false));
  }
  window.addEventListener("beforeunload", () => {
    const openStores = [...document.querySelectorAll("[data-store-details]:not([hidden])")]
      .map((row) => row.dataset.storeDetails);
    if (openStores.length) sessionStorage.setItem(storageKey, openStores.join(","));
    else sessionStorage.removeItem(storageKey);
  });
});
