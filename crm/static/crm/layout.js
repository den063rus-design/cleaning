document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.querySelector("#sidebar-toggle");
  if (!toggle) return;
  const key = "crm-sidebar-collapsed";
  const apply = (collapsed) => {
    document.body.classList.toggle("sidebar-collapsed", collapsed);
    toggle.textContent = collapsed ? "›" : "‹";
    toggle.setAttribute("aria-expanded", String(!collapsed));
    toggle.setAttribute("aria-label", collapsed ? "Открыть меню" : "Свернуть меню");
    toggle.title = collapsed ? "Открыть меню" : "Свернуть меню";
  };
  apply(localStorage.getItem(key) === "true");
  toggle.addEventListener("click", () => {
    const collapsed = !document.body.classList.contains("sidebar-collapsed");
    localStorage.setItem(key, String(collapsed));
    apply(collapsed);
  });
});
