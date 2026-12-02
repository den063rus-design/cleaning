document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#registry-map-root");
  if (!root) return;
  const error = document.querySelector("#registry-map-error");
  const points = JSON.parse(document.querySelector("#registry-map-points")?.textContent || "[]");
  const csrf = document.querySelector("#registry-csrf input[name=csrfmiddlewaretoken]")?.value;
  const centers = (root.dataset.center || "55.3547,86.0873").split(",").map(Number);
  error.textContent = "Загружаем карту…";
  error.hidden = false;

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const map = new ymaps.Map(root, { center: centers, zoom: 10, controls: ["zoomControl", "fullscreenControl"] });
    const clusterer = new ymaps.Clusterer({ preset: "islands#greenClusterIcons", gridSize: 64 });
    map.geoObjects.add(clusterer);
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
      clusterer.add(marker);
      return marker;
    };
    const known = points.filter((point) => Number.isFinite(point.lat) && Number.isFinite(point.lon));
    known.forEach((point) => addMarker(point, [point.lat, point.lon]));
    error.hidden = true;

    const savePoint = async (point, coords) => {
      if (root.dataset.saveCoordinates !== "true" || !csrf) return true;
      const body = new URLSearchParams({
        csrfmiddlewaretoken: csrf,
        latitude: Number(coords[0]).toFixed(6),
        longitude: Number(coords[1]).toFixed(6),
        address: point.address || "",
      });
      const response = await fetch(`/registry/stores/${point.id}/coordinates/`, {
        method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf }, body,
      });
      return response.ok;
    };
    const locate = async (point) => {
      const status = document.querySelector(`[data-store-status="${point.id}"]`);
      if (!point.address?.trim()) {
        if (status) status.textContent = "Адрес не указан. Точку можно выбрать в настройках магазина.";
        return;
      }
      const region = point.city === "Томск" ? "Томская область" : "Кемеровская область";
      try {
        const result = await ymaps.geocode(`${point.address}, ${region}, Россия`, { results: 1 });
        const found = result.geoObjects.get(0);
        if (!found) {
          if (status) status.textContent = "Адрес не найден. Точку можно выбрать в настройках магазина.";
          return;
        }
        const coords = found.geometry.getCoordinates();
        addMarker(point, coords);
        point.lat = coords[0];
        point.lon = coords[1];
        const saved = await savePoint(point, coords);
        if (status) status.textContent = saved ? "Точка найдена по адресу." : "Точка найдена, но координаты не сохранены.";
      } catch {
        if (status) status.textContent = "Не удалось найти адрес. Точку можно выбрать в настройках магазина.";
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
