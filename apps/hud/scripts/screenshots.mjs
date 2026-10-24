// Headless captures of the HUD against running services (translator 8710, agents 8720 in dry run, HUD 3000).
// Usage: node scripts/screenshots.mjs [outDir]. CHROME_PATH overrides the browser binary.
// Start the agents server fresh so the home capture shows an idle crew.

import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { chromium } from "playwright-core";

const out = resolve(process.argv[2] ?? "../../screenshots");
const base = process.env.HUD_URL ?? "http://localhost:3000";
const flp = resolve(process.env.FLP ?? "../../fixtures/demo.flp");
mkdirSync(out, { recursive: true });

const browser = await chromium.launch({
  executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome",
  args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--autoplay-policy=no-user-gesture-required"],
});
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 });
page.on("console", (m) => m.type() === "error" && console.error("[page]", m.text()));
const shot = async (name) => {
  await page.screenshot({ path: `${out}/${name}.png` });
  console.log(`${out}/${name}.png`);
};

await page.goto(base, { waitUntil: "networkidle" });
await page.getByRole("button", { name: /live/i }).waitFor({ timeout: 10000 });
await page.waitForTimeout(3500);
await shot("01-home-mesh");

await page.keyboard.press("1");
await page.fill("#idea", "dark trap with a haunted choir, 140 bpm");
await page.keyboard.press("Control+Enter");
await page.locator('[data-role="mix_engineer"][data-status="working"]').waitFor({ timeout: 60000 });
await page.waitForTimeout(900);
await shot("02-agents-midrun");

await page.getByText("Your call", { exact: true }).first().waitFor({ timeout: 90000 });
await page.waitForTimeout(1200);
await shot("04-approval");

await page.mouse.move(0, 0);
await page.keyboard.press("u");
await page.waitForTimeout(400);
await page.keyboard.press("u");
await page.waitForTimeout(1000);
await shot("05-approval-undo");

await page.keyboard.press("2");
await page.locator('input[accept=".flp"]').setInputFiles(flp);
await page.getByText("Live translator").waitFor({ timeout: 15000 });
await page.getByRole("button", { name: /Fruity Soft Clipper/ }).first().click();
await page.waitForTimeout(900);
await shot("03-recipe-viewer");

await page.keyboard.press("Control+k");
await page.waitForTimeout(500);
await page.keyboard.type("undo");
await page.waitForTimeout(400);
await shot("06-command-palette");

await browser.close();
