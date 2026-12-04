document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-workbook-file-picker]").forEach((picker) => {
    const input = picker.querySelector("[data-workbook-file]");
    const filename = picker.querySelector("[data-workbook-file-name]");

    if (!input || !filename) return;

    input.addEventListener("change", () => {
      const selectedFile = input.files && input.files[0];
      filename.textContent = selectedFile ? selectedFile.name : "Файл не выбран";
      filename.title = selectedFile ? selectedFile.name : "";
      filename.classList.toggle("has-file", Boolean(selectedFile));
    });
  });
});
