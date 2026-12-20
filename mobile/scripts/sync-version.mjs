#!/usr/bin/env node
/**
 * Sincroniza `mobile/version.json` (fonte única de verdade) com tudo que
 * precisa consumir a versão:
 *
 *   - `mobile/src/generated/version.ts`                    → TypeScript (app)
 *   - `mobile/package.json`                                → metadados npm
 *   - `mobile/package-lock.json`                           → versão do pacote
 *   - `mobile_version.json` (raiz do repo)                  → espelho legado
 *   - `backend/app/presentation/api/mobile_version.json`     → espelho que entra
 *     na imagem do backend (contexto de build é `./backend`)
 *
 * O Gradle lê `mobile/version.json` diretamente (`android/app/build.gradle`),
 * então não há uma terceira cópia de versão para sincronizar.
 *
 * Por que dois espelhos: o endpoint `GET /api/v1/mobile/version` roda dentro
 * do container, cujo contexto de build é `./backend`. Sem o espelho embutido o
 * backend não enxerga `mobile/version.json` e cai nos defaults — era isso que
 * fazia o backend anunciar 1.2.1 enquanto o app era 1.2.3.
 *
 * Campos editoriais (`download_url`, `changelog`, `release_date`, `mandatory`)
 * e de integridade (`apk_sha256`, `apk_size_bytes`) descrevem um release, não
 * a numeração: eles são preservados enquanto a versão não muda e zerados quando
 * `versionName` muda, até `generate-manifest.mjs` preencher o APK daquela run.
 *
 * Uso:
 *   node scripts/sync-version.mjs          # grava
 *   node scripts/sync-version.mjs --check  # falha (exit 1) se houver drift
 */

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { renderMirror } from "./updateContract.mjs";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = join(MOBILE_ROOT, "..");
const VERSION_FILE = join(MOBILE_ROOT, "version.json");
const GENERATED_TS = join(MOBILE_ROOT, "src", "generated", "version.ts");
const PACKAGE_JSON = join(MOBILE_ROOT, "package.json");
const PACKAGE_LOCK = join(MOBILE_ROOT, "package-lock.json");
const LEGACY_MIRROR = join(REPO_ROOT, "mobile_version.json");
const BACKEND_MIRROR = join(REPO_ROOT, "backend", "app", "presentation", "api", "mobile_version.json");

const SEMVER = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;
const RUNTIME = /^[A-Za-z0-9._-]+$/;

function fail(message) {
  console.error(`[version] ${message}`);
  process.exit(1);
}

function readJsonOrNull(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch {
    return null;
  }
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
    typeof parsed.minimumSupportedVersionName !== "string" ||
    !SEMVER.test(parsed.minimumSupportedVersionName)
  ) {
    fail("minimumSupportedVersionName deve ser uma versão x.y.z");
  }
  const floor = parsed.minimumSupportedVersionName.split(".").map(Number);
  const latest = parsed.versionName.split(".").map(Number);
  for (let index = 0; index < 3; index += 1) {
    if (floor[index] !== latest[index]) {
      if (floor[index] > latest[index]) {
        fail("minimumSupportedVersionName não pode ser maior que versionName");
      }
      break;
    }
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
  if (
    parsed.publicBaseUrl !== undefined &&
    parsed.publicBaseUrl !== "" &&
    (typeof parsed.publicBaseUrl !== "string" ||
      !/^https:\/\/[^\s]+$/i.test(parsed.publicBaseUrl))
  ) {
    fail("publicBaseUrl deve ser vazio ou uma URL HTTPS valida");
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
  minimumSupportedVersionName: ${JSON.stringify(version.minimumSupportedVersionName)},
  minimumSupportedAndroid: ${version.minimumSupportedAndroid},
  /**
   * Fallback LAN opcional, definido no version.json do build. Vazio em builds
   * de producao; usado apenas quando o endpoint publico estiver indisponivel.
   */
  lanFallbackBaseUrl: ${JSON.stringify(version.lanFallbackBaseUrl ?? "")},
  publicBaseUrl: ${JSON.stringify(version.publicBaseUrl ?? "")},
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

/**
 * Compara ignorando o tipo de fim de linha. Os arquivos são gravados com \n,
 * mas o checkout do Git no Windows (core.autocrlf) entrega \r\n — comparar o
 * texto cru fazia o `--check` acusar drift em todo arquivo já commitado.
 */
function sameContent(current, expected) {
  return current !== null && current.replace(/\r\n/g, "\n") === expected.replace(/\r\n/g, "\n");
}

function writeOrCheck(path, expected, checkOnly, drift) {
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
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, expected, "utf8");
}

const version = readVersion();

// Fallback LAN só no build de laboratório, nunca commitado no código.
// O IP do Home Server muda com o DHCP: `version.json` fica com "" e o build do
// laboratório injeta o endereço com GASFLOW_LAN_FALLBACK=http://<ip>:8090.
// Em produção o app descobre a LAN pelo documento /.well-known do servidor.
const lanOverride = (process.env.GASFLOW_LAN_FALLBACK ?? "").trim();
if (lanOverride) {
  if (!/^https?:\/\/[^\s]+$/i.test(lanOverride)) {
    fail("GASFLOW_LAN_FALLBACK deve ser uma URL http(s)");
  }
  version.lanFallbackBaseUrl = lanOverride.replace(/\/+$/, "");
}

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

// Espelhos do contrato: gerados dos MESMOS dados, então nunca divergem entre si
// nem do `version.json` do app.
const legacyPrevious = readJsonOrNull(LEGACY_MIRROR);
const backendPrevious = readJsonOrNull(BACKEND_MIRROR);
// A primeira execução precisa de um lugar de onde herdar os dados editoriais
// (URL do APK, changelog, data): usa o espelho da raiz se ele já existir.
const previous = legacyPrevious ?? backendPrevious;
const _legacyPublished = legacyPrevious !== null;

writeOrCheck(LEGACY_MIRROR, renderMirror(version, previous, { applicationId: false }), checkOnly, drift);
writeOrCheck(BACKEND_MIRROR, renderMirror(version, previous, { applicationId: true }), checkOnly, drift);

if (checkOnly && drift.length > 0) {
  fail(`arquivos fora de sincronia com version.json:\n  ${drift.join("\n  ")}`);
}

console.log(
  checkOnly
    ? `[version] OK — ${version.versionName} (${version.versionCode}) sincronizado`
    : `[version] ${version.versionName} (${version.versionCode}) aplicado em package.json + package-lock.json + src/generated/version.ts + espelhos do contrato`,
);
