import { beforeEach, describe, expect, it } from "bun:test";
import { Window } from "happy-dom";

import {
  CopyLinkController,
  EventManApp,
  FormValidationController,
  LivePollController,
  OptimisticRsvpController,
  SearchShortcutController,
  ThemeController,
  ToastManager,
} from "./app";

function createTestDocument(): { win: Window; doc: Document } {
  const win = new Window({ url: "http://testserver/events/1/" });
  const doc = win.document as unknown as Document;
  doc.body.dataset.toastDuration = "2500";
  doc.body.dataset.maxUploadBytes = "1024";
  doc.body.innerHTML = `
    <button id="themeMenuTrigger" type="button" popovertarget="theme-menu" data-active-theme="light">
      <span data-theme-icon="light"></span>
      <span data-theme-icon="dark" class="hidden"></span>
      <span data-theme-icon="neon" class="hidden"></span>
    </button>
    <div id="theme-menu" popover="auto" role="menu">
      <button type="button" role="menuitemradio" data-theme-choice="light" aria-checked="true"><span data-theme-check></span></button>
      <button type="button" role="menuitemradio" data-theme-choice="dark" aria-checked="false"><span data-theme-check class="opacity-0"></span></button>
      <button type="button" role="menuitemradio" data-theme-choice="neon" aria-checked="false"><span data-theme-check class="opacity-0"></span></button>
    </div>
    <input id="id_search" type="search" value="concert" />
    <div id="toast-container"></div>
    <button id="rsvp-btn" data-rsvp-btn data-attending="false" class="w-full btn-primary">RSVP for free</button>
    <span id="participant-count">4</span>
    <button id="poll-toggle" type="button" data-live-poll-toggle aria-pressed="false">
      <span data-live-poll-dot class="bg-success live-pulse"></span>
      <span data-live-poll-label>Live updates</span>
    </button>
    <div id="poll-region" hx-trigger="every 30s"></div>
    <button id="copy-btn" type="button" data-copy-link data-copy-url="http://testserver/events/1/">
      <span data-copy-icon></span>
      <span data-copied-icon class="hidden"></span>
      <span data-copy-label>Copy event link</span>
    </button>
    <form><input id="file-input" type="file" /></form>
  `;
  (globalThis as Record<string, unknown>).window = win;
  return { win, doc };
}

describe("EventMan TypeScript Controllers", () => {
  let win: Window;
  let doc: Document;

  beforeEach(() => {
    ({ win, doc } = createTestDocument());
  });

  it("ThemeController switches between light, dark, and neon cleanly and persists selection", () => {
    new ThemeController(doc, win.localStorage as unknown as Storage).attach();
    const trigger = doc.getElementById("themeMenuTrigger") as HTMLButtonElement;
    const neonBtn = doc.querySelector<HTMLButtonElement>("[data-theme-choice='neon']");
    const darkBtn = doc.querySelector<HTMLButtonElement>("[data-theme-choice='dark']");
    const lightBtn = doc.querySelector<HTMLButtonElement>("[data-theme-choice='light']");
    if (!neonBtn || !darkBtn || !lightBtn) throw new Error("Missing theme buttons");

    neonBtn.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    expect(doc.documentElement.classList.contains("dark")).toBe(true);
    expect(doc.documentElement.classList.contains("neon")).toBe(true);
    expect(trigger.dataset.activeTheme).toBe("neon");
    expect(neonBtn.getAttribute("aria-checked")).toBe("true");
    expect(win.localStorage.getItem("theme")).toBe("neon");

    darkBtn.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    expect(doc.documentElement.classList.contains("dark")).toBe(true);
    expect(doc.documentElement.classList.contains("neon")).toBe(false);
    expect(win.localStorage.getItem("theme")).toBe("dark");

    lightBtn.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    expect(doc.documentElement.classList.contains("dark")).toBe(false);
    expect(doc.documentElement.classList.contains("neon")).toBe(false);
    expect(win.localStorage.getItem("theme")).toBe("light");
  });

  it("SearchShortcutController focuses search input on / outside text fields and cancels default", () => {
    new SearchShortcutController(doc).attach();
    const search = doc.getElementById("id_search") as HTMLInputElement;
    const down = new win.KeyboardEvent("keydown", {
      key: "/",
      cancelable: true,
    }) as unknown as KeyboardEvent;
    doc.dispatchEvent(down);
    expect(down.defaultPrevented).toBe(true);
    doc.dispatchEvent(new win.KeyboardEvent("keyup", { key: "/" }) as unknown as KeyboardEvent);
    expect(doc.activeElement).toBe(search);
  });

  it("ToastManager strips raw HTML errors, renders role=alert persistently, and supports dismissal", () => {
    expect(ToastManager.extractErrorMessage("<h1>403 Forbidden</h1>")).toBe(
      "Request failed. Verify your input and try again.",
    );
    expect(ToastManager.extractErrorMessage("  Paid events require checkout.  ")).toBe(
      "Paid events require checkout.",
    );

    const manager = new ToastManager(doc);
    manager.attach();
    expect(manager.durationMs).toBe(2500);

    doc.body.dispatchEvent(
      new win.CustomEvent("htmx:responseError", {
        detail: { xhr: { responseText: "<html><body>Server Error</body></html>" } },
      }) as unknown as Event,
    );

    const container = doc.getElementById("toast-container") as HTMLElement;
    expect(container.children.length).toBe(1);
    expect(container.firstElementChild?.getAttribute("role")).toBe("alert");
    expect(container.textContent).toContain("Request failed. Verify your input and try again.");

    const dismiss = container.querySelector("[data-dismiss-toast]") as HTMLButtonElement;
    dismiss.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    expect(container.children.length).toBe(0);
  });

  it("OptimisticRsvpController flips state immediately and rolls back on error", () => {
    new OptimisticRsvpController(doc).attach();
    const btn = doc.getElementById("rsvp-btn") as HTMLElement;
    const count = doc.getElementById("participant-count") as HTMLElement;

    doc.body.dispatchEvent(
      new win.CustomEvent("htmx:beforeRequest", { detail: { elt: btn } }) as unknown as Event,
    );
    expect(btn.dataset.attending).toBe("true");
    expect(btn.textContent).toBe("Attending — Cancel RSVP");
    expect(btn.classList.contains("btn-secondary")).toBe(true);
    expect(count.textContent).toBe("5");

    doc.body.dispatchEvent(
      new win.CustomEvent("htmx:responseError", { detail: { elt: btn } }) as unknown as Event,
    );
    expect(btn.dataset.attending).toBe("false");
    expect(btn.textContent).toBe("RSVP for free");
    expect(btn.classList.contains("btn-primary")).toBe(true);
    expect(count.textContent).toBe("4");
  });

  it("LivePollController pauses and resumes automatic HTMX polling while preserving manual requests", () => {
    new LivePollController(doc).attach();
    const toggle = doc.getElementById("poll-toggle") as HTMLButtonElement;
    const pollEl = doc.getElementById("poll-region") as HTMLElement;

    toggle.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(toggle.textContent).toContain("Updates paused");

    const autoReq = new win.CustomEvent("htmx:beforeRequest", {
      cancelable: true,
      detail: { elt: pollEl },
    }) as unknown as Event;
    doc.body.dispatchEvent(autoReq);
    expect(autoReq.defaultPrevented).toBe(true);

    const manualReq = new win.CustomEvent("htmx:beforeRequest", {
      cancelable: true,
      detail: { elt: doc.getElementById("rsvp-btn") },
    }) as unknown as Event;
    doc.body.dispatchEvent(manualReq);
    expect(manualReq.defaultPrevented).toBe(false);
  });

  it("CopyLinkController copies event URL and swaps copy/copied icons", async () => {
    let copied = "";
    Object.defineProperty(win.navigator, "clipboard", {
      value: {
        writeText: async (text: string) => {
          copied = text;
        },
      },
      configurable: true,
    });
    new CopyLinkController(doc).attach();
    const btn = doc.getElementById("copy-btn") as HTMLButtonElement;
    btn.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    await Promise.resolve();
    expect(copied).toBe("http://testserver/events/1/");
    expect(btn.textContent).toContain("Link copied");
    expect(btn.querySelector("[data-copy-icon]")?.classList.contains("hidden")).toBe(true);
    expect(btn.querySelector("[data-copied-icon]")?.classList.contains("hidden")).toBe(false);
  });

  it("FormValidationController validates uploaded file sizes against dataset limit", () => {
    const validator = new FormValidationController(doc);
    validator.attach();
    expect(validator.maxUploadBytes).toBe(1024);

    const input = doc.getElementById("file-input") as HTMLInputElement;
    Object.defineProperty(input, "files", { value: [{ size: 2048 }], configurable: true });
    input.dispatchEvent(new win.Event("change", { bubbles: true }) as unknown as Event);
    expect(input.validationMessage).toContain("exceeds the maximum limit");

    Object.defineProperty(input, "files", { value: [{ size: 512 }], configurable: true });
    input.dispatchEvent(new win.Event("change", { bubbles: true }) as unknown as Event);
    expect(input.validationMessage).toBe("");
  });

  it("EventManApp.bootstrap initializes all controllers without throwing", () => {
    EventManApp.bootstrap(doc, win.localStorage as unknown as Storage);
    expect(doc.getElementById("themeMenuTrigger")?.dataset.activeTheme).toBe("light");
  });

  it("build:ts emits a classic IIFE script that activates neon theme without module export errors", async () => {
    const pkg = (await Bun.file("package.json").json()) as { scripts: Record<string, string> };
    expect(pkg.scripts["build:ts"]).toContain("--format iife");

    const built = await Bun.build({
      entrypoints: ["./static/src/ts/app.ts"],
      target: "browser",
      format: "iife",
      minify: true,
    });
    expect(built.success).toBe(true);
    const output = built.outputs[0];
    expect(output).toBeDefined();
    const code = (await output?.text()) ?? "";
    expect(code).not.toMatch(/\bexport\s*\{/);

    new Function("window", "document", code)(win, doc);
    const neonBtn = doc.querySelector<HTMLButtonElement>("[data-theme-choice='neon']");
    if (!neonBtn) throw new Error("Missing neon button");
    neonBtn.dispatchEvent(new win.Event("click", { bubbles: true }) as unknown as Event);
    expect(doc.documentElement.classList.contains("dark")).toBe(true);
    expect(doc.documentElement.classList.contains("neon")).toBe(true);
    expect(win.localStorage.getItem("theme")).toBe("neon");
  });
});
