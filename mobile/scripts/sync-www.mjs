// Copy the built-in dependency-free terminal into the Capacitor web bundle.
// index.html stays at www/index.html; all scripts/styles/icons live at www/assets/*
// so the existing absolute /assets/... references work inside the app shell.
import { cpSync, existsSync, mkdirSync, readdirSync, rmSync, copyFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const mobileDir = resolve(here, "..");
const terminalDir = resolve(mobileDir, "..", "terminal");
const www = join(mobileDir, "www");
const assets = join(www, "assets");
rmSync(www, { recursive: true, force: true });
mkdirSync(assets, { recursive: true });
copyFileSync(join(terminalDir, "index.html"), join(www, "index.html"));
if (existsSync(join(terminalDir, "admin.html"))) {
  copyFileSync(join(terminalDir, "admin.html"), join(www, "admin.html"));
}
for (const entry of readdirSync(terminalDir)) {
  if (entry === "index.html" || entry === "admin.html") continue;
  const src = join(terminalDir, entry);
  cpSync(src, join(assets, entry), { recursive: true });
}
console.log(`[mobile] synced terminal -> ${www} (index + assets)`);
