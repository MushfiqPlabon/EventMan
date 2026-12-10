interface HtmxDetail { xhr?: XMLHttpRequest; elt?: HTMLElement; }
interface RsvpSnapshot { attending: boolean; label: string; className: string; count: string | null; }

export class ThemeController {
  constructor(private readonly doc: Document, private readonly storage: Storage | null) {}
  attach(): void {
    const toggle = this.doc.getElementById("darkModeToggle") as HTMLButtonElement | null;
    if (!toggle) return;
    const sync = (): void => toggle.setAttribute("aria-pressed", String(this.doc.documentElement.classList.contains("dark")));
    sync();
    toggle.addEventListener("click", () => {
      const dark = this.doc.documentElement.classList.toggle("dark");
      try { this.storage?.setItem("theme", dark ? "dark" : "light"); } catch { /* restricted */ }
      sync();
    });
  }
}

export class ToastManager {
  private static readonly HTML_TAG = /<[a-z][\s\S]*>/i;
  constructor(private readonly doc: Document) {}

  get durationMs(): number {
    const ms = Number(this.doc.body.dataset.toastDuration ?? "");
    return Number.isFinite(ms) && ms > 0 ? ms : 4000;
  }

  static extractErrorMessage(raw: string): string {
    const trimmed = raw.trim();
    return !trimmed || ToastManager.HTML_TAG.test(trimmed)
      ? "Request failed. Please verify your input and try again."
      : trimmed;
  }

  attach(): void {
    this.doc.body.addEventListener("click", (ev) => {
      (ev.target as HTMLElement | null)?.closest("[data-dismiss-toast]")?.closest("[role='status']")?.remove();
    });
    this.doc.body.addEventListener("htmx:afterSwap", () => this.scheduleAutoDismiss());
    this.doc.body.addEventListener("htmx:responseError", (ev) => {
      const xhr = (ev as CustomEvent<HtmxDetail>).detail?.xhr;
      if (xhr) this.show(ToastManager.extractErrorMessage(xhr.responseText));
    });
    this.scheduleAutoDismiss();
  }

  scheduleAutoDismiss(): void {
    this.doc.querySelectorAll<HTMLElement>("[data-auto-dismiss='true']").forEach((el) => {
      if (el.dataset.dismissScheduled) return;
      el.dataset.dismissScheduled = "true";
      window.setTimeout(() => el.remove(), this.durationMs);
    });
  }

  show(message: string): void {
    const container = this.doc.getElementById("toast-container");
    if (!container) return;
    const toast = this.doc.createElement("div");
    toast.setAttribute("role", "status");
    toast.className = "toast-alert bg-red-600 text-white";
    const span = this.doc.createElement("span");
    span.textContent = message;
    const btn = this.doc.createElement("button");
    btn.type = "button";
    btn.setAttribute("data-dismiss-toast", "");
    btn.setAttribute("aria-label", "Dismiss notification");
    btn.className = "rounded px-1.5 py-0.5 text-white/80 hover:text-white";
    btn.textContent = "×";
    toast.append(span, btn);
    container.appendChild(toast);
    window.setTimeout(() => toast.remove(), this.durationMs);
  }
}

export class OptimisticRsvpController {
  private readonly snapshots = new WeakMap<HTMLElement, RsvpSnapshot>();
  constructor(private readonly doc: Document) {}

  attach(): void {
    this.doc.body.addEventListener("htmx:beforeRequest", (ev) => {
      const elt = (ev as CustomEvent<HtmxDetail>).detail?.elt;
      if (!elt?.matches("[data-rsvp-btn]")) return;
      const countEl = this.doc.getElementById("participant-count");
      const attending = elt.dataset.attending === "true";
      this.snapshots.set(elt, { attending, label: elt.textContent ?? "", className: elt.className, count: countEl?.textContent ?? null });
      const next = !attending;
      elt.dataset.attending = String(next);
      elt.textContent = next ? "Attending (Cancel RSVP)" : "RSVP for Free";
      elt.classList.toggle("btn-primary", !next);
      elt.classList.toggle("btn-secondary", next);
      const parsed = countEl ? Number.parseInt((countEl.textContent ?? "").trim(), 10) : Number.NaN;
      if (countEl && !Number.isNaN(parsed)) countEl.textContent = String(Math.max(0, parsed + (next ? 1 : -1)));
    });
    const rollback = (ev: Event): void => {
      const elt = (ev as CustomEvent<HtmxDetail>).detail?.elt;
      const snap = elt ? this.snapshots.get(elt) : undefined;
      if (!elt || !snap) return;
      elt.dataset.attending = String(snap.attending);
      elt.textContent = snap.label;
      elt.className = snap.className;
      const countEl = this.doc.getElementById("participant-count");
      if (countEl && snap.count !== null) countEl.textContent = snap.count;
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
    const bytes = Number(this.doc.body.dataset.maxUploadBytes ?? "");
    return Number.isFinite(bytes) && bytes > 0 ? bytes : 0;
  }

  attach(): void {
    this.doc.addEventListener("change", (ev) => {
      const input = ev.target as HTMLInputElement | null;
      if (!input || input.type !== "file") return;
      const file = input.files?.[0];
      if (this.maxUploadBytes > 0 && file && file.size > this.maxUploadBytes) {
        input.setCustomValidity(`Selected file exceeds the maximum limit of ${(this.maxUploadBytes / FormValidationController.BYTES_PER_MIB).toFixed(1)} MiB.`);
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
    new OptimisticRsvpController(doc).attach();
    new FormValidationController(doc).attach();
  }
}

if (typeof document !== "undefined" && typeof window !== "undefined") {
  const boot = (): void => EventManApp.bootstrap(document, window.localStorage);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot, { once: true });
  } else {
    boot();
  }
}
