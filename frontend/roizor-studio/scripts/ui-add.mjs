#!/usr/bin/env node
// Re-pulls every affectUI component listed in scripts/affectui-components.txt
// through the shadcn CLI and the "@affectui" registry in components.json.
// Usage: npm run ui:add             – all components in the list
//        npm run ui:add -- button   – only the slugs you name
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const listFile = join(root, "scripts", "affectui-components.txt");

const listed = readFileSync(listFile, "utf8")
  .split(/\r?\n/)
  .map((line) => line.replace(/#.*/, "").trim())
  .filter(Boolean);

const requested = process.argv.slice(2);
const slugs = requested.length ? requested : listed;

if (!slugs.length) {
  console.error("No components listed in scripts/affectui-components.txt");
  process.exit(1);
}

console.log(`Adding ${slugs.length} affectUI component(s): ${slugs.join(", ")}`);

const npx = process.platform === "win32" ? "npx.cmd" : "npx";
const result = spawnSync(
  npx,
  ["--yes", "shadcn@latest", "add", ...slugs.map((s) => `@affectui/${s}`), "--overwrite", "--yes"],
  { cwd: root, stdio: "inherit", shell: process.platform === "win32" },
);

process.exit(result.status ?? 1);
