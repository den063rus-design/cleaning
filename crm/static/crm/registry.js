document.addEventListener("DOMContentLoaded", () => {
  const storePicker = document.querySelector("[data-registry-store-picker]");
  if (storePicker) {
    const form = storePicker.closest("form");
    const value = storePicker.querySelector("input[name=map_store]");
    const trigger = storePicker.querySelector(".registry-store-trigger");
    const list = storePicker.querySelector(".registry-store-options-panel");
    const options = [...storePicker.querySelectorAll("[role=option]")];

    const closeStoreList = (restoreFocus = false) => {
      list.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
      if (restoreFocus) trigger.focus();
    };

    const openStoreList = (focusSelected = false) => {
      list.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      const selected = options.find((option) => option.dataset.storeValue === value.value) || options[0];
      (focusSelected ? selected : options[0])?.focus();
    };

    trigger.addEventListener("click", () => {
      if (list.hidden) openStoreList(true);
      else closeStoreList();
    });

    options.forEach((option, index) => {
      option.addEventListener("click", () => {
        value.value = option.dataset.storeValue;
        form.submit();
      });
      option.addEventListener("keydown", (event) => {
        let nextIndex = null;
        if (event.key === "ArrowDown") nextIndex = (index + 1) % options.length;
        if (event.key === "ArrowUp") nextIndex = (index - 1 + options.length) % options.length;
        if (event.key === "Home") nextIndex = 0;
        if (event.key === "End") nextIndex = options.length - 1;
        if (nextIndex !== null) {
          event.preventDefault();
          options[nextIndex].focus();
        } else if (event.key === "Escape") {
          event.preventDefault();
          closeStoreList(true);
        }
      });
    });

    document.addEventListener("click", (event) => {
      if (!storePicker.contains(event.target)) closeStoreList();
    });
  }

  const csrf = document.querySelector("#registry-csrf input[name=csrfmiddlewaretoken]")?.value;
  document.querySelectorAll(".registry-cell").forEach((cell) => {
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
    cell.querySelector(".cell-display").addEventListener("dblclick", start);
    cell.querySelector(".cell-save").addEventListener("click", save);
    cell.querySelector(".cell-cancel").addEventListener("click", cancel);
    editor.addEventListener("keydown", (event) => {
      if (event.isComposing) return;
      if (event.key === "Escape") { event.preventDefault(); cancel(); }
      if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); save(); }
    });
  });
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
