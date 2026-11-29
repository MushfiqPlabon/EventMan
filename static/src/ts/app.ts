interface HtmxErrorDetail {
  xhr?: XMLHttpRequest;
  failed?: boolean;
}

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.getElementById("darkModeToggle") as HTMLButtonElement | null;
  if (toggle) {
    const sync = () => toggle.setAttribute("aria-pressed", String(document.documentElement.classList.contains("dark")));
    sync();
    toggle.addEventListener("click", () => {
      const dark = document.documentElement.classList.toggle("dark");
      try { window.localStorage.setItem("theme", dark ? "dark" : "light"); } catch { /* ignore */ }
      sync();
    });
  }

  document.body.addEventListener("click", (ev) => {
    const target = ev.target as HTMLElement | null;
    target?.closest("[data-dismiss-toast]")?.closest("[role='status']")?.remove();
  });

  document.body.addEventListener("htmx:responseError", (ev) => {
    const xhr = (ev as CustomEvent<HtmxErrorDetail>).detail?.xhr;
    const container = document.getElementById("toast-container");
    if (!xhr || !container) return;
    const toast = document.createElement("div");
    toast.setAttribute("role", "status");
    toast.className = "toast-alert bg-red-600 text-white";
    toast.textContent = xhr.responseText.trim() || "Request failed. Please try again.";
    container.appendChild(toast);
    window.setTimeout(() => toast.remove(), 4000);
  });
});
