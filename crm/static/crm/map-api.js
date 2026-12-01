(() => {
  let loading;

  window.loadCrmMaps = (value) => {
    const apiKey = (value || "").trim();
    if (!apiKey) {
      return Promise.reject(new Error("Ключ Яндекс.Карт не указан. Добавьте его в разделе «Настройки»."));
    }
    if (loading) return loading;

    loading = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      let settled = false;
      const finish = (error, api) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        script.onload = null;
        script.onerror = null;
        if (error) {
          script.remove();
          reject(error);
        } else {
          resolve(api);
        }
      };
      const timer = setTimeout(() => finish(new Error("Яндекс.Карты не ответили за 30 секунд. Проверьте соединение и повторите загрузку.")), 30000);
      script.async = true;
      script.src = `https://api-maps.yandex.ru/2.1/?apikey=${encodeURIComponent(apiKey)}&lang=ru_RU&coordorder=latlong`;
      script.onerror = () => finish(new Error("Браузер не смог скачать Яндекс.Карты. Проверьте доступ к api-maps.yandex.ru и повторите загрузку."));
      script.onload = () => {
        if (!window.ymaps?.ready) {
          finish(new Error("Яндекс.Карты не запустились. Проверьте ключ JavaScript API в разделе «Настройки» и разрешённый домен CRM."));
          return;
        }
        window.ymaps.ready(
          () => finish(null, window.ymaps),
          () => finish(new Error("Не удалось загрузить компоненты Яндекс.Карт. Проверьте доступ к сервису, ключ и разрешённый домен CRM."))
        );
      };
      document.head.appendChild(script);
    });
    return loading;
  };
})();
