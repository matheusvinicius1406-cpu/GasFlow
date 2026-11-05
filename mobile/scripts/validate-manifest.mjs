#!/usr/bin/env node
/**
 * Valida um manifesto de atualização antes de publicá-lo.
 *
 * Faz duas camadas:
 *   1. `parseUpdateManifest` — o mesmo schema que o app aplica em runtime;
 *   2. coerência com `mobile/version.json` e proteção contra downgrade.
 *
 * Uso:
 *   node scripts/validate-manifest.mjs update/stable.json
 *   node scripts/validate-manifest.mjs dist/mobile/stable.json --current-version-code 5
 *
 * Exit code 1 em qualquer erro; exit 0 imprime um resumo.
 */

import { existsSync, readFileSync } from "node:fs";
import { dirname, isAbsolute, join } from "node:path";
import { fileURLToPath } from "node:url";

import { parseUpdateManifest, UPDATER_APPLICATION_ID } from "../src/logic/updateManifest.ts";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const DEFAULT_VERSION_FILE = join(MOBILE_ROOT, "version.json");

function fail(message) {
  console.error(`[manifest] ${message}`);
  process.exit(1);
}

const argv = process.argv.slice(2);
const positional = [];
let currentVersionCode = null;
let versionFile = DEFAULT_VERSION_FILE;

for (let index = 0; index < argv.length; index += 1) {
  const token = argv[index];
  if (token === "--current-version-code") {
    const value = Number.parseInt(argv[index + 1] ?? "", 10);
    if (!Number.isInteger(value)) fail("--current-version-code exige um inteiro");
    currentVersionCode = value;
    index += 1;
  } else if (token === "--version-json") {
    const value = argv[index + 1] ?? "";
    versionFile = isAbsolute(value) ? value : join(MOBILE_ROOT, value);
    index += 1;
  } else {
    positional.push(token);
  }
}

if (positional.length !== 1) {
  fail("uso: node scripts/validate-manifest.mjs <manifest.json> [--current-version-code N] [--version-json path]");
}

const manifestPath = positional[0];
if (!existsSync(manifestPath)) fail(`manifesto não encontrado: ${manifestPath}`);

let raw;
try {
  raw = JSON.parse(readFileSync(manifestPath, "utf8"));
} catch (error) {
  fail(`JSON inválido: ${error.message}`);
}

const parsed = parseUpdateManifest(raw);
if (!parsed.ok || !parsed.manifest) {
  fail(`schema inválido:\n  ${parsed.errors.join("\n  ")}`);
}
const manifest = parsed.manifest;
const errors = [];

const version = JSON.parse(readFileSync(versionFile, "utf8"));
if (manifest.application_id !== UPDATER_APPLICATION_ID) {
  errors.push(`application_id ${manifest.application_id} != ${UPDATER_APPLICATION_ID}`);
}
if (manifest.version_name !== version.versionName) {
  errors.push(`version_name ${manifest.version_name} != version.json ${version.versionName}`);
}
if (manifest.version_code !== version.versionCode) {
  errors.push(`version_code ${manifest.version_code} != version.json ${version.versionCode}`);
}
if (manifest.channel !== version.releaseChannel) {
  errors.push(`channel ${manifest.channel} != version.json ${version.releaseChannel}`);
}
if (manifest.runtime_version !== version.runtimeVersion) {
  errors.push(`runtime_version ${manifest.runtime_version} != version.json ${version.runtimeVersion}`);
}
if (manifest.minimum_supported_version_code !== version.minimumSupportedVersionCode) {
  errors.push(
    `minimum_supported_version_code ${manifest.minimum_supported_version_code} != ` +
      `version.json ${version.minimumSupportedVersionCode}`,
  );
}
if (
  manifest.minimum_supported_android !== undefined &&
  manifest.minimum_supported_android !== version.minimumSupportedAndroid
) {
  errors.push(
    `minimum_supported_android ${manifest.minimum_supported_android} != ` +
      `version.json ${version.minimumSupportedAndroid}`,
  );
}
if (currentVersionCode !== null && manifest.version_code <= currentVersionCode) {
  errors.push(
    `downgrade/republicação bloqueada: manifesto ${manifest.version_code} <= instalado ${currentVersionCode}`,
  );
}

if (errors.length > 0) {
  fail(`manifesto inconsistente:\n  ${errors.join("\n  ")}`);
}

console.log(
  `[manifest] OK — ${manifest.version_name} (${manifest.version_code}), canal ${manifest.channel}, ` +
    `${manifest.apk_size_bytes} bytes, sha256 ${manifest.apk_sha256.slice(0, 12)}…`,
);
