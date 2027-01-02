// Screenshots of the demo Home Assistant set up by setup_demo.py (Playwright, Chromium).
//
//   node docs/demo/screenshots.mjs <config dir> <output dir> [name ...]
//
// Signs in with the token setup_demo.py saved, then captures each shot at deviceScaleFactor 2,
// cropped to the card or dialog. PNGs are optimised afterwards (see docs/demo/README.md).
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");

const HA = "http://127.0.0.1:8123";
const [configDir, outDir, ...only] = process.argv.slice(2);
const tokens = JSON.parse(fs.readFileSync(path.join(configDir, "demo_token.json"), "utf8"));
fs.mkdirSync(outDir, { recursive: true });

// Find an element through open shadow roots: a list of selectors, each searched below the last.
const DEEP = `
  window.__deep = (chain) => {
    let roots = [document];
    let found = null;
    for (const selector of chain) {
      found = null;
      const queue = [...roots];
      while (queue.length && !found) {
        const root = queue.shift();
        const hit = root.querySelector(selector);
        if (hit) { found = hit; break; }
        for (const el of root.querySelectorAll("*")) if (el.shadowRoot) queue.push(el.shadowRoot);
      }
      if (!found) return null;
      roots = [found.shadowRoot || found, found];
    }
    return found;
  };
`;

async function newPage(browser, { dark = false, width = 1100, height = 900 } = {}) {
  const context = await browser.newContext({
    viewport: { width, height },
    deviceScaleFactor: 2,
    colorScheme: dark ? "dark" : "light",
    locale: "en-GB",
    timezoneId: "Europe/Stockholm",
  });
  const hassTokens = {
    ...tokens,
    hassUrl: HA,
    clientId: `${HA}/`,
    expires: Date.now() + tokens.expires_in * 1000,
  };
  await context.addInitScript(
    ([stored, isDark, deep]) => {
      localStorage.setItem("hassTokens", JSON.stringify(stored));
      localStorage.setItem("selectedTheme", JSON.stringify({ theme: "default", dark: isDark }));
      localStorage.setItem("dockedSidebar", JSON.stringify("always_hidden"));
      (0, eval)(deep);
    },
    [hassTokens, dark, DEEP],
  );
  return context.newPage();
}

async function box(page, chain) {
  const handle = await page.waitForFunction((c) => window.__deep(c), chain, { timeout: 30000 });
  return handle.asElement();
}

async function shotElement(page, chain, name, pad = 0) {
  const element = await box(page, chain);
  await page.waitForTimeout(1500);
  // Some cards (the calendar) lay out before their final width is known.
  await page.evaluate(() => window.dispatchEvent(new Event("resize")));
  await page.waitForTimeout(1500);
  const b = await element.boundingBox();
  const clip = { x: Math.max(0, b.x - pad), y: Math.max(0, b.y - pad), width: b.width + 2 * pad, height: b.height + 2 * pad };
  await page.screenshot({ path: path.join(outDir, `${name}.png`), clip });
  console.log("saved", name);
}

async function dashboard(browser, view, card, name, opts = {}) {
  const page = await newPage(browser, opts);
  await page.goto(`${HA}/lovelace/${view}`);
  await shotElement(page, ["hui-view", card], name, 0);
  await page.context().close();
}

async function moreInfo(browser, entityId, name, opts = {}) {
  const page = await newPage(browser, opts);
  await page.goto(`${HA}/lovelace/tasks`);
  await box(page, ["hui-view"]);
  await page.evaluate((id) => {
    document.querySelector("home-assistant").dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }),
    );
  }, entityId);
  await page.waitForTimeout(2500);
  await shotElement(page, ["ha-more-info-dialog", "ha-dialog", ".mdc-dialog__surface, [part~=dialog], dialog"], name);
  await page.context().close();
}

async function automation(browser, name) {
  const page = await newPage(browser, { width: 1000, height: 1000 });
  await page.goto(`${HA}/config/automation/edit/notify_assigned_task`);
  await box(page, ["ha-automation-trigger"]);
  await page.waitForTimeout(1500);
  // Expand the trigger row so its event type and data show.
  const row = await box(page, ["ha-automation-trigger", "ha-automation-trigger-row"]);
  await row.click({ position: { x: 60, y: 24 } }).catch(() => {});
  await page.waitForTimeout(1500);
  await shotElement(page, ["manual-automation-editor"], name);
  await page.context().close();
}

async function configFlow(browser, name) {
  const page = await newPage(browser, { width: 900, height: 1100 });
  await page.goto(`${HA}/config/integrations/dashboard/add?domain=notion_workspace`);
  await page.waitForTimeout(4000);
  await page.getByRole("button", { name: "OK" }).click();
  await page.waitForTimeout(2500);
  const tokenOption = page.getByText("Token (personal access token or internal integration)");
  if (await tokenOption.count()) {
    await tokenOption.first().click();
    await page.waitForTimeout(1500);
  }
  await page.locator("input[type=password]").fill("ntn_second");
  await page.getByRole("button", { name: "Submit" }).click();
  await page.waitForTimeout(3000);
  // Open the database picker so the list shows.
  await page.getByRole("button", { name: "Databases" }).first().click({ timeout: 5000 }).catch(() => {});
  await page.waitForTimeout(1500);
  // The open picker reaches below the dialog: clip to the dialog and the list together.
  await page.screenshot({ path: path.join(outDir, `${name}.png`), clip: { x: 160, y: 390, width: 580, height: 470 } });
  console.log("saved", name);
  // Close the dialog so the unfinished flow is aborted and the next run can start a new one.
  for (let i = 0; i < 2; i += 1) {
    await page.keyboard.press("Escape");
    await page.waitForTimeout(1000);
  }
  await page.context().close();
}

const SHOTS = {
  "todo-list": (b) => dashboard(b, "tasks", "hui-todo-list-card", "todo-list", { width: 720, height: 1500 }),
  "todo-list-dark": (b) => dashboard(b, "tasks", "hui-todo-list-card", "todo-list-dark", { width: 720, height: 1500, dark: true }),
  calendar: (b) => dashboard(b, "calendar", "hui-calendar-card", "calendar", { width: 1100 }),
  "calendar-dark": (b) => dashboard(b, "calendar", "hui-calendar-card", "calendar-dark", { width: 1100, dark: true }),
  table: (b) => dashboard(b, "table", "hui-markdown-card", "table", { width: 900 }),
  "page-content": (b) => dashboard(b, "manual", "hui-markdown-card", "page-content", { width: 720, height: 1400 }),
  "page-properties": (b) => dashboard(b, "heating", "hui-entities-card", "page-properties", { width: 620 }),
  "event-entity": (b) => moreInfo(b, "event.household_changes", "event-entity", { width: 900, height: 1000 }),
  automation: (b) => automation(b, "automation"),
  "config-flow": (b) => configFlow(b, "config-flow"),
};

const browser = await chromium.launch();
try {
  for (const [name, shot] of Object.entries(SHOTS)) {
    if (only.length && !only.includes(name)) continue;
    try {
      await shot(browser);
    } catch (err) {
      console.error("failed", name, err.message);
    }
  }
} finally {
  await browser.close();
}
