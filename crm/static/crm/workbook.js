document.addEventListener("DOMContentLoaded", () => {
  const root = document.querySelector("#online-workbook");
  if (!root) return;
  const tabs = [...root.querySelectorAll("[data-workbook-city]")];
  const grid = root.querySelector("[data-workbook-grid]");
  const columns = root.querySelector("[data-workbook-columns]");
  const rows = root.querySelector("[data-workbook-rows]");
  const viewport = root.querySelector("[data-workbook-viewport]");
  const empty = root.querySelector("[data-workbook-empty]");
  const status = root.querySelector("[data-workbook-status]");
  const title = root.querySelector("[data-workbook-title]");
  const updated = root.querySelector("[data-workbook-updated]");
  const downloadLink = root.querySelector("[data-workbook-download]");
  const uploadForms = [...root.querySelectorAll("[data-workbook-upload]")];
  const csrf = root.querySelector("#workbook-csrf input[name=csrfmiddlewaretoken]")?.value;
  const cellUrlTemplate = root.dataset.cellUrlTemplate;
  let activeCity = null;
  let currentBook = null;
  let revision = 0;
  let saveQueue = Promise.resolve();
  const saveTimers = new WeakMap();
  const pendingCells = new Set();
  let loadSequence = 0;

  const showStatus = (message, kind = "saved") => {
    status.textContent = message;
    status.dataset.state = kind;
  };

  const plainText = (cell) => cell.textContent.replace(/\r/g, "");

  const renderWorkbook = (data) => {
    columns.replaceChildren();
    rows.replaceChildren();
    data.columns.forEach((column) => {
      const col = document.createElement("col");
      col.style.width = `${column.width}px`;
      columns.append(col);
    });
    data.rows.forEach((rowData) => {
      const row = document.createElement("tr");
      row.dataset.rowNumber = String(rowData.number);
      if (rowData.height) row.style.height = `${rowData.height}px`;
      if (rowData.hidden) row.hidden = true;
      rowData.cells.forEach((cellData) => {
        const cell = document.createElement("td");
        cell.dataset.address = cellData.address;
        cell.dataset.savedValue = cellData.value;
        cell.textContent = cellData.value;
        cell.contentEditable = String(cellData.editable);
        cell.spellcheck = false;
        cell.tabIndex = cellData.editable ? 0 : -1;
        cell.setAttribute("aria-label", `Ячейка ${cellData.address}`);
        const style = data.styles[cellData.style] || {};
        Object.assign(cell.style, style);
        if (cellData.rowSpan > 1) cell.rowSpan = cellData.rowSpan;
        if (cellData.columnSpan > 1) cell.colSpan = cellData.columnSpan;
        if (cellData.editable) {
          cell.classList.add("workbook-cell-editable");
          cell.addEventListener("input", () => scheduleSave(cell, 450));
          cell.addEventListener("blur", () => scheduleSave(cell, 0));
          cell.addEventListener("keydown", (event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              cell.blur();
            } else if (event.key === "Escape") {
              event.preventDefault();
              cell.textContent = cell.dataset.savedValue;
              cell.blur();
            }
          });
          cell.addEventListener("paste", (event) => {
            event.preventDefault();
            const value = event.clipboardData?.getData("text/plain") || "";
            document.execCommand("insertText", false, value.replace(/[\r\n]+/g, " "));
          });
        } else if (cellData.value) {
          cell.title = "Формула Excel сохранена без изменений";
        }
        row.append(cell);
      });
      rows.append(row);
    });
    grid.dataset.revision = String(data.revision);
    viewport.hidden = false;
    empty.hidden = true;
    title.textContent = `${data.city} · ${data.sheet}`;
    const date = new Date(data.updated);
    updated.textContent = `Обновлено ${date.toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" })}`;
    downloadLink.href = root.dataset.downloadUrlTemplate.replace("/0/", `/${data.id}/`);
    downloadLink.hidden = false;
    showStatus("Изменения сохраняются автоматически");
  };

  const scheduleSave = (cell, delay) => {
    window.clearTimeout(saveTimers.get(cell));
    pendingCells.add(cell);
    saveTimers.set(cell, window.setTimeout(() => saveCell(cell), delay));
  };

  const saveCell = (cell) => {
    const timer = saveTimers.get(cell);
    if (timer) window.clearTimeout(timer);
    pendingCells.delete(cell);
    saveQueue = saveQueue.then(async () => {
      const value = plainText(cell);
      if (value === cell.dataset.savedValue) return;
      const targetBook = currentBook;
      if (!targetBook) return;
      const address = cell.dataset.address;
      showStatus(`Сохраняем ${address}…`, "saving");
      cell.classList.remove("workbook-cell-error");
      try {
        const url = cellUrlTemplate.replace("/0/", `/${targetBook.id}/`);
        const response = await fetch(url, {
          method: "POST",
          credentials: "same-origin",
          keepalive: true,
          headers: { "X-CSRFToken": csrf, Accept: "application/json" },
          body: new URLSearchParams({ sheet: targetBook.sheet, address, value, revision: String(revision) }),
        });
        const result = await response.json().catch(() => ({ error: "Сервер не подтвердил сохранение ячейки." }));
        if (!response.ok) throw new Error(result.error || "Не удалось сохранить ячейку.");
        revision = result.revision;
        cell.dataset.savedValue = value;
        if (plainText(cell) === value) cell.textContent = result.value;
        if (result.linked) {
          showStatus(`Сохранено · ${new Date().toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" })}`);
        } else {
          showStatus("Сохранено в книге Excel; строка пока не связана с записью CRM.", "notice");
        }
        if (plainText(cell) !== cell.dataset.savedValue) scheduleSave(cell, 100);
      } catch (error) {
        cell.classList.add("workbook-cell-error");
        showStatus(error.message || "Не удалось сохранить ячейку.", "error");
      }
    });
    return saveQueue;
  };

  const flushPending = async () => {
    [...pendingCells].forEach((cell) => {
      window.clearTimeout(saveTimers.get(cell));
      saveCell(cell);
    });
    await saveQueue;
    const unsaved = [...root.querySelectorAll(".workbook-cell-editable")]
      .some((cell) => plainText(cell) !== cell.dataset.savedValue);
    if (unsaved) {
      showStatus("Есть несохранённая ячейка. Исправьте ошибку сохранения перед переключением города.", "error");
      return false;
    }
    return true;
  };

  const chooseCity = async (tab) => {
    if (activeCity === tab.dataset.workbookCity && currentBook) return;
    if (!await flushPending()) return;
    const requestSequence = ++loadSequence;
    activeCity = tab.dataset.workbookCity;
    tabs.forEach((item) => {
      const active = item === tab;
      item.classList.toggle("active", active);
      item.setAttribute("aria-selected", String(active));
    });
    uploadForms.forEach((form) => { form.classList.toggle("d-none", form.dataset.workbookUpload !== activeCity); });
    const url = new URL(window.location.href);
    url.searchParams.set("city", activeCity);
    window.history.replaceState(null, "", url);
    viewport.hidden = true;
    empty.hidden = true;
    title.textContent = `Загружаем книгу «${tab.textContent.trim()}»…`;
    showStatus("Загружаем книгу…", "saving");
    if (tab.dataset.hasBook !== "true") {
      currentBook = null;
      downloadLink.hidden = true;
      empty.hidden = false;
      empty.textContent = `Книга «${tab.textContent.trim()}» ещё не подключена. Загрузите исходный Excel ниже: существующие записи обновятся, отсутствующие магазины и сотрудники добавятся.`;
      title.textContent = "Книга не загружена";
      showStatus("Ожидается исходный файл", "notice");
      return;
    }
    try {
      const response = await fetch(tab.dataset.url, { credentials: "same-origin", headers: { Accept: "application/json" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Не удалось загрузить книгу.");
      if (requestSequence !== loadSequence) return;
      currentBook = data;
      revision = data.revision;
      renderWorkbook(data);
    } catch (error) {
      if (requestSequence !== loadSequence) return;
      currentBook = null;
      downloadLink.hidden = true;
      empty.hidden = false;
      empty.textContent = error.message || "Не удалось загрузить книгу. Обновите страницу и повторите попытку.";
      title.textContent = "Не удалось открыть книгу";
      showStatus("Ошибка загрузки", "error");
    }
  };

  tabs.forEach((tab) => tab.addEventListener("click", () => chooseCity(tab)));
  downloadLink.addEventListener("click", async (event) => {
    event.preventDefault();
    if (await flushPending()) window.location.assign(downloadLink.href);
  });
  uploadForms.forEach((form) => {
    form.addEventListener("submit", (event) => {
      const input = form.querySelector('input[type="file"]');
      if (!input.files.length) {
        event.preventDefault();
        showStatus("Сначала выберите файл Excel.", "error");
        return;
      }
      const button = form.querySelector("button[type=submit]");
      button.disabled = true;
      button.textContent = "Загружаем…";
    });
  });

  const initial = tabs.find((tab) => tab.classList.contains("active")) || tabs[0];
  if (initial) chooseCity(initial);
});
