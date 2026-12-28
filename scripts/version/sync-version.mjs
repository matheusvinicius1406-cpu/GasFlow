#!/usr/bin/env node
/**
 * Sincroniza a versão de produto definida em `version.json` (raiz) com todos
 * os componentes do monorepo.
 *
 * Fonte única de verdade: `version.json` → `version` (produto) e
 * `components` (componentes). Todo arquivo de versão dos apps/serviços é
 * derivado daqui:
 *
 *   - backend/app/core/config.py                  → app_version
 *   - frontend|desktop|server-app|whatsapp|agent  → package.json + package-lock.json
 *   - mobile/version.json + gerados               → via mobile/scripts/sync-version.mjs
 *   - README.md                                   → badge de versão
 *
 * Uso:
 *   node scripts/version/sync-version.mjs          # grava
 *   node scripts/version/sync-version.mjs --check  # falha se houver drift
 */

import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = join(SCRIPT_DIR, "..", "..");
const VERSION_FILE = join(REPO_ROOT, "version.json");

const SEMVER = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;

function fail(message) {
  console.error(`[version] ${message}`);
  process.exit(1);
}

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (error) {
    fail(`não foi possível ler ${path}: ${error.message}`);
  }
}

const root = readJson(VERSION_FILE);
if (root.schemaVersion !== 1) fail("version.json: schemaVersion deve ser 1");
if (typeof root.version !== "string" || !SEMVER.test(root.version)) {
  fail(`version.json: version inválido (${JSON.stringify(root.version)})`);
}
if (root.mobile && !Number.isInteger(root.mobile.versionCode)) {
  fail("version.json: mobile.versionCode deve ser inteiro");
}
const components = root.components ?? {};
for (const name of ["backend", "frontend", "desktop", "mobile", "server-app", "whatsapp", "agent"]) {
  const value = components[name];
  if (typeof value !== "string" || !SEMVER.test(value)) {
    fail(`version.json: components.${name} inválido`);
  }
}

const checkOnly = process.argv.includes("--check");
const drift = [];

function sameContent(current, expected) {
  return current !== null && current.replace(/\r\n/g, "\n") === expected.replace(/\r\n/g, "\n");
}

function writeOrCheck(path, expected) {
  let current = null;
  try {
    current = readFileSync(path, "utf8");
  } catch {
    current = null;
  }
  if (sameContent(current, expected)) return;
  if (checkOnly) {
    drift.push(path);
    return;
  }
  writeFileSync(path, expected, "utf8");
}

function readOrEmpty(path) {
  try {
    return readFileSync(path, "utf8");
  } catch {
    return "";
  }
}

// ── package.json + package-lock.json dos componentes Node ──────────────────
const packages = [
  { dir: "frontend", component: "frontend" },
  { dir: "desktop", component: "desktop" },
  { dir: "server-app", component: "server-app" },
  { dir: "whatsapp", component: "whatsapp" },
  { dir: "agent", component: "agent" },
];

for (const { dir, component } of packages) {
  const version = components[component];
  const pkgPath = join(REPO_ROOT, dir, "package.json");
  const lockPath = join(REPO_ROOT, dir, "package-lock.json");
  const pkg = readJson(pkgPath);
  if (pkg.version !== version) {
    const next = { ...pkg, version };
    writeOrCheck(pkgPath, `${JSON.stringify(next, null, 2)}\n`);
  }
  const lock = readOrEmpty(lockPath);
  if (lock) {
    const escaped = pkg.name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = new RegExp(`("name": "${escaped}",\\s*\\n\\s*"version": ")[^"]*(")`, "g");
    const nextLock = lock.replace(pattern, `$1${version}$2`);
    writeOrCheck(lockPath, nextLock);
  }
}

// ── backend/app/core/config.py ─────────────────────────────────────────────
const configPath = join(REPO_ROOT, "backend", "app", "core", "config.py");
const config = readOrEmpty(configPath);
if (config) {
  const next = config.replace(
    /(app_version: str = ")[^"]*(")/,
    `$1${components.backend}$2`,
  );
  if (next === config && !config.includes(`app_version: str = "${components.backend}"`)) {
    fail("config.py: campo app_version não encontrado");
  }
  writeOrCheck(configPath, next);
}

// ── mobile/version.json + gerados ──────────────────────────────────────────
const mobileVersionPath = join(REPO_ROOT, "mobile", "version.json");
const mobileVersion = readJson(mobileVersionPath);
const mobileSpec = root.mobile ?? {};
const nextMobile = {
  ...mobileVersion,
  versionName: components.mobile,
  versionCode: mobileSpec.versionCode ?? mobileVersion.versionCode,
  runtimeVersion: mobileSpec.runtimeVersion ?? mobileVersion.runtimeVersion,
  minimumSupportedVersionCode:
    mobileSpec.minimumSupportedVersionCode ?? mobileVersion.minimumSupportedVersionCode,
  minimumSupportedVersionName:
    mobileSpec.minimumSupportedVersionName ?? mobileVersion.minimumSupportedVersionName,
  minimumSupportedAndroid:
    mobileSpec.minimumSupportedAndroid ?? mobileVersion.minimumSupportedAndroid,
};
writeOrCheck(mobileVersionPath, `${JSON.stringify(nextMobile, null, 2)}\n`);

// ── README.md badge ─────────────────────────────────────────────────────────
const readmePath = join(REPO_ROOT, "README.md");
const readme = readOrEmpty(readmePath);
if (readme) {
  const next = readme
    .replace(/badge\/version-[0-9A-Za-z.+-]+-/g, `badge/version-${root.version}-`)
    .replace(/(\|\s*`frontend\/`\s*\|[^|]*\|\s*[^|]*\|\s*)\*\*[0-9.]+\*\*(\s*\|)/g, `$1**${components.frontend}**$2`)
    .replace(/(\|\s*`desktop\/`\s*\|[^|]*\|\s*[^|]*\|\s*)\*\*[0-9.]+\*\*(\s*\|)/g, `$1**${components.desktop}**$2`)
    .replace(/(\|\s*`mobile\/`\s*\|[^|]*\|\s*[^|]*\|\s*)\*\*[0-9.]+\*\*(\s*\|)/g, `$1**${components.mobile}**$2`)
    .replace(/(\|\s*`whatsapp\/`\s*\|[^|]*\|\s*[^|]*\|\s*)\*\*?[0-9.]+\*\*?(\s*\|)/g, `$1**${components.whatsapp}**$2`)
    .replace(/(\|\s*`agent\/`\s*\|[^|]*\|\s*[^|]*\|\s*)\*\*?[0-9.]+\*\*?(\s*\|)/g, `$1**${components.agent}**$2`);
  writeOrCheck(readmePath, next);
}

// ── mobile/scripts/sync-version.mjs (gera TS, package e espelhos) ──────────
const mobileSync = join(REPO_ROOT, "mobile", "scripts", "sync-version.mjs");
const mobileArgs = [mobileSync];
if (checkOnly) mobileArgs.push("--check");
try {
  execFileSync(process.execPath, mobileArgs, { stdio: "inherit" });
} catch {
  fail("mobile/scripts/sync-version.mjs falhou");
}

if (checkOnly && drift.length > 0) {
  fail(`arquivos fora de sincronia com version.json:\n  ${drift.join("\n  ")}`);
}

console.log(
  checkOnly
    ? `[version] OK — GasFlow ${root.version} sincronizado`
    : `[version] GasFlow ${root.version} aplicado nos componentes`,
);
