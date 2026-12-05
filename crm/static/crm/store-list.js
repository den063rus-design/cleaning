document.addEventListener("DOMContentLoaded", () => {
  const storageKey = "cleaning-open-store-details";
  const loadStaff = async (content) => {
    if (!content || content.dataset.loaded === "true" || content.dataset.loading === "true") return;
    content.dataset.loading = "true";
    const message = content.querySelector(".store-staff-panel p");
    if (message) message.textContent = "Загружаем сотрудников…";
    try {
      const response = await fetch(content.dataset.url, {
        credentials: "same-origin",
        headers: { Accept: "text/html" },
      });
      if (!response.ok) throw new Error("Не удалось загрузить список сотрудников.");
      content.innerHTML = await response.text();
      content.dataset.loaded = "true";
      document.dispatchEvent(new CustomEvent("registry:content-loaded", { detail: { root: content } }));
    } catch (error) {
      content.innerHTML = '<section class="store-staff-panel"><p class="text-danger mb-2">Не удалось загрузить сотрудников.</p><button class="btn btn-outline-primary btn-sm" type="button" data-retry-store-staff>Повторить</button></section>';
      content.querySelector("[data-retry-store-staff]")?.addEventListener("click", () => loadStaff(content));
      console.error("Не удалось загрузить сотрудников магазина", error);
    } finally {
      delete content.dataset.loading;
    }
  };

  const setOpen = (storeId, open, animate = true) => {
    const button = document.querySelector(`[data-store-toggle="${storeId}"]`);
    const row = document.querySelector(`[data-store-details="${storeId}"]`);
    const mainRow = document.querySelector(`[data-store-row="${storeId}"]`);
    const content = row?.querySelector("[data-store-staff-content]");
    const panel = row?.querySelector(".store-staff-panel");
    if (!button || !row || !content) return;

    button.setAttribute("aria-expanded", String(open));
    mainRow?.classList.toggle("is-expanded", open);
    if (open) {
      row.hidden = false;
      loadStaff(content);
      if (animate && panel?.animate) {
        panel.animate(
          [{ opacity: 0, transform: "translateY(-7px)" }, { opacity: 1, transform: "translateY(0)" }],
          { duration: 190, easing: "ease-out" },
        );
      }
      return;
    }

    if (animate && panel?.animate && !row.hidden) {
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

  const filterForm = document.querySelector("[data-store-list-filters]");
  const searchInput = filterForm?.querySelector("[data-store-search]");
  const applySearch = () => {
    const query = searchInput.value.trim().toLocaleLowerCase("ru");
    let visibleCount = 0;
    document.querySelectorAll("[data-store-row]").forEach((row) => {
      const matches = row.dataset.storeSearch.toLocaleLowerCase("ru").includes(query);
      row.hidden = !matches;
      if (matches) visibleCount += 1;
      if (!matches) {
        const button = row.querySelector("[data-store-toggle]");
        const details = document.querySelector(`[data-store-details="${row.dataset.storeRow}"]`);
        button?.setAttribute("aria-expanded", "false");
        row.classList.remove("is-expanded");
        if (details) details.hidden = true;
      }
    });
    if (filterForm) {
      const url = new URL(window.location.href);
      if (searchInput.value.trim()) url.searchParams.set("q", searchInput.value.trim());
      else url.searchParams.delete("q");
      window.history.replaceState(null, "", url);
    }
    const noResults = document.querySelector("[data-store-no-results]");
    if (noResults) noResults.hidden = visibleCount > 0;
  };
  if (filterForm && searchInput) {
    filterForm.addEventListener("submit", (event) => event.preventDefault());
    searchInput.addEventListener("input", applySearch);
    filterForm.querySelector("[data-store-status]")?.addEventListener("change", () => filterForm.submit());
    applySearch();
  }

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
