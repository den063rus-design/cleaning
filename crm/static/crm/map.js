document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#map-root");
  if (!root) return;
  const error = document.querySelector("#map-error");
  const details = document.querySelector("#store-card");
  const points = JSON.parse(document.querySelector("#map-points")?.textContent || "[]");
  const csrf = document.querySelector("#map-csrf input[name=csrfmiddlewaretoken]")?.value;
  const centers = (root.dataset.center || "55.3547,86.0873").split(",").map(Number);
  error.textContent = "Загружаем карту…";
  error.hidden = false;

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const map = new ymaps.Map(root, { center: centers, zoom: 10, controls: ["zoomControl", "fullscreenControl"] });
    const clusterer = new ymaps.Clusterer({ preset: "islands#greenClusterIcons", gridSize: 64 });
    map.geoObjects.add(clusterer);
    const scheduleUrl = (point) => `/schedule/?${new URLSearchParams({ month: window.CRM_MAP_MONTH, city: point.city_id || "all", store: point.id })}`;
    const storeContent = (point) => `<p>${escapeHtml(point.address)}</p><strong>Уборщики</strong><p>${point.cleaners.length ? point.cleaners.map(escapeHtml).join(", ") : "Пока не назначены"}</p><a href="${escapeHtml(scheduleUrl(point))}">Открыть расписание</a>`;
    const showStore = (point) => {
      details.innerHTML = `<div class="store-map-title"><div><div class="eyebrow">${escapeHtml(point.city)}</div><h2>${escapeHtml(point.name)}</h2></div><button class="close-card" type="button" aria-label="Закрыть">×</button></div><div class="store-map-workers">${storeContent(point)}</div>`;
      details.hidden = false;
      details.querySelector(".close-card").addEventListener("click", () => { details.hidden = true; });
    };
    const addMarker = (point, coords) => {
      const marker = new ymaps.Placemark(coords, {
        hintContent: point.name,
        balloonContentHeader: point.name,
        balloonContentBody: storeContent(point),
      }, { preset: "islands#greenDotIcon", hideIconOnBalloonOpen: false });
      marker.events.add("click", () => showStore(point));
      clusterer.add(marker);
    };
    points.filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lon))
      .forEach((point) => addMarker(point, [point.lat, point.lon]));
    error.hidden = true;

    const savePoint = async (point, coords) => {
      if (root.dataset.saveCoordinates !== "true" || !csrf) return true;
      const body = new URLSearchParams({ csrfmiddlewaretoken: csrf, latitude: Number(coords[0]).toFixed(6),
        longitude: Number(coords[1]).toFixed(6), address: point.address || "" });
      const response = await fetch(`/registry/stores/${point.id}/coordinates/`, {
        method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf }, body,
      });
      return response.ok;
    };
    const locate = async (point) => {
      if (!point.address?.trim()) return;
      const region = point.city === "Томск" ? "Томская область" : "Кемеровская область";
      try {
        const result = await ymaps.geocode(`${point.address}, ${region}, Россия`, { results: 1 });
        const found = result.geoObjects.get(0);
        if (!found) return;
        const coords = found.geometry.getCoordinates();
        point.lat = coords[0];
        point.lon = coords[1];
        addMarker(point, coords);
        const saved = await savePoint(point, coords);
        if (saved) {
          document.querySelector(`[data-map-store="${point.id}"]`)?.remove();
          const count = document.querySelector("#map-unlocated-count");
          if (count) count.textContent = String(Math.max(0, Number(count.textContent) - 1));
        }
      } catch {
        console.warn(`Не удалось найти адрес магазина, ID ${point.id}.`);
      }
    };
    const missing = points.filter((point) => !Number.isFinite(point.lat) || !Number.isFinite(point.lon));
    let next = 0;
    const worker = async () => {
      while (next < missing.length) {
        const point = missing[next++];
        await locate(point);
        await new Promise((resolve) => setTimeout(resolve, 180));
      }
    };
    await Promise.all(Array.from({ length: Math.min(3, missing.length) }, worker));
    const bounds = clusterer.getBounds();
    if (bounds) {
      await map.setBounds(bounds, { checkZoomRange: true, zoomMargin: 48 });
      if (map.getZoom() > 15) map.setZoom(15);
    }
    const focused = points.find((point) => String(point.id) === root.dataset.storeId && Number.isFinite(point.lat));
    if (focused) {
      map.setCenter([focused.lat, focused.lon], 16);
      showStore(focused);
    }
  } catch (cause) {
    console.error("Не удалось открыть карту магазинов:", cause);
    error.textContent = cause.message || "Не удалось открыть карту магазинов.";
    error.hidden = false;
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn btn-outline-primary btn-sm mt-3";
    retry.textContent = "Повторить загрузку";
    retry.addEventListener("click", () => window.location.reload());
    error.append(retry);
  }
});

function escapeHtml(value) {
  const element = document.createElement("span");
  element.textContent = value == null ? "" : String(value);
  return element.innerHTML;
}
