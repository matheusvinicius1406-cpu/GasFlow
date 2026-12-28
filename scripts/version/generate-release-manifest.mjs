#!/usr/bin/env node
/**
 * Gera `release-manifest.json` (raiz) e o espelho embutido no backend
 * (`backend/app/presentation/api/release_manifest.json`) a partir de
 * `version.json`.
 *
 * O manifesto descreve a versão do produto, a versão de cada componente, a
 * compatibilidade mínima, os serviços exigidos e os artefatos publicados
 * (nome, tamanho e SHA-256 quando presentes no diretório de artefatos).
 *
 * Uso:
 *   node scripts/version/generate-release-manifest.mjs [--check]
 *   node scripts/version/generate-release-manifest.mjs --artifacts <dir>
 */

import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_DIR = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = join(SCRIPT_DIR, "..", "..");
const VERSION_FILE = join(REPO_ROOT, "version.json");
const MANIFEST_FILE = join(REPO_ROOT, "release-manifest.json");
const BACKEND_MIRROR = join(
  REPO_ROOT,
  "backend",
  "app",
  "presentation",
  "api",
  "release_manifest.json",
);

function fail(message) {
  console.error(`[manifest] ${message}`);
  process.exit(1);
}

function readJson(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (error) {
    fail(`não foi possível ler ${path}: ${error.message}`);
  }
}

function parseArgs(argv) {
  const args = { check: false, artifacts: null };
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--check") args.check = true;
    else if (argv[i] === "--artifacts") {
      args.artifacts = argv[i + 1] ?? null;
      i += 1;
    }
  }
  return args;
}

function sha256(path) {
  const hash = createHash("sha256");
  hash.update(readFileSync(path));
  return hash.digest("hex");
}

function collectArtifacts(dir) {
  if (!dir || !existsSync(dir)) return [];
  const entries = [];
  for (const name of readdirSync(dir).sort()) {
    const full = join(dir, name);
    if (!statSync(full).isFile()) continue;
    entries.push({
      name,
      size_bytes: statSync(full).size,
      sha256: sha256(full),
    });
  }
  return entries;
}

function sameContent(current, expected) {
  return current !== null && current.replace(/\r\n/g, "\n") === expected.replace(/\r\n/g, "\n");
}

function readOrEmpty(path) {
  try {
    return readFileSync(path, "utf8");
  } catch {
    return "";
  }
}

const root = readJson(VERSION_FILE);
const args = parseArgs(process.argv.slice(2));

// Cabeça da cadeia Alembic (arquivo de migração mais recente por revisão não
// citado como down_revision de outro). Lê só os arquivos .py de versões.
function alembicHead() {
  const versionsDir = join(REPO_ROOT, "backend", "migrations", "versions");
  if (!existsSync(versionsDir)) return null;
  const files = readdirSync(versionsDir).filter((f) => f.endsWith(".py"));
  const revisions = new Set();
  const downRevisions = new Set();
  for (const file of files) {
    const text = readFileSync(join(versionsDir, file), "utf8");
    const rev = /^revision(?:\s*:\s*str)?\s*=\s*["']([^"']+)["']/m.exec(text);
    const down = /^down_revision(?:\s*:\s*(?:str\s*\|\s*None|Union\[[^\]]+\]|str))?\s*=\s*["']([^"']+)["']/m.exec(text);
    if (rev) revisions.add(rev[1]);
    if (down) downRevisions.add(down[1]);
  }
  const heads = [...revisions].filter((r) => !downRevisions.has(r)).sort();
  return heads.length > 0 ? heads[heads.length - 1] : null;
}

const artifacts = collectArtifacts(args.artifacts);
const manifest = {
  schema_version: 1,
  product: root.product,
  version: root.version,
  release_channel: root.releaseChannel,
  release_date: root.releaseDate,
  components: root.components,
  compatibility: root.compatibility,
  required_services: root.requiredServices ?? [],
  required_migrations: {
    alembic_head: alembicHead(),
  },
  mobile: {
    application_id: "com.gasflowdriver",
    version_code: root.mobile?.versionCode ?? 0,
    minimum_supported_version_code: root.mobile?.minimumSupportedVersionCode ?? 0,
    minimum_supported_version_name: root.mobile?.minimumSupportedVersionName ?? "",
    runtime_version: root.mobile?.runtimeVersion ?? "",
  },
  artifacts,
};

const expected = `${JSON.stringify(manifest, null, 2)}\n`;
if (args.check) {
  for (const path of [MANIFEST_FILE, BACKEND_MIRROR]) {
    let stored;
    try {
      stored = JSON.parse(readOrEmpty(path));
    } catch {
      fail(`${relative(REPO_ROOT, path)} inválido`);
    }
    const { artifacts: storedArtifacts, ...storedRest } = stored;
    const { artifacts: expectedArtifacts, ...expectedRest } = manifest;
    if (JSON.stringify(storedRest) !== JSON.stringify(expectedRest)) {
      fail(`${relative(REPO_ROOT, path)} fora de sincronia com version.json`);
    }
    if (args.artifacts && JSON.stringify(storedArtifacts) !== JSON.stringify(expectedArtifacts)) {
      fail(`${relative(REPO_ROOT, path)} com artefatos divergentes`);
    }
  }
  console.log(`[manifest] OK — GasFlow ${root.version}`);
} else {
  writeFileSync(MANIFEST_FILE, expected, "utf8");
  writeFileSync(BACKEND_MIRROR, expected, "utf8");
  console.log(`[manifest] GasFlow ${root.version} — ${artifacts.length} artefato(s)`);
}
