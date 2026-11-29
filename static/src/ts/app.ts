type ToastKind = "success" | "error" | "info";

interface HtmxTriggerPayload {
  showMessage?: string;
  updateCount?: number;
}

interface HtmxAfterRequestDetail {
  xhr?: XMLHttpRequest;
  failed?: boolean;
}

class ThemeController {
  private readonly toggleButton: HTMLButtonElement | null;

  constructor(buttonId: string) {
    this.toggleButton = document.getElementById(buttonId) as HTMLButtonElement | null;
  }

  init(): void {
    if (!this.toggleButton) {
      return;
    }
    this.syncAriaState();
    this.toggleButton.addEventListener("click", () => {
      const isDark = document.documentElement.classList.toggle("dark");
      try {
        window.localStorage.setItem("theme", isDark ? "dark" : "light");
      } catch {
        // Ignore storage access failures in restricted browser modes.
      }
      this.syncAriaState();
    });
  }

  private syncAriaState(): void {
    if (!this.toggleButton) {
      return;
    }
    const isDark = document.documentElement.classList.contains("dark");
    this.toggleButton.setAttribute("aria-pressed", String(isDark));
  }
}

class MobileNavController {
  private readonly toggleButton: HTMLButtonElement | null;
  private readonly menu: HTMLElement | null;

  constructor(buttonId: string, menuId: string) {
    this.toggleButton = document.getElementById(buttonId) as HTMLButtonElement | null;
    this.menu = document.getElementById(menuId);
  }

  init(): void {
    if (!this.toggleButton || !this.menu) {
      return;
    }
    this.toggleButton.addEventListener("click", () => {
      const hidden = this.menu?.classList.toggle("hidden") ?? true;
      this.toggleButton?.setAttribute("aria-expanded", String(!hidden));
    });
  }
}

class ToastController {
  private readonly container: HTMLElement;

  constructor() {
    const existing = document.getElementById("toast-container");
    if (existing) {
      this.container = existing;
      return;
    }
    const created = document.createElement("div");
    created.id = "toast-container";
    created.className = "fixed top-4 right-4 z-50 flex max-w-sm flex-col gap-2";
    created.setAttribute("aria-live", "polite");
    document.body.appendChild(created);
    this.container = created;
  }

  show(message: string, kind: ToastKind = "info", durationMs = 3500): void {
    const toast = document.createElement("div");
    toast.setAttribute("role", "status");
    const toneClass =
      kind === "success"
        ? "bg-emerald-600 text-white"
        : kind === "error"
          ? "bg-red-600 text-white"
          : "bg-slate-800 text-white";
    toast.className = `flex items-center justify-between gap-3 rounded-lg px-4 py-3 text-sm shadow-lg ${toneClass}`;

    const textSpan = document.createElement("span");
    textSpan.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "rounded px-1.5 py-0.5 text-white/80 hover:text-white focus:outline-none";
    closeBtn.setAttribute("aria-label", "Dismiss notification");
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", () => toast.remove());

    toast.append(textSpan, closeBtn);
    this.container.appendChild(toast);

    window.setTimeout(() => {
      toast.remove();
    }, durationMs);
  }
}

class HtmxBridge {
  private readonly progressBar: HTMLElement | null;
  private readonly toasts: ToastController;

  constructor(progressBarId: string, toasts: ToastController) {
    this.progressBar = document.getElementById(progressBarId);
    this.toasts = toasts;
  }

  init(): void {
    document.body.addEventListener("htmx:beforeRequest", () => {
      if (!this.progressBar) {
        return;
      }
      this.progressBar.style.opacity = "1";
      this.progressBar.style.width = "40%";
    });

    document.body.addEventListener("htmx:afterRequest", (event: Event) => {
      this.finishProgressBar();
      const customEvent = event as CustomEvent<HtmxAfterRequestDetail>;
      const xhr = customEvent.detail?.xhr;
      if (!xhr) {
        return;
      }
      this.handleTriggers(xhr.getResponseHeader("HX-Trigger"));
      if (customEvent.detail?.failed && xhr.status >= 400) {
        const errorMessage = xhr.responseText.trim() || "Request failed. Please try again.";
        this.toasts.show(errorMessage, "error");
      }
    });
  }

  private finishProgressBar(): void {
    if (!this.progressBar) {
      return;
    }
    this.progressBar.style.width = "100%";
    window.setTimeout(() => {
      if (!this.progressBar) {
        return;
      }
      this.progressBar.style.opacity = "0";
      this.progressBar.style.width = "0%";
    }, 200);
  }

  private handleTriggers(header: string | null): void {
    if (!header) {
      return;
    }
    let parsed: HtmxTriggerPayload;
    try {
      parsed = JSON.parse(header) as HtmxTriggerPayload;
    } catch {
      return;
    }

    if (typeof parsed.showMessage === "string" && parsed.showMessage.length > 0) {
      this.toasts.show(parsed.showMessage, "success");
    }
    if (typeof parsed.updateCount === "number") {
      document.querySelectorAll<HTMLElement>("[data-participant-count]").forEach((el) => {
        el.textContent = String(parsed.updateCount);
      });
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  new ThemeController("darkModeToggle").init();
  new MobileNavController("mobileMenuToggle", "mobileNavMenu").init();
  const toasts = new ToastController();
  new HtmxBridge("global-progress-bar", toasts).init();
});
