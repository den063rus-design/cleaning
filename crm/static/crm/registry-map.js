document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#registry-map-root");
  if (!root) return;
  const error = document.querySelector("#registry-map-error");
  const summary = document.querySelector("#registry-map-summary");
  const searchForm = document.querySelector("#registry-map-search");
  const searchInput = document.querySelector("#registry-map-search-input");
  const searchStatus = document.querySelector("#registry-map-search-status");
  const searchButton = searchForm?.querySelector("button[type=submit]");
  const points = JSON.parse(document.querySelector("#registry-map-points")?.textContent || "[]");
  const centers = (root.dataset.center || "55.3547,86.0873").split(",").map(Number);
  if (searchButton) searchButton.disabled = true;
  searchForm?.addEventListener("submit", (event) => event.preventDefault());
  error.textContent = "Загружаем карту…";
  error.hidden = false;

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const map = new ymaps.Map(root, { center: centers, zoom: 10, controls: ["zoomControl", "fullscreenControl"] });
    if (searchButton) searchButton.disabled = false;
    const mappedIds = new Set();
    const openStore = (point) => {
      const params = new URLSearchParams({ city: String(point.city_id), store: String(point.id), map_store: String(point.id) });
      window.location.href = `/registry/?${params}`;
    };
    const hasCoordinates = (point) => point.lat !== null && point.lat !== "" && point.lon !== null && point.lon !== ""
      && Number.isFinite(Number(point.lat)) && Number.isFinite(Number(point.lon));

    points.filter(hasCoordinates).forEach((point) => {
      const marker = new ymaps.Placemark([Number(point.lat), Number(point.lon)], {
        hintContent: point.name,
        balloonContentHeader: point.name,
        balloonContentBody: point.address || "Адрес не указан",
      }, { preset: "islands#greenDotIcon" });
      marker.events.add("click", () => openStore(point));
      map.geoObjects.add(marker);
      mappedIds.add(String(point.id));
    });

    let searchMarker = null;
    let searchInProgress = false;
    searchForm?.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (searchInProgress) return;
      const address = searchInput.value.trim();
      if (!address) {
        searchStatus.textContent = "Введите адрес для поиска.";
        searchInput.focus();
        return;
      }

      searchInProgress = true;
      searchButton.disabled = true;
      searchStatus.textContent = "Ищем адрес…";
      if (summary) summary.textContent = "";
      const city = root.dataset.city || "";
      const query = city && !address.toLocaleLowerCase("ru-RU").includes(city.toLocaleLowerCase("ru-RU"))
        ? `${address}, ${city}`
        : address;

      try {
        const result = await ymaps.geocode(query, { results: 1 });
        const geoObject = result.geoObjects.get(0);
        if (!geoObject) {
          searchStatus.textContent = "Адрес не найден. Уточните адрес или добавьте город.";
          return;
        }

        if (searchMarker) map.geoObjects.remove(searchMarker);
        const coordinates = geoObject.geometry.getCoordinates();
        const foundAddress = geoObject.getAddressLine() || geoObject.properties.get("name") || query;
        searchMarker = new ymaps.Placemark(coordinates, {
          hintContent: foundAddress,
          balloonContentHeader: "Точка поиска",
          balloonContentBody: foundAddress,
        }, { preset: "islands#redDotIcon" });
        map.geoObjects.add(searchMarker);
        map.setCenter(coordinates, 16);
        searchStatus.textContent = `Найдено: ${foundAddress}. Точка временная, в CRM не сохраняется.`;
      } catch (cause) {
        console.error("Не удалось найти адрес на карте:", cause);
        searchStatus.textContent = "Поиск не сработал. Проверьте адрес и доступность Геокодера Яндекса для ключа.";
      } finally {
        searchInProgress = false;
        searchButton.disabled = false;
      }
    });

    error.hidden = true;
    if (summary && root.dataset.filteredStore === "true") {
      summary.textContent = mappedIds.size
        ? "На карте показан только выбранный магазин."
        : "У выбранного магазина не задана гео-точка.";
    } else if (summary) {
      const missing = points.length - mappedIds.size;
      summary.textContent = missing
        ? `Точек на карте: ${mappedIds.size} из ${points.length}. Для ${missing} магазинов гео-точка не задана.`
        : `На карте отмечены все магазины: ${mappedIds.size}.`;
    }
    const bounds = map.geoObjects.getBounds();
    if (root.dataset.filteredStore === "true" && mappedIds.size === 1) {
      const point = points.find(hasCoordinates);
      if (point) map.setCenter([Number(point.lat), Number(point.lon)], 15);
    } else if (bounds) {
      await map.setBounds(bounds, { checkZoomRange: true, zoomMargin: 48 });
      if (map.getZoom() > 15) map.setZoom(15);
    }
  } catch (cause) {
    console.error("Не удалось открыть карту реестра:", cause);
    if (searchStatus) searchStatus.textContent = "Поиск адреса станет доступен после загрузки карты.";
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
