document.addEventListener("DOMContentLoaded", async () => {
  const root = document.querySelector("#store-map-editor");
  if (!root) return;
  const message = document.querySelector("#map-editor-message");
  const latitude = document.querySelector("#id_latitude");
  const longitude = document.querySelector("#id_longitude");
  const apiKey = root.dataset.apiKey;
  if (!apiKey) {
    message.textContent = "Ключ Яндекс.Карт не настроен. Координаты можно указать вручную выше.";
    root.hidden = true;
    return;
  }
  try {
    const script = document.createElement("script");
    script.src = `https://api-maps.yandex.ru/v3/?apikey=${encodeURIComponent(apiKey)}&lang=ru_RU`;
    document.head.appendChild(script);
    await new Promise((resolve, reject) => { script.onload = resolve; script.onerror = reject; });
    await ymaps3.ready;
    const { YMap, YMapDefaultSchemeLayer, YMapDefaultFeaturesLayer, YMapMarker } = ymaps3;
    const initial = [Number(longitude.value) || 86.0873, Number(latitude.value) || 55.3547];
    const map = new YMap(root, { location: { center: initial, zoom: 12 } });
    map.addChild(new YMapDefaultSchemeLayer()).addChild(new YMapDefaultFeaturesLayer({ zIndex: 1800 }));
    let marker;
    const place = (coords) => {
      if (marker) map.removeChild(marker);
      const pin = document.createElement("div");
      pin.className = "map-pin";
      pin.textContent = "⌖";
      marker = new YMapMarker({ coordinates: coords, draggable: true, onDragEnd: (event) => setValues(event?.coordinates || event) }, pin);
      map.addChild(marker);
      setValues(coords);
    };
    const setValues = (coords) => {
      longitude.value = Number(coords[0]).toFixed(6);
      latitude.value = Number(coords[1]).toFixed(6);
      message.textContent = `Выбраны координаты: ${latitude.value}, ${longitude.value}`;
    };
    map.addChild(new ymaps3.YMapListener({ layer: "any", onClick: (object, event) => { if (event?.coordinates) place(event.coordinates); } }));
    if (latitude.value && longitude.value) place(initial);
    else message.textContent = "Нажмите на карту, чтобы выбрать координаты магазина.";
  } catch (e) {
    message.textContent = "Карта недоступна. Введите координаты вручную.";
  }
});
