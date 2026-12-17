// Боковая панель: HTMX кладёт в неё ответ, а здесь она открывается и закрывается.
const panel = document.getElementById("panel");
const failure = document.getElementById("failure");

document.body.addEventListener("htmx:afterSwap", (event) => {
  if (event.detail.target.id !== "panel-body") return;
  if (!panel.open) panel.showModal();
  panel.scrollTop = 0;
  panel.querySelector("[aria-invalid], form select")?.focus();
});

panel.querySelector(".close").addEventListener("click", () => panel.close());
panel.addEventListener("mousedown", (event) => {
  if (event.target === panel) panel.close(); // нажатие мимо панели
});

for (const name of ["htmx:sendError", "htmx:responseError"]) {
  document.body.addEventListener(name, () => {
    if (panel.open) panel.close();
    failure.hidden = false;
  });
}
document.body.addEventListener("htmx:beforeRequest", () => (failure.hidden = true));
