document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#store-map-editor");
  if (!root) return;
  const message = document.querySelector("#map-editor-message");
  const latitude = document.querySelector("#id_latitude");
  const longitude = document.querySelector("#id_longitude");
  const coordinatesInput = document.querySelector("#id_coordinates");
  const address = document.querySelector("#id_address");
  const city = document.querySelector("#id_city");
  message.textContent = "Загружаем карту…";

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const readCoordinate = (value) => value.trim() === "" ? NaN : Number(value.replace(",", "."));
    const enteredCoordinates = coordinatesInput?.value.split(",").map(readCoordinate) || [];
    const fieldLatitude = readCoordinate(latitude.value);
    const fieldLongitude = readCoordinate(longitude.value);
    const lat = Number.isFinite(fieldLatitude) ? fieldLatitude : enteredCoordinates[0];
    const lon = Number.isFinite(fieldLongitude) ? fieldLongitude : enteredCoordinates[1];
    const hasCoordinates = Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
    const locationName = () => city?.selectedOptions?.[0]?.textContent?.trim() || "Кемерово";
    const centerForLocation = () => locationName().includes("Томск") ? [56.4846, 84.9476] : [55.3547, 86.0873];
    const center = centerForLocation();
    const initial = hasCoordinates ? [lat, lon] : center;
    const map = new ymaps.Map(root, { center: initial, zoom: hasCoordinates ? 16 : 11, controls: ["zoomControl", "fullscreenControl"] });
    const setValues = (coords, source) => {
      latitude.value = Number(coords[0]).toFixed(6);
      longitude.value = Number(coords[1]).toFixed(6);
      if (coordinatesInput) coordinatesInput.value = `${latitude.value}, ${longitude.value}`;
      message.textContent = source === "address" ? "Точка найдена по адресу. Сохраните магазин." : "Точка выбрана на карте. Сохраните магазин.";
    };
    let marker;
    const place = (coords, source = "manual") => {
      if (marker) marker.geometry.setCoordinates(coords);
      else {
        marker = new ymaps.Placemark(coords, {}, { preset: "islands#greenDotIcon", draggable: true });
        marker.events.add("dragend", () => setValues(marker.geometry.getCoordinates(), "manual"));
        map.geoObjects.add(marker);
      }
      setValues(coords, source);
    };
    const query = () => {
      const region = locationName().includes("Томск") ? "Томская область" : "Кемеровская область";
      return [address.value.trim(), region, "Россия"].filter(Boolean).join(", ");
    };
    let searchId = 0;
    const findAddress = async () => {
      const currentSearch = ++searchId;
      const text = query();
      if (!address.value.trim()) {
        message.textContent = "Укажите адрес, чтобы найти точку.";
        return;
      }
      message.textContent = "Ищем магазин по адресу…";
      try {
        const result = await ymaps.geocode(text, { results: 1 });
        if (currentSearch !== searchId) return;
        const found = result.geoObjects.get(0);
        if (!found) {
          message.textContent = "Адрес не найден. Нажмите на карте, чтобы поставить точку.";
          return;
        }
        const coords = found.geometry.getCoordinates();
        map.setCenter(coords, 17, { duration: 250 });
        place(coords, "address");
      } catch {
        if (currentSearch === searchId) message.textContent = "Не удалось найти адрес. Нажмите на карте, чтобы поставить точку.";
      }
    };
    let timer;
    map.events.add("click", (event) => {
      searchId += 1;
      clearTimeout(timer);
      place(event.get("coords"));
    });
    coordinatesInput?.addEventListener("change", () => {
      const parts = coordinatesInput.value.split(",").map((part) => Number(part.trim()));
      if (parts.length !== 2 || !Number.isFinite(parts[0]) || !Number.isFinite(parts[1]) || Math.abs(parts[0]) > 90 || Math.abs(parts[1]) > 180) return;
      searchId += 1;
      clearTimeout(timer);
      map.setCenter(parts, 16, { duration: 250 });
      place(parts);
    });
    address?.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(findAddress, 600);
    });
    city?.addEventListener("change", () => {
      if (!hasCoordinates) map.setCenter(centerForLocation(), 11);
      findAddress();
    });
    if (hasCoordinates) place(initial, "manual");
    else await findAddress();
  } catch (error) {
    console.error("Не удалось открыть карту выбора координат:", error);
    message.textContent = error.message || "Карта недоступна. Проверьте ключ Яндекс.Карт.";
  }
});
