document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#map-root");
  const error = document.querySelector("#map-error");
  const details = document.querySelector("#store-card");
  const points = JSON.parse(document.querySelector("#map-points")?.textContent || "[]");
  const apiKey = root?.dataset.apiKey;
  const showError = (text) => {
    error.textContent = text;
    error.hidden = false;
  };
  if (!apiKey) {
    showError("Ключ Яндекс.Карт пока не настроен. Администратор может добавить его в разделе «Настройки».");
    return;
  }
  try {
    const script = document.createElement("script");
    script.src = `https://api-maps.yandex.ru/v3/?apikey=${encodeURIComponent(apiKey)}&lang=ru_RU`;
    script.async = true;
    document.head.appendChild(script);
    await new Promise((resolve, reject) => { script.onload = resolve; script.onerror = reject; });
    await ymaps3.ready;
    const { YMap, YMapDefaultSchemeLayer, YMapDefaultFeaturesLayer, YMapMarker } = ymaps3;
    ymaps3.import.registerCdn("https://cdn.jsdelivr.net/npm/{package}", ["@yandex/ymaps3-clusterer@0.0.1"]);
    const { YMapClusterer, clusterByGrid } = await ymaps3.import("@yandex/ymaps3-clusterer");
    const center = points.length ? [points.reduce((sum, p) => sum + p.lon, 0) / points.length, points.reduce((sum, p) => sum + p.lat, 0) / points.length] : [86.0873, 55.3547];
    const map = new YMap(root, { location: { center, zoom: points.length ? 10 : 6 } });
    map.addChild(new YMapDefaultSchemeLayer()).addChild(new YMapDefaultFeaturesLayer({ zIndex: 1800 }));
    const features = points.map((p) => ({ type: "Feature", id: p.id, geometry: { coordinates: [p.lon, p.lat] }, properties: p }));
    const showStore = (p) => {
      details.hidden = false;
      details.innerHTML = `<div class="store-map-title"><div><div class="eyebrow">${escapeHtml(p.city)}</div><h2>${escapeHtml(p.name)}</h2><p>${escapeHtml(p.address)}</p></div><button class="close-card" type="button" aria-label="Закрыть">×</button></div><div class="store-map-workers"><strong>Уборщики</strong><p>${p.cleaners.length ? p.cleaners.map(escapeHtml).join(", ") : "Пока не назначены"}</p></div><a class="btn btn-primary btn-sm" href="/schedule/?month=${window.CRM_MAP_MONTH}&city=${p.city_id || "all"}&store=${p.id}">Открыть расписание</a>`;
      details.querySelector(".close-card").addEventListener("click", () => { details.hidden = true; });
    };
    const marker = (feature) => {
      const el = document.createElement("button");
      el.className = "map-pin";
      el.type = "button";
      el.textContent = "⌖";
      el.setAttribute("aria-label", feature.properties.name);
      el.addEventListener("click", () => showStore(feature.properties));
      return new YMapMarker({ coordinates: feature.geometry.coordinates }, el);
    };
    const cluster = (coordinates, clustered) => {
      const el = document.createElement("div");
      el.className = "map-cluster";
      el.textContent = String(clustered.length);
      return new YMapMarker({ coordinates }, el);
    };
    if (features.length) map.addChild(new YMapClusterer({ method: clusterByGrid({ gridSize: 64 }), features, marker, cluster }));
  } catch (e) {
    console.error("Не удалось инициализировать Яндекс.Карты:", e);
    showError("Карта не загрузилась. Проверьте ключ в разделе «Настройки», доступность API Яндекс.Карт и разрешённый HTTP Referer для домена CRM. Подробности доступны в консоли браузера.");
  }
});

function escapeHtml(value) {
  const el = document.createElement("span");
  el.textContent = value || "";
  return el.innerHTML;
}
