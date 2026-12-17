export type ThemeName = "light" | "dark" | "neon";

interface HtmxDetail {
  xhr?: XMLHttpRequest;
  elt?: HTMLElement;
}

interface RsvpSnapshot {
  attending: boolean;
  label: string;
  className: string;
  count: string | null;
}

export class ThemeController {
  constructor(
    private readonly doc: Document,
    private readonly storage: Storage | null,
  ) {}

  static isThemeName(value: string | undefined): value is ThemeName {
    return value === "light" || value === "dark" || value === "neon";
  }

  currentTheme(): ThemeName {
    const classes = this.doc.documentElement.classList;
    if (classes.contains("neon")) return "neon";
    if (classes.contains("dark")) return "dark";
    return "light";
  }

  private syncUi(theme: ThemeName): void {
    const trigger = this.doc.getElementById("themeMenuTrigger") as HTMLButtonElement | null;
    if (trigger) {
      trigger.dataset.activeTheme = theme;
      trigger.querySelectorAll<HTMLElement>("[data-theme-icon]").forEach((icon) => {
        icon.classList.toggle("hidden", icon.dataset.themeIcon !== theme);
      });
    }
    this.doc.querySelectorAll<HTMLElement>("[data-theme-choice]").forEach((btn) => {
      const active = btn.dataset.themeChoice === theme;
      btn.setAttribute("aria-checked", String(active));
      const check = btn.querySelector<HTMLElement>("[data-theme-check]");
      if (check) check.classList.toggle("opacity-0", !active);
    });
  }

  applyTheme(theme: ThemeName, persist = true): void {
    const root = this.doc.documentElement;
    root.classList.add("theme-switching");
    this.doc.defaultView?.getComputedStyle(root).getPropertyValue("color");
    root.classList.toggle("dark", theme === "dark" || theme === "neon");
    root.classList.toggle("neon", theme === "neon");
    if (persist) {
      try {
        this.storage?.setItem("theme", theme);
      } catch {
        /* restricted storage */
      }
    }
    this.syncUi(theme);
    const raf = this.doc.defaultView?.requestAnimationFrame;
    if (typeof raf === "function") {
      raf(() => root.classList.remove("theme-switching"));
    } else {
      root.classList.remove("theme-switching");
    }
  }

  attach(): void {
    this.syncUi(this.currentTheme());
    this.doc.body.addEventListener("click", (ev) => {
      const choice = (ev.target as HTMLElement | null)?.closest<HTMLElement>("[data-theme-choice]");
      if (!choice) return;
      const picked = choice.dataset.themeChoice;
      if (!ThemeController.isThemeName(picked)) return;
      this.applyTheme(picked, true);
      const menu = this.doc.getElementById("theme-menu") as
        | (HTMLElement & { hidePopover?: () => void })
        | null;
      try {
        menu?.hidePopover?.();
      } catch {
        /* not open */
      }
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
      ? "Request failed. Verify your input and try again."
      : trimmed;
  }

  private createCloseIcon(): SVGSVGElement {
    const ns = "http://www.w3.org/2000/svg";
    const svg = this.doc.createElementNS(ns, "svg");
    svg.setAttribute("class", "h-4 w-4");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("aria-hidden", "true");
    const path = this.doc.createElementNS(ns, "path");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    path.setAttribute("d", "M6 18L18 6M6 6l12 12");
    svg.appendChild(path);
    return svg;
  }

  attach(): void {
    this.doc.body.addEventListener("click", (ev) => {
      (ev.target as HTMLElement | null)
        ?.closest("[data-dismiss-toast]")
        ?.closest("[role='status'], [role='alert']")
        ?.remove();
    });
    this.doc.body.addEventListener("htmx:afterSwap", () => this.scheduleAutoDismiss());
    this.doc.body.addEventListener("htmx:responseError", (ev) => {
      const xhr = (ev as CustomEvent<HtmxDetail>).detail?.xhr;
      if (xhr) this.show(ToastManager.extractErrorMessage(xhr.responseText), "error");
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

  show(message: string, variant: "error" | "success" = "error"): void {
    const container = this.doc.getElementById("toast-container");
    if (!container) return;
    const isError = variant === "error";
    const toast = this.doc.createElement("div");
    toast.setAttribute("role", isError ? "alert" : "status");
    toast.className = isError
      ? "toast-alert bg-destructive text-destructive-foreground"
      : "toast-alert bg-success text-success-foreground";

    const span = this.doc.createElement("span");
    span.textContent = message;

    const btn = this.doc.createElement("button");
    btn.type = "button";
    btn.setAttribute("data-dismiss-toast", "");
    btn.setAttribute("aria-label", "Dismiss notification");
    btn.className =
      "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md opacity-80 hover:opacity-100";
    btn.appendChild(this.createCloseIcon());

    toast.append(span, btn);
    container.appendChild(toast);
    if (!isError) {
      window.setTimeout(() => toast.remove(), this.durationMs);
    }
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
      this.snapshots.set(elt, {
        attending,
        label: (elt.textContent ?? "").trim(),
        className: elt.className,
        count: countEl?.textContent ?? null,
      });
      const next = !attending;
      elt.dataset.attending = String(next);
      elt.textContent = next ? "Attending — Cancel RSVP" : "RSVP for free";
      elt.classList.toggle("btn-primary", !next);
      elt.classList.toggle("btn-secondary", next);
      const parsed = countEl ? Number.parseInt((countEl.textContent ?? "").trim(), 10) : Number.NaN;
      if (countEl && !Number.isNaN(parsed)) {
        countEl.textContent = String(Math.max(0, parsed + (next ? 1 : -1)));
      }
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
      if (input?.type !== "file") return;
      const file = input.files?.[0];
      if (this.maxUploadBytes > 0 && file && file.size > this.maxUploadBytes) {
        input.setCustomValidity(
          `Selected file exceeds the maximum limit of ${(this.maxUploadBytes / FormValidationController.BYTES_PER_MIB).toFixed(1)} MiB.`,
        );
        input.reportValidity();
      } else {
        input.setCustomValidity("");
      }
    });
  }
}

export class LivePollController {
  private paused = false;

  constructor(private readonly doc: Document) {}

  attach(): void {
    this.doc.body.addEventListener("click", (ev) => {
      const btn = (ev.target as HTMLElement | null)?.closest<HTMLButtonElement>(
        "[data-live-poll-toggle]",
      );
      if (!btn) return;
      this.paused = !this.paused;
      this.doc.querySelectorAll<HTMLButtonElement>("[data-live-poll-toggle]").forEach((el) => {
        el.setAttribute("aria-pressed", String(this.paused));
        const label = el.querySelector("[data-live-poll-label]");
        if (label) label.textContent = this.paused ? "Updates paused" : "Live updates";
        const dot = el.querySelector("[data-live-poll-dot]");
        if (dot) {
          dot.classList.toggle("bg-success", !this.paused);
          dot.classList.toggle("live-pulse", !this.paused);
          dot.classList.toggle("bg-muted-foreground", this.paused);
        }
      });
    });

    this.doc.body.addEventListener("htmx:beforeRequest", (ev) => {
      if (!this.paused) return;
      const elt = (ev as CustomEvent<HtmxDetail>).detail?.elt;
      const trigger = elt?.getAttribute("hx-trigger") ?? "";
      if (trigger.includes("every ")) ev.preventDefault();
    });
  }
}

export class CopyLinkController {
  constructor(private readonly doc: Document) {}

  attach(): void {
    this.doc.body.addEventListener("click", (ev) => {
      const btn = (ev.target as HTMLElement | null)?.closest<HTMLButtonElement>("[data-copy-link]");
      if (!btn) return;
      const url = btn.dataset.copyUrl || this.doc.location?.href || "";
      const labelEl = btn.querySelector<HTMLElement>("[data-copy-label]");
      const copyIcon = btn.querySelector<HTMLElement>("[data-copy-icon]");
      const copiedIcon = btn.querySelector<HTMLElement>("[data-copied-icon]");
      const original = labelEl?.textContent ?? "Copy event link";
      const finish = (): void => {
        if (labelEl) labelEl.textContent = "Link copied";
        copyIcon?.classList.add("hidden");
        copiedIcon?.classList.remove("hidden");
        window.setTimeout(() => {
          if (labelEl) labelEl.textContent = original;
          copyIcon?.classList.remove("hidden");
          copiedIcon?.classList.add("hidden");
        }, 2000);
      };
      const clipboard = this.doc.defaultView?.navigator?.clipboard;
      if (clipboard?.writeText) {
        void clipboard.writeText(url).then(finish, finish);
      } else {
        finish();
      }
    });
  }
}

export class SearchShortcutController {
  constructor(private readonly doc: Document) {}

  private findTarget(ev: KeyboardEvent): HTMLInputElement | null {
    if (ev.key !== "/" || ev.metaKey || ev.ctrlKey || ev.altKey) return null;
    const active = this.doc.activeElement as HTMLElement | null;
    const tag = active?.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || active?.isContentEditable)
      return null;
    return (this.doc.getElementById("id_search") ??
      this.doc.getElementById("home-search")) as HTMLInputElement | null;
  }

  attach(): void {
    this.doc.addEventListener(
      "keydown",
      (ev) => {
        if (!this.findTarget(ev)) return;
        ev.preventDefault();
        ev.stopPropagation();
      },
      true,
    );
    this.doc.addEventListener(
      "keyup",
      (ev) => {
        const search = this.findTarget(ev);
        if (!search) return;
        search.focus();
        search.select();
      },
      true,
    );
  }
}

export class EventManApp {
  constructor(
    private readonly doc: Document = document,
    private readonly storage: Storage | null = window.localStorage,
  ) {}

  bootstrap(): void {
    new ThemeController(this.doc, this.storage).attach();
    new ToastManager(this.doc).attach();
    new OptimisticRsvpController(this.doc).attach();
    new FormValidationController(this.doc).attach();
    new LivePollController(this.doc).attach();
    new CopyLinkController(this.doc).attach();
    new SearchShortcutController(this.doc).attach();
  }

  static bootstrap(doc: Document = document, storage: Storage | null = window.localStorage): void {
    new EventManApp(doc, storage).bootstrap();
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
