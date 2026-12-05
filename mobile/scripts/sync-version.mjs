#!/usr/bin/env node
/**
 * Sincroniza `mobile/version.json` (fonte única de verdade) com os arquivos
 * que precisam consumir a versão:
 *
 *   - `mobile/src/generated/version.ts`  → TypeScript (app)
 *   - `mobile/package.json`              → metadados npm
 *
 * O Gradle lê `mobile/version.json` diretamente (`android/app/build.gradle`),
 * então não há uma terceira cópia para sincronizar.
 *
 * Uso:
 *   node scripts/sync-version.mjs          # grava
 *   node scripts/sync-version.mjs --check  # falha (exit 1) se houver drift
 */

import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const VERSION_FILE = join(MOBILE_ROOT, "version.json");
const GENERATED_TS = join(MOBILE_ROOT, "src", "generated", "version.ts");
const PACKAGE_JSON = join(MOBILE_ROOT, "package.json");
const PACKAGE_LOCK = join(MOBILE_ROOT, "package-lock.json");

const SEMVER = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const RUNTIME = /^[A-Za-z0-9._-]+$/;

function fail(message) {
  console.error(`[version] ${message}`);
  process.exit(1);
}

function readVersion() {
  let parsed;
  try {
    parsed = JSON.parse(readFileSync(VERSION_FILE, "utf8"));
  } catch (error) {
    fail(`não foi possível ler version.json: ${error.message}`);
  }

  if (parsed.schemaVersion !== 1) fail("schemaVersion deve ser 1");
  if (typeof parsed.versionName !== "string" || !SEMVER.test(parsed.versionName)) {
    fail(`versionName inválido: ${JSON.stringify(parsed.versionName)}`);
  }
  if (!Number.isInteger(parsed.versionCode) || parsed.versionCode <= 0) {
    fail("versionCode deve ser inteiro > 0");
  }
  if (typeof parsed.runtimeVersion !== "string" || !RUNTIME.test(parsed.runtimeVersion)) {
    fail("runtimeVersion inválido (use [A-Za-z0-9._-])");
  }
  if (parsed.releaseChannel !== "stable" && parsed.releaseChannel !== "beta") {
    fail("releaseChannel deve ser 'stable' ou 'beta'");
  }
  if (
    !Number.isInteger(parsed.minimumSupportedVersionCode) ||
    parsed.minimumSupportedVersionCode < 0 ||
    parsed.minimumSupportedVersionCode > parsed.versionCode
  ) {
    fail("minimumSupportedVersionCode deve ser inteiro entre 0 e versionCode");
  }
  if (
    !Number.isInteger(parsed.minimumSupportedAndroid) ||
    parsed.minimumSupportedAndroid < 21 ||
    parsed.minimumSupportedAndroid > 50
  ) {
    fail("minimumSupportedAndroid deve ser inteiro entre 21 e 50");
  }
  if (
    parsed.lanFallbackBaseUrl !== undefined &&
    parsed.lanFallbackBaseUrl !== "" &&
    (typeof parsed.lanFallbackBaseUrl !== "string" ||
      !/^https?:\/\/[^\s]+$/i.test(parsed.lanFallbackBaseUrl))
  ) {
    fail("lanFallbackBaseUrl deve ser vazio ou uma URL http(s) valida");
  }
  return parsed;
}

function renderTs(version) {
  return `/**
 * GERADO POR scripts/sync-version.mjs - NAO EDITE A MAO.
 *
 * Fonte unica: mobile/version.json
 */
export const APP_VERSION = {
  versionName: ${JSON.stringify(version.versionName)},
  versionCode: ${version.versionCode},
  runtimeVersion: ${JSON.stringify(version.runtimeVersion)},
  releaseChannel: ${JSON.stringify(version.releaseChannel)},
  minimumSupportedVersionCode: ${version.minimumSupportedVersionCode},
  minimumSupportedAndroid: ${version.minimumSupportedAndroid},
  /**
   * Fallback LAN opcional, definido no version.json do build. Vazio em builds
   * de producao; usado apenas quando o endpoint publico estiver indisponivel.
   */
  lanFallbackBaseUrl: ${JSON.stringify(version.lanFallbackBaseUrl ?? "")},
} as const;

export type AppVersion = typeof APP_VERSION;
`;
}

function renderPackageJson(version, current) {
  const next = { ...current, version: version.versionName };
  return `${JSON.stringify(next, null, 2)}\n`;
}

/**
 * Atualiza apenas os dois campos de versão do lockfile (raiz e entrada do
 * pacote). Reescrever o lock inteiro geraria diff em milhares de linhas sem
 * necessidade — a versão do app não altera nenhuma resolução de dependência.
 */
function renderPackageLock(version, current) {
  return current.replace(
    /("name": "gasflow-mobile",\s*\n\s*"version": ")[^"]*(")/g,
    `$1${version.versionName}$2`,
  );
}

function writeOrCheck(path, expected, checkOnly, drift) {
  let current = null;
  try {
    current = readFileSync(path, "utf8");
  } catch {
    current = null;
  }
  if (current === expected) return;
  if (checkOnly) {
    drift.push(path);
    return;
  }
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, expected, "utf8");
}

const version = readVersion();
const checkOnly = process.argv.includes("--check");
const drift = [];

const pkg = JSON.parse(readFileSync(PACKAGE_JSON, "utf8"));
writeOrCheck(GENERATED_TS, renderTs(version), checkOnly, drift);
writeOrCheck(PACKAGE_JSON, renderPackageJson(version, pkg), checkOnly, drift);
writeOrCheck(
  PACKAGE_LOCK,
  renderPackageLock(version, readFileSync(PACKAGE_LOCK, "utf8")),
  checkOnly,
  drift,
);

if (checkOnly && drift.length > 0) {
  fail(`arquivos fora de sincronia com version.json:\n  ${drift.join("\n  ")}`);
}

console.log(
  checkOnly
    ? `[version] OK — ${version.versionName} (${version.versionCode}) sincronizado`
    : `[version] ${version.versionName} (${version.versionCode}) aplicado em package.json + package-lock.json + src/generated/version.ts`,
);
