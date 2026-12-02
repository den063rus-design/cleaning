document.addEventListener("DOMContentLoaded", () => {
  const submit = (form) => {
    if (form.requestSubmit) form.requestSubmit();
    else form.submit();
  };

  document.querySelectorAll("form[data-auto-filter]").forEach((form) => {
    let timer;
    form.querySelectorAll("[data-filter-change]").forEach((control) => {
      control.addEventListener("change", () => {
        const nameToClear = control.dataset.clearFilter;
        if (nameToClear) {
          const dependent = form.elements.namedItem(nameToClear);
          if (dependent) dependent.value = "";
        }
        submit(form);
      });
    });
    form.querySelectorAll("[data-filter-search]").forEach((control) => {
      control.addEventListener("input", () => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => submit(form), 400);
      });
    });
  });

  document.querySelectorAll("form[data-schedule-assignment]").forEach((form) => {
    const storeSelect = form.querySelector('[name="store"]');
    const cleanerSelect = form.querySelector('[name="cleaner"]');
    const urlTemplate = form.dataset.cleanerUrl;
    if (!storeSelect || !cleanerSelect || !urlTemplate) return;

    let requestNumber = 0;
    storeSelect.addEventListener("change", async () => {
      const storeId = storeSelect.value;
      const currentRequest = ++requestNumber;
      cleanerSelect.replaceChildren(new Option(
        storeId ? "Загружаем уборщиков…" : "Сначала выберите магазин", ""
      ));
      cleanerSelect.disabled = true;
      if (!storeId) return;

      const url = urlTemplate.replace("/0/cleaners/", `/${encodeURIComponent(storeId)}/cleaners/`);
      try {
        const response = await fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Не удалось загрузить список уборщиков.");
        if (currentRequest !== requestNumber) return;
        cleanerSelect.replaceChildren(new Option(
          data.cleaners.length ? "Выберите уборщика" : "К магазину не привязаны активные уборщики", ""
        ));
        data.cleaners.forEach((cleaner) => cleanerSelect.add(new Option(cleaner.name, cleaner.id)));
        cleanerSelect.disabled = data.cleaners.length === 0;
      } catch (error) {
        if (currentRequest !== requestNumber) return;
        cleanerSelect.replaceChildren(new Option("Не удалось загрузить список. Попробуйте ещё раз.", ""));
        cleanerSelect.disabled = true;
        console.error("Не удалось загрузить уборщиков магазина", error);
      }
    });
  });
});
