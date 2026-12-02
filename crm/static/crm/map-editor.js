document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#store-map-editor");
  if (!root) return;
  const message = document.querySelector("#map-editor-message");
  const latitude = document.querySelector("#id_latitude");
  const longitude = document.querySelector("#id_longitude");
  const coordinatesInput = document.querySelector("#id_coordinates");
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
    const initial = hasCoordinates ? [lat, lon] : centerForLocation();
    const map = new ymaps.Map(root, { center: initial, zoom: hasCoordinates ? 16 : 11, controls: ["zoomControl", "fullscreenControl"] });
    const setValues = (coords) => {
      latitude.value = Number(coords[0]).toFixed(6);
      longitude.value = Number(coords[1]).toFixed(6);
      if (coordinatesInput) coordinatesInput.value = `${latitude.value}, ${longitude.value}`;
      message.textContent = "Точка выбрана. Сохраните магазин, чтобы записать координаты.";
    };
    let marker;
    const place = (coords) => {
      if (marker) marker.geometry.setCoordinates(coords);
      else {
        marker = new ymaps.Placemark(coords, {}, { preset: "islands#greenDotIcon", draggable: true });
        marker.events.add("dragend", () => setValues(marker.geometry.getCoordinates()));
        map.geoObjects.add(marker);
      }
      setValues(coords);
    };

    map.events.add("click", (event) => place(event.get("coords")));
    coordinatesInput?.addEventListener("change", () => {
      const parts = coordinatesInput.value.split(",").map((part) => readCoordinate(part));
      if (parts.length !== 2 || !Number.isFinite(parts[0]) || !Number.isFinite(parts[1]) || Math.abs(parts[0]) > 90 || Math.abs(parts[1]) > 180) return;
      map.setCenter(parts, 16, { duration: 250 });
      place(parts);
    });
    city?.addEventListener("change", () => {
      if (!hasCoordinates) map.setCenter(centerForLocation(), 11);
    });
    if (hasCoordinates) place(initial, "manual");
    else message.textContent = "Нажмите на карте, чтобы поставить точку, или введите координаты вручную.";
  } catch (error) {
    console.error("Не удалось открыть карту выбора координат:", error);
    message.textContent = error.message || "Карта недоступна. Проверьте ключ Яндекс.Карт.";
  }
});
