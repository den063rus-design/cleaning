const initializeRegistryCells = (root = document) => {
  const csrf = document.querySelector("#registry-csrf input[name=csrfmiddlewaretoken]")?.value;
  root.querySelectorAll(".registry-cell").forEach((cell) => {
    if (cell.dataset.registryInitialized === "true") return;
    cell.dataset.registryInitialized = "true";
    const view = cell.querySelector(".registry-cell-view");
    const editor = cell.querySelector(".registry-cell-editor");
    const input = cell.querySelector(".cell-input");
    const status = cell.querySelector(".cell-status");
    let saved = input.value;
    let saving = false;
    const start = () => {
      if (saving) return;
      input.value = saved;
      view.hidden = true;
      editor.hidden = false;
      status.textContent = "";
      status.classList.remove("error");
      input.focus();
    };
    const cancel = () => {
      if (saving) return;
      input.value = saved;
      editor.hidden = true;
      view.hidden = false;
      status.textContent = "Изменение отменено";
    };
    const save = async () => {
      if (saving) return;
      saving = true;
      editor.querySelectorAll("input,textarea,select,button").forEach((el) => { el.disabled = true; });
      status.textContent = "Сохраняем…";
      status.classList.remove("error");
      try {
        const response = await fetch(cell.dataset.url, {
          method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf },
          body: new URLSearchParams({ field: cell.dataset.field, value: input.value, original: cell.dataset.original }),
        });
        const data = await response.json().catch(() => ({ error: "Сервер не принял изменение. Проверьте вход в CRM и повторите сохранение." }));
        if (!response.ok || data.error || typeof data.value !== "string") throw new Error(data.error || "Не удалось сохранить изменение.");
        document.querySelectorAll(".registry-cell").forEach((other) => {
          if (other.dataset.url === cell.dataset.url && other.dataset.field === cell.dataset.field) {
            if (other !== cell && !other.querySelector(".registry-cell-editor").hidden) return;
            other.dataset.original = data.value;
            other.querySelector(".cell-display").textContent = data.display || "—";
            other.querySelector(".cell-input").value = data.value;
            other.dispatchEvent(new CustomEvent("registry-saved", { detail: data.value }));
          }
        });
        view.hidden = false;
        editor.hidden = true;
        status.textContent = "Сохранено";
        if (cell.dataset.field === "role") window.location.reload();
      } catch (error) {
        status.textContent = error.message || "Ошибка соединения. Изменение не сохранено.";
        status.classList.add("error");
      } finally {
        saving = false;
        editor.querySelectorAll("input,textarea,select,button").forEach((el) => { el.disabled = false; });
      }
    };
    cell.addEventListener("registry-saved", (event) => { saved = event.detail; });
    cell.querySelector(".cell-edit").addEventListener("click", start);
    if (cell.dataset.editOnDblclick === "true") view.addEventListener("dblclick", start);
    else cell.querySelector(".cell-display").addEventListener("dblclick", start);
    cell.querySelector(".cell-save").addEventListener("click", save);
    cell.querySelector(".cell-cancel").addEventListener("click", cancel);
    editor.addEventListener("keydown", (event) => {
      if (event.isComposing) return;
      if (event.key === "Escape") { event.preventDefault(); cancel(); }
      if (event.key === "Enter" && !event.shiftKey && !(input.tagName === "TEXTAREA" && cell.dataset.enterNewline === "true")) {
        event.preventDefault();
        save();
      }
    });
  });
};

document.addEventListener("registry:content-loaded", (event) => initializeRegistryCells(event.detail.root));

document.addEventListener("DOMContentLoaded", () => {
  const registryRoot = document.querySelector("#registry-map-root");
  const citySelect = document.querySelector("#city-select");
  const storePicker = document.querySelector("[data-registry-store-picker]");
  if (storePicker) {
    const form = storePicker.closest("form");
    const value = storePicker.querySelector("input[name=map_store]");
    const trigger = storePicker.querySelector(".registry-store-trigger");
    const triggerName = trigger.querySelector("strong");
    const triggerAddress = trigger.querySelector("small");
    const list = storePicker.querySelector(".registry-store-options-panel");
    const options = () => [...storePicker.querySelectorAll("[role=option]")];
    const closeStoreList = (restoreFocus = false) => {
      list.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
      if (restoreFocus) trigger.focus();
    };
    const openStoreList = (focusSelected = false) => {
      list.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      const choices = options();
      const selected = choices.find((option) => option.dataset.storeValue === value.value) || choices[0];
      (focusSelected ? selected : choices[0])?.focus();
    };
    const selectStore = (option) => {
      value.value = option.dataset.storeValue;
      options().forEach((item) => {
        const selected = item === option;
        item.classList.toggle("selected", selected);
        item.setAttribute("aria-selected", String(selected));
      });
      triggerName.textContent = option.querySelector("strong")?.textContent || "Все магазины";
      triggerAddress.textContent = option.querySelector("small")?.textContent || "Список магазинов выбранного города";
      closeStoreList();
      if (!registryRoot) {
        form.submit();
        return;
      }
      const url = new URL(window.location.href);
      if (value.value) url.searchParams.set("map_store", value.value);
      else url.searchParams.delete("map_store");
      url.searchParams.delete("store");
      window.history.pushState(null, "", url);
      window.dispatchEvent(new CustomEvent("registry:store-change", { detail: { storeId: value.value } }));
    };

    trigger.addEventListener("click", () => {
      if (list.hidden) openStoreList(true);
      else closeStoreList();
    });
    list.addEventListener("click", (event) => {
      const option = event.target.closest("[role=option]");
      if (option) selectStore(option);
    });
    list.addEventListener("keydown", (event) => {
      const choices = options();
      const index = choices.indexOf(event.target.closest("[role=option]"));
      if (index < 0) return;
      let nextIndex = null;
      if (event.key === "ArrowDown") nextIndex = (index + 1) % choices.length;
      if (event.key === "ArrowUp") nextIndex = (index - 1 + choices.length) % choices.length;
      if (event.key === "Home") nextIndex = 0;
      if (event.key === "End") nextIndex = choices.length - 1;
      if (nextIndex !== null) {
        event.preventDefault();
        choices[nextIndex].focus();
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        selectStore(choices[index]);
      } else if (event.key === "Escape") {
        event.preventDefault();
        closeStoreList(true);
      }
    });
    document.addEventListener("click", (event) => {
      if (!storePicker.contains(event.target)) closeStoreList();
    });

    window.addEventListener("registry:city-data", (event) => {
      value.value = "";
      triggerName.textContent = "Все магазины";
      triggerAddress.textContent = "Список магазинов выбранного города";
      list.replaceChildren();
      const all = document.createElement("button");
      all.className = "registry-store-option selected";
      all.type = "button";
      all.setAttribute("role", "option");
      all.setAttribute("aria-selected", "true");
      all.dataset.storeValue = "";
      all.innerHTML = "<strong>Все магазины</strong><small>Список магазинов выбранного города</small>";
      list.append(all);
      event.detail.points.forEach((point) => {
        const option = document.createElement("button");
        option.className = "registry-store-option";
        option.type = "button";
        option.setAttribute("role", "option");
        option.setAttribute("aria-selected", "false");
        option.dataset.storeValue = String(point.id);
        const name = document.createElement("strong");
        name.textContent = point.name;
        const address = document.createElement("small");
        address.textContent = point.address || "Адрес не указан";
        option.append(name, address);
        list.append(option);
      });
    });
  }

  citySelect?.addEventListener("change", async () => {
    if (!registryRoot) {
      const mapStore = citySelect.form.elements.namedItem("map_store");
      if (mapStore) mapStore.value = "";
      citySelect.form.submit();
      return;
    }
    citySelect.disabled = true;
    const summary = document.querySelector("#registry-map-summary");
    if (summary) summary.textContent = "Загружаем магазины города…";
    try {
      const response = await fetch(`${registryRoot.dataset.dataUrl}?city=${encodeURIComponent(citySelect.value)}`, {
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Не удалось загрузить список магазинов.");
      registryRoot._mapPoints = data.points;
      registryRoot.dataset.cityId = String(data.city.id);
      registryRoot.dataset.city = data.city.name;
      registryRoot.dataset.center = data.center.join(",");
      registryRoot.dataset.filteredStore = "false";
      registryRoot.dataset.selectedStore = "";
      window.dispatchEvent(new CustomEvent("registry:city-data", { detail: data }));
      window.dispatchEvent(new CustomEvent("registry:city-change", { detail: data }));
      const url = new URL(window.location.href);
      url.searchParams.set("city", String(data.city.id));
      url.searchParams.delete("map_store");
      url.searchParams.delete("store");
      window.history.pushState(null, "", url);
    } catch (error) {
      if (registryRoot.dataset.cityId) citySelect.value = registryRoot.dataset.cityId;
      if (summary) summary.textContent = error.message || "Не удалось загрузить список магазинов.";
    } finally {
      citySelect.disabled = false;
    }
  });

  initializeRegistryCells();
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => { if (!window.confirm(form.dataset.confirm)) event.preventDefault(); });
  });
  document.querySelector("#registry-city")?.addEventListener("change", (event) => event.target.form.submit());
  const preview = document.querySelector("#import-confirm");
  if (preview) {
    const count = () => {
      let stores = 0, people = 0, vacancies = 0;
      preview.querySelectorAll(".import-store").forEach((group) => {
        const action = group.querySelector(".import-store-action select").value;
        if (action === "skip") return;
        if (action === "new") stores += 1;
        group.querySelectorAll(".import-person-action select").forEach((select) => {
          if (select.value === "new") people += 1;
          if (select.value === "vacancy") vacancies += 1;
        });
      });
      document.querySelector("#import-store-count").textContent = stores;
      document.querySelector("#import-person-count").textContent = people;
      document.querySelector("#import-vacancy-count").textContent = vacancies;
    };
    preview.addEventListener("change", count);
    count();
  }
});
