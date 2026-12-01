document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#store-map-editor");
  if (!root) return;
  const message = document.querySelector("#map-editor-message");
  const latitude = document.querySelector("#id_latitude");
  const longitude = document.querySelector("#id_longitude");
  message.textContent = "Загружаем карту…";

  try {
    const ymaps = await window.loadCrmMaps(root.dataset.apiKey);
    const readCoordinate = (value) => value.trim() === "" ? NaN : Number(value.replace(",", "."));
    const lat = readCoordinate(latitude.value);
    const lon = readCoordinate(longitude.value);
    const hasCoordinates = Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
    const initial = hasCoordinates ? [lat, lon] : [55.3547, 86.0873];
    const map = new ymaps.Map(root, { center: initial, zoom: 12, controls: ["zoomControl", "fullscreenControl"] });
    const setValues = (coords) => {
      latitude.value = Number(coords[0]).toFixed(6);
      longitude.value = Number(coords[1]).toFixed(6);
      message.textContent = `Выбраны координаты: ${latitude.value}, ${longitude.value}`;
    };
    let marker;
    const place = (coords) => {
      if (marker) {
        marker.geometry.setCoordinates(coords);
      } else {
        marker = new ymaps.Placemark(coords, {}, { preset: "islands#greenDotIcon", draggable: true });
        marker.events.add("dragend", () => setValues(marker.geometry.getCoordinates()));
        map.geoObjects.add(marker);
      }
      setValues(coords);
    };
    map.events.add("click", (event) => place(event.get("coords")));
    if (hasCoordinates) place(initial);
    else message.textContent = "Нажмите на карту, чтобы выбрать координаты магазина.";
  } catch (e) {
    console.error("Не удалось открыть карту выбора координат:", e);
    message.textContent = `${e.message || "Карта недоступна."} Координаты можно указать вручную выше.`;
  }
});
