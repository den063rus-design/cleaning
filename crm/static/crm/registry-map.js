document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#registry-map-root");
  if (!root) return;
  const error = document.querySelector("#registry-map-error");
  const summary = document.querySelector("#registry-map-summary");
  const points = JSON.parse(document.querySelector("#registry-map-points")?.textContent || "[]");
  const csrf = document.querySelector("#registry-csrf input[name=csrfmiddlewaretoken]")?.value;
  const centers = (root.dataset.center || "55.3547,86.0873").split(",").map(Number);
  error.textContent = "Загружаем карту…";
  error.hidden = false;

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const map = new ymaps.Map(root, { center: centers, zoom: 10, controls: ["zoomControl", "fullscreenControl"] });
    const mappedIds = new Set();
    const openStore = (point) => {
      const params = new URLSearchParams({ city: String(point.city_id), store: String(point.id) });
      window.location.href = `/registry/?${params}`;
    };
    const addMarker = (point, coords) => {
      const marker = new ymaps.Placemark(coords, {
        hintContent: point.name,
        balloonContentHeader: point.name,
        balloonContentBody: point.address,
      }, { preset: "islands#greenDotIcon" });
      marker.events.add("click", () => openStore(point));
      map.geoObjects.add(marker);
      mappedIds.add(String(point.id));
      return marker;
    };
    const setSummary = (message) => {
      if (summary) summary.textContent = message;
    };
    const hasCoordinates = (point) => point.lat !== null && point.lat !== "" && point.lon !== null && point.lon !== ""
      && Number.isFinite(Number(point.lat)) && Number.isFinite(Number(point.lon));
    const known = points.filter(hasCoordinates);
    known.forEach((point) => addMarker(point, [Number(point.lat), Number(point.lon)]));
    error.hidden = true;
    setSummary(`Магазинов на карте: ${mappedIds.size} из ${points.length}`);

    const savePoint = async (point, coords) => {
      if (root.dataset.saveCoordinates !== "true" || !csrf) return { saved: true };
      const body = new URLSearchParams({
        csrfmiddlewaretoken: csrf,
        latitude: Number(coords[0]).toFixed(6),
        longitude: Number(coords[1]).toFixed(6),
        address: point.address || "",
      });
      const response = await fetch(`/registry/stores/${point.id}/coordinates/`, {
        method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf }, body,
      });
      let result = {};
      try { result = await response.json(); } catch { /* Ответ сервера может быть пустым. */ }
      return { saved: response.ok, message: result.error || result.message || `Ошибка сохранения (${response.status}).` };
    };
    const locate = async (point) => {
      const status = document.querySelector(`[data-store-status="${point.id}"]`);
      if (!point.address?.trim()) {
        if (status) status.textContent = "Адрес не указан. Добавьте адрес в настройках магазина.";
        return false;
      }
      const region = point.city === "Томск" ? "Томская область" : "Кемеровская область";
      const queries = [
        `${point.address}, ${region}, Россия`,
        `${point.city}, ${point.address}, Россия`,
        point.address,
      ].filter((query, index, all) => all.indexOf(query) === index);
      let lastError = null;
      for (const query of queries) {
        try {
          const result = await ymaps.geocode(query, { results: 5 });
          const found = result.geoObjects.get(0);
          if (!found) continue;
          const coords = found.geometry?.getCoordinates();
          if (!coords || !Number.isFinite(Number(coords[0])) || !Number.isFinite(Number(coords[1]))) continue;
          addMarker(point, [Number(coords[0]), Number(coords[1])]);
          try {
            const saved = await savePoint(point, coords);
            if (status) status.textContent = saved.saved
              ? "Точка найдена и сохранена."
              : `Точка показана; не удалось сохранить координаты: ${saved.message}`;
          } catch (cause) {
            console.error("Не удалось сохранить координаты магазина", { id: point.id, error: cause });
            if (status) status.textContent = `Точка показана, но не сохранена на сервере: ${cause?.message || "ошибка соединения"}`;
          }
          return true;
        } catch (cause) {
          lastError = cause;
        }
      }
      if (lastError) {
        console.error("Ошибка поиска адреса магазина на карте", { id: point.id, error: lastError });
        const reason = lastError?.message || "Сервис геокодирования не ответил.";
        if (status) status.textContent = `Ошибка поиска адреса: ${reason} Проверьте доступность Геокодера Яндекса.`;
      } else if (status) {
        status.textContent = "Адрес не найден. Уточните адрес в настройках магазина.";
      }
      return false;
    };

    const missing = points.filter((point) => !hasCoordinates(point));
    let completed = 0;
    for (const point of missing) {
      const found = await locate(point);
      completed += 1;
      setSummary(`Магазинов на карте: ${mappedIds.size} из ${points.length}. Поиск адресов: ${completed} из ${missing.length}`);
      if (!found) await new Promise((resolve) => setTimeout(resolve, 350));
    }
    const notFound = points.length - mappedIds.size;
    setSummary(notFound
      ? `Магазинов на карте: ${mappedIds.size} из ${points.length}. Не удалось определить адрес: ${notFound}.`
      : `На карте отмечены все магазины: ${mappedIds.size}.`);
    const bounds = map.geoObjects.getBounds();
    if (bounds) {
      await map.setBounds(bounds, { checkZoomRange: true, zoomMargin: 48 });
      if (map.getZoom() > 15) map.setZoom(15);
    }
  } catch (cause) {
    console.error("Не удалось открыть карту реестра:", cause);
    error.replaceChildren();
    error.append("Карта не загрузилась. Проверьте подключение и ключ Яндекс.Карт в настройках.");
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn btn-outline-primary btn-sm mt-3";
    retry.textContent = "Повторить загрузку";
    retry.addEventListener("click", () => window.location.reload());
    error.append(retry);
    error.hidden = false;
  }
});
