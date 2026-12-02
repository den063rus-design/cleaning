document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#map-root");
  if (!root) return;
  const error = document.querySelector("#map-error");
  const details = document.querySelector("#store-card");
  error.textContent = "Загружаем карту…";
  error.hidden = false;

  try {
    const points = JSON.parse(document.querySelector("#map-points")?.textContent || "[]");
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const center = points.length ? [points[0].lat, points[0].lon] : [55.3547, 86.0873];
    const map = new ymaps.Map(root, {
      center,
      zoom: points.length ? 13 : 10,
      controls: ["zoomControl", "fullscreenControl"],
    });
    const scheduleUrl = (p) => `/schedule/?${new URLSearchParams({ month: window.CRM_MAP_MONTH, city: p.city_id || "all", store: p.id })}`;
    const storeContent = (p) => `<p>${escapeHtml(p.address)}</p><strong>Уборщики</strong><p>${p.cleaners.length ? p.cleaners.map(escapeHtml).join(", ") : "Пока не назначены"}</p><a href="${escapeHtml(scheduleUrl(p))}">Открыть расписание</a>`;
    const showStore = (p) => {
      details.innerHTML = `<div class="store-map-title"><div><div class="eyebrow">${escapeHtml(p.city)}</div><h2>${escapeHtml(p.name)}</h2></div><button class="close-card" type="button" aria-label="Закрыть">×</button></div><div class="store-map-workers">${storeContent(p)}</div>`;
      details.hidden = false;
      details.querySelector(".close-card").addEventListener("click", () => { details.hidden = true; });
    };

    if (points.length) {
      const clusterer = new ymaps.Clusterer({ preset: "islands#greenClusterIcons", gridSize: 64 });
      const markers = points.map((p) => {
        const marker = new ymaps.Placemark([p.lat, p.lon], {
          hintContent: escapeHtml(p.name),
          balloonContentHeader: escapeHtml(p.name),
          balloonContentBody: storeContent(p),
        }, { preset: "islands#greenDotIcon", hideIconOnBalloonOpen: false });
        marker.events.add("click", () => showStore(p));
        return marker;
      });
      clusterer.add(markers);
      map.geoObjects.add(clusterer);
      const focused = points.find((p) => String(p.id) === root.dataset.storeId);
      if (focused) {
        map.setCenter([focused.lat, focused.lon], 16);
        showStore(focused);
      } else if (points.length > 1) {
        map.setBounds(clusterer.getBounds(), { checkZoomRange: true, zoomMargin: 48 }).then(
          () => { if (map.getZoom() > 16) map.setZoom(16); },
          (e) => console.error("Не удалось подобрать масштаб карты:", e)
        );
      }
    }
    error.hidden = true;
  } catch (e) {
    console.error("Не удалось открыть карту магазинов:", e);
    error.textContent = e.message || "Не удалось открыть карту магазинов.";
    error.hidden = false;
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "btn btn-outline-primary btn-sm mt-3";
    retry.textContent = "Повторить загрузку";
    retry.addEventListener("click", () => window.location.reload());
    error.appendChild(retry);
  }
});

function escapeHtml(value) {
  const el = document.createElement("span");
  el.textContent = value == null ? "" : String(value);
  return el.innerHTML;
}
