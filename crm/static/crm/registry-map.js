document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#registry-map-root");
  if (!root) return;
  const error = document.querySelector("#registry-map-error");
  const summary = document.querySelector("#registry-map-summary");
  const searchForm = document.querySelector("#registry-map-search");
  const searchInput = document.querySelector("#registry-map-search-input");
  const searchStatus = document.querySelector("#registry-map-search-status");
  const searchButton = searchForm?.querySelector("button[type=submit]");
  let points = root._mapPoints || JSON.parse(document.querySelector("#registry-map-points")?.textContent || "[]");
  let centers = (root.dataset.center || "55.3547,86.0873").split(",").map(Number);
  if (searchButton) searchButton.disabled = true;
  searchForm?.addEventListener("submit", (event) => event.preventDefault());
  error.textContent = "Загружаем карту…";
  error.hidden = false;

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const map = new ymaps.Map(root, { center: centers, zoom: 10, controls: ["zoomControl", "fullscreenControl"] });
    if (searchButton) searchButton.disabled = false;
    const markers = new Map();
    const hasCoordinates = (point) => point.lat !== null && point.lat !== "" && point.lon !== null && point.lon !== ""
      && Number.isFinite(Number(point.lat)) && Number.isFinite(Number(point.lon));
    const clearMarkers = () => {
      markers.forEach((marker) => map.geoObjects.remove(marker));
      markers.clear();
    };
    const updateSummary = (visiblePoints, selectedStoreId) => {
      if (!summary) return;
      if (selectedStoreId) {
        const selected = points.find((point) => String(point.id) === String(selectedStoreId));
        summary.textContent = selected && hasCoordinates(selected)
          ? "На карте показан только выбранный магазин."
          : "У выбранного магазина не задана гео-точка.";
        return;
      }
      const missing = points.length - visiblePoints.length;
      summary.textContent = missing
        ? `Точек на карте: ${visiblePoints.length} из ${points.length}. Для ${missing} магазинов гео-точка не задана.`
        : `На карте отмечены все магазины: ${visiblePoints.length}.`;
    };
    const renderPoints = async (selectedStoreId = "") => {
      clearMarkers();
      const visiblePoints = points.filter((point) => !selectedStoreId || String(point.id) === String(selectedStoreId));
      visiblePoints.filter(hasCoordinates).forEach((point) => {
        const marker = new ymaps.Placemark([Number(point.lat), Number(point.lon)], {
          hintContent: point.name,
          balloonContentHeader: point.name,
          balloonContentBody: point.address || "Адрес не указан",
        }, { preset: "islands#greenDotIcon" });
        marker.events.add("click", () => {
          const params = new URLSearchParams({ city: String(point.city_id), store: String(point.id), map_store: String(point.id) });
          window.location.href = `/registry/?${params}`;
        });
        map.geoObjects.add(marker);
        markers.set(String(point.id), marker);
      });
      root.dataset.selectedStore = selectedStoreId;
      updateSummary(visiblePoints.filter(hasCoordinates), selectedStoreId);
      const bounds = map.geoObjects.getBounds();
      if (selectedStoreId) {
        const point = visiblePoints.find(hasCoordinates);
        if (point) map.setCenter([Number(point.lat), Number(point.lon)], 15);
        else map.setCenter(centers, 10);
      } else if (bounds) {
        await map.setBounds(bounds, { checkZoomRange: true, zoomMargin: 48 });
        if (map.getZoom() > 15) map.setZoom(15);
      } else {
        map.setCenter(centers, 10);
      }
    };
    await renderPoints(root.dataset.selectedStore || "");

    let searchMarker = null;
    let searchInProgress = false;
    const resetSearchMarker = () => {
      if (searchMarker) map.geoObjects.remove(searchMarker);
      searchMarker = null;
      if (searchStatus) searchStatus.textContent = "";
    };
    window.addEventListener("registry:store-change", (event) => {
      resetSearchMarker();
      renderPoints(event.detail.storeId || "");
    });
    window.addEventListener("registry:city-change", (event) => {
      points = event.detail.points;
      centers = event.detail.center;
      resetSearchMarker();
      renderPoints("");
    });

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
      try {
        const response = await fetch(`/registry/geocode/?${new URLSearchParams({ q: address })}`, {
          headers: { Accept: "application/json" },
          credentials: "same-origin",
        });
        const result = await response.json();
        if (!response.ok) {
          searchStatus.textContent = result.error || "Не удалось выполнить поиск адреса.";
          return;
        }

        if (searchMarker) map.geoObjects.remove(searchMarker);
        const coordinates = [result.latitude, result.longitude];
        const foundAddress = result.address || address;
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
        searchStatus.textContent = "Не удалось связаться с сервером поиска адреса. Обновите страницу и повторите попытку.";
      } finally {
        searchInProgress = false;
        searchButton.disabled = false;
      }
    });

    error.hidden = true;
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
