interface HtmxErrorDetail {
  xhr?: XMLHttpRequest;
  elt?: HTMLElement;
}

interface RsvpSnapshot {
  wasAttending: boolean;
  label: string;
  className: string;
  countText: string | null;
}

export class ThemeController {
  constructor(private readonly doc: Document, private readonly storage: Storage | null) {}

  attach(): void {
    const toggle = this.doc.getElementById("darkModeToggle") as HTMLButtonElement | null;
    if (!toggle) return;
    const sync = (): void => {
      const active = this.doc.documentElement.classList.contains("dark");
      toggle.setAttribute("aria-pressed", String(active));
    };
    sync();
    toggle.addEventListener("click", () => {
      const dark = this.doc.documentElement.classList.toggle("dark");
      try {
        this.storage?.setItem("theme", dark ? "dark" : "light");
      } catch {
        // Ignore private-browsing storage restrictions
      }
      sync();
    });
  }
}

export class ToastManager {
  private static readonly DEFAULT_DURATION_MS = 4000;
  private static readonly HTML_TAG_PATTERN = /<[a-z][\s\S]*>/i;

  constructor(private readonly doc: Document) {}

  get durationMs(): number {
    const parsed = Number(this.doc.body.dataset.toastDuration ?? "");
    return Number.isFinite(parsed) && parsed > 0 ? parsed : ToastManager.DEFAULT_DURATION_MS;
  }

  static extractErrorMessage(rawText: string): string {
    const trimmed = rawText.trim();
    if (!trimmed || ToastManager.HTML_TAG_PATTERN.test(trimmed)) {
      return "Request failed. Please verify your input and try again.";
    }
    return trimmed;
  }

  attach(): void {
    this.doc.body.addEventListener("click", (ev) => {
      const target = ev.target as HTMLElement | null;
      target?.closest("[data-dismiss-toast]")?.closest("[role='status']")?.remove();
    });

    this.doc.body.addEventListener("htmx:afterSwap", () => this.scheduleAutoDismiss());
    this.scheduleAutoDismiss();

    this.doc.body.addEventListener("htmx:responseError", (ev) => {
      const detail = (ev as CustomEvent<HtmxErrorDetail>).detail;
      const xhr = detail?.xhr;
      if (!xhr) return;
      this.show(ToastManager.extractErrorMessage(xhr.responseText), "bg-red-600 text-white");
    });
  }

  scheduleAutoDismiss(): void {
    const toasts = this.doc.querySelectorAll<HTMLElement>("[data-auto-dismiss='true']");
    toasts.forEach((toast) => {
      if (toast.dataset.dismissScheduled === "true") return;
      toast.dataset.dismissScheduled = "true";
      window.setTimeout(() => toast.remove(), this.durationMs);
    });
  }

  show(message: string, styleClasses = "bg-emerald-600 text-white"): void {
    const container = this.doc.getElementById("toast-container");
    if (!container) return;
    const toast = this.doc.createElement("div");
    toast.setAttribute("role", "status");
    toast.className = `toast-alert ${styleClasses}`;

    const textSpan = this.doc.createElement("span");
    textSpan.textContent = message;
    const dismissBtn = this.doc.createElement("button");
    dismissBtn.type = "button";
    dismissBtn.setAttribute("data-dismiss-toast", "");
    dismissBtn.setAttribute("aria-label", "Dismiss notification");
    dismissBtn.className = "rounded px-1.5 py-0.5 text-white/80 hover:text-white";
    dismissBtn.textContent = "×";

    toast.append(textSpan, dismissBtn);
    container.appendChild(toast);
    window.setTimeout(() => toast.remove(), this.durationMs);
  }
}

export class MobileMenuController {
  constructor(private readonly doc: Document) {}

  attach(): void {
    this.doc.addEventListener("click", (ev) => {
      const target = ev.target as Node | null;
      this.doc.querySelectorAll<HTMLDetailsElement>("details[data-mobile-menu][open]").forEach((menu) => {
        if (target && !menu.contains(target)) menu.open = false;
      });
    });

    this.doc.addEventListener("keydown", (ev) => {
      if (ev.key !== "Escape") return;
      this.doc
        .querySelectorAll<HTMLDetailsElement>("details[data-mobile-menu][open]")
        .forEach((menu) => {
          menu.open = false;
        });
    });
  }
}

export class OptimisticRsvpController {
  private readonly snapshots = new WeakMap<HTMLElement, RsvpSnapshot>();

  constructor(private readonly doc: Document) {}

  attach(): void {
    this.doc.body.addEventListener("htmx:beforeRequest", (ev) => {
      const elt = (ev as CustomEvent<HtmxErrorDetail>).detail?.elt;
      if (!elt?.matches("[data-rsvp-btn]")) return;

      const countElt = this.doc.getElementById("participant-count");
      const wasAttending = elt.dataset.attending === "true";
      this.snapshots.set(elt, {
        wasAttending,
        label: elt.textContent ?? "",
        className: elt.className,
        countText: countElt?.textContent ?? null,
      });

      const nextAttending = !wasAttending;
      elt.dataset.attending = String(nextAttending);
      elt.textContent = nextAttending ? "Attending (Cancel RSVP)" : "RSVP for Free";
      elt.classList.toggle("btn-primary", !nextAttending);
      elt.classList.toggle("btn-secondary", nextAttending);
      if (countElt && countElt.textContent !== null) {
        const current = Number.parseInt(countElt.textContent.trim(), 10);
        if (!Number.isNaN(current)) {
          countElt.textContent = String(Math.max(0, current + (nextAttending ? 1 : -1)));
        }
      }
    });

    const rollback = (ev: Event): void => {
      const elt = (ev as CustomEvent<HtmxErrorDetail>).detail?.elt;
      if (!elt) return;
      const snap = this.snapshots.get(elt);
      if (!snap) return;
      elt.dataset.attending = String(snap.wasAttending);
      elt.textContent = snap.label;
      elt.className = snap.className;
      const countElt = this.doc.getElementById("participant-count");
      if (countElt && snap.countText !== null) {
        countElt.textContent = snap.countText;
      }
      this.snapshots.delete(elt);
    };

    this.doc.body.addEventListener("htmx:responseError", rollback);
    this.doc.body.addEventListener("htmx:sendError", rollback);
  }
}

export class FormValidationController {
  private static readonly BYTES_PER_MIB = 1024 * 1024;

  constructor(private readonly doc: Document) {}

  get maxUploadBytes(): number {
    const parsed = Number(this.doc.body.dataset.maxUploadBytes ?? "");
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  }

  attach(): void {
    this.doc.addEventListener("change", (ev) => {
      const input = ev.target as HTMLInputElement | null;
      if (!input || input.type !== "file") return;
      const limit = this.maxUploadBytes;
      const file = input.files?.[0];
      if (limit > 0 && file && file.size > limit) {
        const limitMb = (limit / FormValidationController.BYTES_PER_MIB).toFixed(1);
        input.setCustomValidity(`Selected file exceeds the maximum limit of ${limitMb} MiB.`);
        input.reportValidity();
      } else {
        input.setCustomValidity("");
      }
    });
  }
}

export class EventManApp {
  static bootstrap(doc: Document = document, storage: Storage | null = window.localStorage): void {
    new ThemeController(doc, storage).attach();
    new ToastManager(doc).attach();
    new MobileMenuController(doc).attach();
    new OptimisticRsvpController(doc).attach();
    new FormValidationController(doc).attach();
  }
}

if (typeof document !== "undefined" && typeof window !== "undefined") {
  document.addEventListener("DOMContentLoaded", () => {
    EventManApp.bootstrap(document, window.localStorage);
  });
}
