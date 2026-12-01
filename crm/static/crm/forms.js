document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".form-field input:not([type=checkbox]):not([type=file]), .form-field select, .form-field textarea").forEach((field) => {
    field.classList.add(field.tagName === "SELECT" ? "form-select" : "form-control");
  });
  const status = document.querySelector("#id_status");
  if (!status) return;
  const toggleTimes = () => {
    const off = status.value === "off";
    ["#id_start_time", "#id_end_time"].forEach((selector) => {
      const input = document.querySelector(selector);
      if (input) {
        input.disabled = off;
        if (off) input.value = "";
      }
    });
  };
  status.addEventListener("change", toggleTimes);
  toggleTimes();
});
