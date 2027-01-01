#!/usr/bin/env node
/**
 * Gera o store próprio de atualizações do GasFlow a partir dos artefatos
 * reais e das fontes de versão (`version.json` e `mobile/version.json`).
 *
 * Estrutura gerada em `updates/`:
 *   manifest.json                 -> última release publicada por componente/canal
 *   versions.json                 -> histórico de versões publicadas
 *   changelog.json                -> notas de release
 *   mobile/{stable,beta}.json     -> manifesto consumido pelo app do entregador
 *   releases/{stable,beta}/...    -> instaladores/APKs (não versionados no Git)
 *   releases/archive/<stamp>/...  -> snapshot dos manifestos anteriores
 *
 * Garantias:
 * - artefatos e respectivos `.sha256` são gravados (cópia temporária + rename)
 *   ANTES dos manifestos; manifesto é o último arquivo trocado;
 * - nenhuma escrita de JSON é parcial (temp + rename atômico no mesmo dir);
 * - versão já publicada é imutável: mesmo nome com bytes diferentes falha,
 *   e downgrade/republicação exigem `--allow-downgrade` / `--allow-republish`;
 * - `--status draft` não substitui o manifesto ativo (não derruba a release
 *   publicada);
 * - com `--sign-key`/`GASFLOW_MANIFEST_SIGNING_KEY` (ECDSA P-256 + SHA-256):
 *   assina o binário Desktop (`release.signature`) e o manifesto mobile
 *   (`manifest_signature`), validando a assinatura antes de publicar.
 *
 * Espelha manifest.json/versions.json/changelog.json e os manifestos mobile em
 * `backend/app/presentation/api/updates_store/` para entrarem na imagem Docker
 * (cujo contexto de build é `./backend`).
 *
 * Uso:
 *   node scripts/updates/generate-updates-store.mjs \
 *     --desktop "dist-release/1.4.2-artifacts/GasFlow-Desktop-Setup-1.4.2.exe" \
 *     --mobile "dist-release/1.4.2-artifacts/GasFlowDriver-1.4.2.apk" \
 *     --sign-key C:\GasFlowData\keys\ota-signing-private.pem \
 *     --key-id ota-2026-1 \
 *     --require-signature
 *
 * Opcionais: --channel stable|beta, --release-date YYYY-MM-DD,
 * --notes-file <arquivo>, --mandatory, --rollout <0-100>,
 * --status published|draft, --public-base-url <https://...>, --out-dir <dir>,
 * --shipped-dir <dir>, --allow-downgrade, --allow-republish.
 */

import {
  createHash,
  createPrivateKey,
  createPublicKey,
  createSign,
  createVerify,
  verify as cryptoVerify,
} from "node:crypto";
import {
  closeSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  openSync,
  readFileSync,
  readSync,
  realpathSync,
  renameSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { renderMirror } from "../../mobile/scripts/updateContract.mjs";
import {
  canonicalManifestPayload,
  MANIFEST_SIGNATURE_ALG,
} from "../../mobile/src/logic/manifestSignature.ts";

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const PRODUCT_VERSION_FILE = join(REPO_ROOT, "version.json");
const MOBILE_VERSION_FILE = join(REPO_ROOT, "mobile", "version.json");
const ROOT_MIRROR = join(REPO_ROOT, "mobile_version.json");
const BACKEND_MIRROR = join(
  REPO_ROOT,
  "backend",
  "app",
  "presentation",
  "api",
  "mobile_version.json",
);
const BACKEND_STORE = join(
  REPO_ROOT,
  "backend",
  "app",
  "presentation",
  "api",
  "updates_store",
);

function fail(message) {
  console.error(`[updates] ${message}`);
  process.exit(1);
}

function parseArgs(argv) {
  const args = { flags: new Set() };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith("--")) fail(`argumento inesperado: ${token}`);
    const key = token.slice(2);
    const next = argv[index + 1];
    if (next === undefined || next.startsWith("--")) {
      args.flags.add(key);
      continue;
    }
    args[key] = next;
    index += 1;
  }
  return args;
}

function envFlag(name) {
  const value = String(process.env[name] ?? "").trim().toLowerCase();
  return value === "1" || value === "true" || value === "yes";
}

function readJson(path, fallback = null) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch {
    return fallback;
  }
}

function writeFileAtomic(path, content) {
  mkdirSync(dirname(path), { recursive: true });
  const temp = `${path}.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}.tmp`;
  try {
    writeFileSync(temp, content, "utf8");
    renameSync(temp, path);
  } finally {
    if (existsSync(temp)) {
      try {
        unlinkSync(temp);
      } catch {
        /* melhor esforço */
      }
    }
  }
}

function writeJsonAtomic(path, data) {
  writeFileAtomic(path, `${JSON.stringify(data, null, 2)}\n`);
}

function isInsideDir(root, candidate) {
  const real = (p) => {
    try {
      return realpathSync(p);
    } catch {
      return resolve(p);
    }
  };
  const rel = relative(real(root), real(candidate));
  return rel === "" || (!rel.startsWith(`..${sep}`) && rel !== ".." && !isAbsolute(rel));
}

function sha256File(path) {
  const hash = createHash("sha256");
  const buffer = readFileSync(path);
  hash.update(buffer);
  return { sha256: hash.digest("hex"), size: buffer.length };
}

/**
 * Lê o arquivo em streaming, devolvendo SHA-256/tamanho e (quando há chave
 * privada) a assinatura ECDSA P-256/SHA-256 DER em base64 sobre os bytes do
 * arquivo — a mesma assinatura verificada pelo updater Desktop.
 */
function inspectArtifact(path, privateKey = null) {
  const hash = createHash("sha256");
  const signer = privateKey ? createSign("sha256") : null;
  const buffer = Buffer.allocUnsafe(1024 * 1024);
  const fd = openSync(path, "r");
  let size = 0;
  try {
    for (;;) {
      const read = readSync(fd, buffer, 0, buffer.length, null);
      if (read <= 0) break;
      size += read;
      const chunk = buffer.subarray(0, read);
      hash.update(chunk);
      if (signer) signer.update(chunk);
    }
  } finally {
    closeSync(fd);
  }
  const signature = signer
    ? signer.sign({ key: privateKey, dsaEncoding: "der" }).toString("base64")
    : null;
  return { sha256: hash.digest("hex"), size, signature };
}

function verifyFileSignature(path, signatureBase64, publicKey) {
  const verifier = createVerify("sha256");
  const buffer = Buffer.allocUnsafe(1024 * 1024);
  const fd = openSync(path, "r");
  try {
    for (;;) {
      const read = readSync(fd, buffer, 0, buffer.length, null);
      if (read <= 0) break;
      verifier.update(buffer.subarray(0, read));
    }
  } finally {
    closeSync(fd);
  }
  return verifier.verify(
    { key: publicKey, dsaEncoding: "der" },
    Buffer.from(signatureBase64, "base64"),
  );
}

function loadSigningKey(args) {
  const keyPathRaw = args["sign-key"] ?? process.env.GASFLOW_MANIFEST_SIGNING_KEY ?? "";
  const keyIdRaw = args["key-id"] ?? process.env.GASFLOW_MANIFEST_KEY_ID ?? "";
  const requireSignature = args.flags.has("require-signature") || envFlag("GASFLOW_REQUIRE_MANIFEST_SIGNATURE");
  const keyPath = String(keyPathRaw).trim();
  const keyId = String(keyIdRaw).trim();

  if (!keyPath) {
    if (requireSignature) {
      fail(
        "assinatura obrigatória: informe --sign-key/GASFLOW_MANIFEST_SIGNING_KEY e --key-id/GASFLOW_MANIFEST_KEY_ID",
      );
    }
    return null;
  }
  if (!keyId) fail("--sign-key exige --key-id (ou GASFLOW_MANIFEST_KEY_ID)");
  if (keyId.length > 64) fail("--key-id deve ter no máximo 64 caracteres");
  const resolved = isAbsolute(keyPath) ? keyPath : resolve(REPO_ROOT, keyPath);
  if (!existsSync(resolved) || !statSync(resolved).isFile()) {
    fail(`chave de assinatura não encontrada: ${resolved}`);
  }
  if (isInsideDir(REPO_ROOT, resolved)) {
    fail("a chave privada está dentro do repositório — mova-a para fora antes de assinar");
  }
  let privateKey;
  try {
    privateKey = createPrivateKey(readFileSync(resolved, "utf8"));
  } catch (error) {
    fail(`chave privada ilegível: ${error.message}`);
  }
  if (
    privateKey.asymmetricKeyType !== "ec" ||
    privateKey.asymmetricKeyDetails?.namedCurve !== "prime256v1"
  ) {
    fail("a chave precisa ser EC P-256 (prime256v1) — outra curva não verifica sob o alg declarado");
  }
  const publicKey = createPublicKey(privateKey);
  const publicSpkiBase64 = publicKey.export({ type: "spki", format: "der" }).toString("base64");
  // A chave usada para assinar precisa ser a MESMA cuja pública está embutida
  // nos clientes (Desktop/Mobile) e listada em trusted-keys.json. Assinar com
  // outra chave geraria manifesto que o app recusa (fail-closed).
  const trusted = readJson(join(REPO_ROOT, "scripts", "updates", "trusted-keys.json"), null);
  const trustedKey = trusted?.keys?.[keyId];
  if (!trustedKey) {
    fail(
      `key_id "${keyId}" não está em scripts/updates/trusted-keys.json — ` +
        "embuta a chave pública nos clientes antes de assinar manifestos",
    );
  }
  if (trustedKey !== publicSpkiBase64) {
    fail(
      `a chave privada informada não corresponde à chave pública confiável de "${keyId}" ` +
        "(scripts/updates/trusted-keys.json)",
    );
  }
  console.log(`[updates] assinatura ativa: key_id=${keyId} (${MANIFEST_SIGNATURE_ALG})`);
  return { privateKey, publicKey, publicSpkiBase64, keyId };
}

function todayUtc() {
  return new Date().toISOString().slice(0, 10);
}

function resolveInputPath(value, base = REPO_ROOT) {
  if (!value) return null;
  return isAbsolute(value) ? value : resolve(base, value);
}

function findArtifact(candidate, fallbackDir, defaultName) {
  if (candidate) {
    const path = resolveInputPath(candidate);
    if (!existsSync(path) || !statSync(path).isFile()) {
      fail(`artefato não encontrado: ${path}`);
    }
    return path;
  }
  const guesses = [
    fallbackDir,
    join(REPO_ROOT, "dist-release", "1.4.2-artifacts"),
    join(REPO_ROOT, "dist-release"),
  ].filter(Boolean);
  for (const dir of guesses) {
    const path = join(dir, defaultName);
    if (existsSync(path) && statSync(path).isFile()) return path;
  }
  return null;
}

function readNotes(args, component, version, existingEntry) {
  if (args["notes-file"]) {
    const path = resolveInputPath(args["notes-file"]);
    if (!existsSync(path)) fail(`--notes-file não encontrado: ${path}`);
    const lines = readFileSync(path, "utf8")
      .split(/\r?\n/)
      .map((line) => line.replace(/^[-*#\s]+/, "").trim())
      .filter(Boolean);
    if (lines.length > 0) return lines.slice(0, 30);
  }
  const releaseNoteFile = join(
    REPO_ROOT,
    component === "mobile" ? "mobile" : "docs",
    "release-notes",
    `${version}.md`,
  );
  if (existsSync(releaseNoteFile)) {
    const lines = readFileSync(releaseNoteFile, "utf8")
      .split(/\r?\n/)
      .map((line) => line.replace(/^[-*#\s]+/, "").trim())
      .filter(Boolean);
    if (lines.length > 0) return lines.slice(0, 30);
  }
  if (arrayNonEmpty(existingEntry?.notes)) return existingEntry.notes;
  return [
    component === "mobile"
      ? `Atualização ${version} do GasFlow Entregador.`
      : `Atualização ${version} do GasFlow Desktop.`,
  ];
}

function arrayNonEmpty(value) {
  return Array.isArray(value) && value.length > 0;
}

function upsertVersion(versions, entry) {
  const filtered = versions.filter(
    (item) =>
      !(
        item &&
        item.component === entry.component &&
        item.channel === entry.channel &&
        item.version === entry.version
      ),
  );
  filtered.push(entry);
  return filtered;
}

function parseSemver(value) {
  if (typeof value !== "string") return null;
  let text = value.trim();
  if (text.startsWith("v") || text.startsWith("V")) text = text.slice(1);
  const core = text.split("-", 1)[0].split("+", 1)[0];
  const parts = core.split(".");
  if (parts.length < 1 || parts.length > 4 || parts.some((p) => !/^\d+$/.test(p))) return null;
  const nums = parts.map(Number);
  while (nums.length < 3) nums.push(0);
  return nums;
}

function compareSemver(left, right) {
  const a = parseSemver(left);
  const b = parseSemver(right);
  if (!a || !b) return null;
  const width = Math.max(a.length, b.length);
  for (let i = 0; i < width; i += 1) {
    const x = a[i] ?? 0;
    const y = b[i] ?? 0;
    if (x < y) return -1;
    if (x > y) return 1;
  }
  return 0;
}

function archiveCurrentStore(outDir, currentManifest) {
  if (!currentManifest || !currentManifest.components) return null;
  const stamp = `${new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d+Z$/, "Z")}`;
  const archiveDir = join(outDir, "releases", "archive", stamp);
  const files = [
    "manifest.json",
    "versions.json",
    "changelog.json",
    "mobile/stable.json",
    "mobile/beta.json",
  ];
  let copied = 0;
  for (const rel of files) {
    const src = join(outDir, rel);
    if (!existsSync(src) || !statSync(src).isFile()) continue;
    const dest = join(archiveDir, rel);
    mkdirSync(dirname(dest), { recursive: true });
    writeFileAtomic(dest, readFileSync(src));
    copied += 1;
  }
  if (copied === 0) return null;
  // Índice legível do arquivo (o conteúdo completo fica em releases/archive/<stamp>/).
  const indexDir = join(outDir, "releases", "archive");
  mkdirSync(indexDir, { recursive: true });
  const versionsIndex = readJson(join(indexDir, "index.json"), { snapshots: [] });
  const snapshots = Array.isArray(versionsIndex.snapshots) ? versionsIndex.snapshots : [];
  snapshots.push({
    snapshot: stamp,
    archived_at: new Date().toISOString(),
    components: Object.keys(currentManifest.components ?? {}),
    manifest_generated_at: currentManifest.generated_at ?? null,
  });
  writeJsonAtomic(join(indexDir, "index.json"), { schema_version: 1, snapshots });
  console.log(`[updates] snapshot do store anterior em releases/archive/${stamp}/`);
  return archiveDir;
}

const args = parseArgs(process.argv.slice(2));
const channel = String(args.channel ?? "stable").toLowerCase();
if (channel !== "stable" && channel !== "beta") fail("--channel deve ser stable ou beta");

const productVersion = readJson(PRODUCT_VERSION_FILE);
const mobileVersion = readJson(MOBILE_VERSION_FILE);
if (!productVersion || !mobileVersion) fail("version.json inválido");
if (productVersion.version !== mobileVersion.versionName) {
  fail(
    `version.json (${productVersion.version}) diverge de mobile/version.json (${mobileVersion.versionName})`,
  );
}
const signing = loadSigningKey(args);

const publicBaseUrl = String(
  args["public-base-url"] ??
    mobileVersion.publicBaseUrl ??
    "https://gasflow-server.shares.zrok.io",
).replace(/\/+$/, "");
if (!/^https:\/\/[^\s]+$/i.test(publicBaseUrl)) {
  fail("--public-base-url precisa ser uma URL HTTPS");
}

const outDir = resolveInputPath(args["out-dir"]) ?? join(REPO_ROOT, "updates");
const releaseDir = join(outDir, "releases", channel);
const version = productVersion.version;
const mobileName = `GasFlowDriver-${mobileVersion.versionName}.apk`;
const desktopName = `GasFlow-Desktop-Setup-${version}.exe`;

let mobileSource = findArtifact(args.mobile, releaseDir, mobileName);
let desktopSource = findArtifact(args.desktop, releaseDir, desktopName);

// Releases independentes por componente: permite publicar só Mobile (ex.:
// enquanto o instalador Desktop 1.4.2 não tem Authenticode) sem remover o
// Desktop já publicado do manifesto ativo.
if (args.flags.has("mobile-only")) desktopSource = null;
if (args.flags.has("desktop-only")) mobileSource = null;

if (!mobileSource && !desktopSource) {
  fail(
    "nenhum artefato encontrado — informe --mobile/--desktop ou publique em updates/releases/" +
      channel,
  );
}

const rolloutRaw = args.rollout === undefined ? 100 : Number(args.rollout);
const rolloutPercentage = Number.isFinite(rolloutRaw)
  ? Math.max(0, Math.min(100, Math.round(rolloutRaw)))
  : 100;
const statusRaw = String(args["status"] ?? "published").toLowerCase();
if (statusRaw !== "published" && statusRaw !== "draft") {
  fail("--status deve ser published ou draft");
}
const status = statusRaw;
const isPublished = status === "published";
const mandatory = args.flags.has("mandatory");
const allowDowngrade = args.flags.has("allow-downgrade");
const allowRepublish = args.flags.has("allow-republish");
const releaseDate = String(args["release-date"] ?? productVersion.releaseDate ?? todayUtc());
const publishedAt = new Date().toISOString();

const manifestPath = join(outDir, "manifest.json");
const versionsPath = join(outDir, "versions.json");
const changelogPath = join(outDir, "changelog.json");

const currentManifest = readJson(manifestPath, null) ?? {
  schema_version: 1,
  components: {},
};
const currentVersions = readJson(versionsPath, null) ?? {
  schema_version: 1,
  versions: [],
};
const currentChangelog = readJson(changelogPath, null) ?? {
  schema_version: 1,
  entries: {},
};

if (!currentManifest.components || typeof currentManifest.components !== "object") {
  currentManifest.components = {};
}
if (!Array.isArray(currentVersions.versions)) currentVersions.versions = [];
if (!currentChangelog.entries || typeof currentChangelog.entries !== "object") {
  currentChangelog.entries = {};
}

function publishArtifact(sourcePath, destName) {
  mkdirSync(releaseDir, { recursive: true });
  const destPath = join(releaseDir, destName);
  const sourceResolved = resolve(sourcePath);
  const destResolved = resolve(destPath);
  const sourceDigest = sha256File(sourceResolved);
  if (existsSync(destResolved)) {
    const existing = sha256File(destResolved);
    if (existing.sha256 !== sourceDigest.sha256) {
      fail(
        `artefato já publicado difere dos bytes atuais: ${destResolved} ` +
          `(existente ${existing.sha256.slice(0, 12)}…, novo ${sourceDigest.sha256.slice(0, 12)}…). ` +
          "Versões publicadas são imutáveis; incremente a versão.",
      );
    }
    return { path: destResolved, digest: existing };
  }
  if (sourceResolved === destResolved) {
    return { path: destResolved, digest: sourceDigest };
  }
  const temp = `${destPath}.${process.pid}.${Date.now()}.tmp`;
  try {
    copyFileSync(sourceResolved, temp);
    renameSync(temp, destPath);
  } finally {
    if (existsSync(temp)) {
      try {
        unlinkSync(temp);
      } catch {
        /* melhor esforço */
      }
    }
  }
  const copied = sha256File(destPath);
  if (copied.sha256 !== sourceDigest.sha256 || copied.size !== sourceDigest.size) {
    fail(`cópia do artefato corrompeu: ${destPath}`);
  }
  return { path: destPath, digest: copied };
}

function guardPublishedRelease(previous, next) {
  if (!previous || !previous.version) return;
  if (next.mobile) {
    const prevCode = Number(previous.version_code);
    if (Number.isFinite(prevCode)) {
      if (next.versionCode < prevCode && !allowDowngrade) {
        fail(
          `versionCode ${next.versionCode} < publicado ${prevCode}; downgrade bloqueado (use --allow-downgrade somente para rollback deliberado)`,
        );
      }
      if (
        next.versionCode === prevCode &&
        previous.sha256 &&
        previous.sha256 !== next.sha256 &&
        !allowRepublish
      ) {
        fail(
          `versionCode ${next.versionCode} já publicado com outro APK; incremente versionCode (ou use --allow-republish)`,
        );
      }
      return;
    }
  }
  const cmp = compareSemver(next.version, previous.version);
  if (cmp === null) return;
  if (cmp < 0 && !allowDowngrade) {
    fail(
      `versão ${next.version} < publicada ${previous.version}; downgrade bloqueado (use --allow-downgrade somente para rollback deliberado)`,
    );
  }
  if (
    cmp === 0 &&
    previous.sha256 &&
    previous.sha256 !== next.sha256 &&
    !allowRepublish
  ) {
    fail(
      `versão ${next.version} já publicada com outro artefato; incremente a versão (ou use --allow-republish)`,
    );
  }
}

let mobileManifest = null;
let mobileEntry = null;
let desktopEntry = null;

if (desktopSource) {
  const published = publishArtifact(desktopSource, desktopName);
  const inspected = signing
    ? inspectArtifact(published.path, signing.privateKey)
    : { ...published.digest, signature: null };
  if (inspected.sha256 !== published.digest.sha256) {
    fail("hash do instalador Desktop mudou entre a cópia e a inspeção");
  }
  if (signing && !verifyFileSignature(published.path, inspected.signature, signing.publicKey)) {
    fail("assinatura do instalador Desktop não verificou com a chave pública");
  }
  const previous = currentManifest.components?.desktop?.[channel];
  guardPublishedRelease(previous, {
    mobile: false,
    version,
    sha256: inspected.sha256,
  });
  const notes = readNotes(args, "desktop", version, previous);
  const url = `${publicBaseUrl}/updates/releases/${channel}/${desktopName}`;
  desktopEntry = {
    component: "desktop",
    channel,
    version,
    build_id: `${version}+${Date.now().toString(36)}`,
    release_date: releaseDate,
    published_at: publishedAt,
    status,
    mandatory,
    minimum_supported_version: productVersion.compatibility?.desktop_min,
    platforms: ["win32"],
    sha256: inspected.sha256,
    size_bytes: inspected.size,
    url,
    notes,
    rollout: { percentage: rolloutPercentage },
  };
  if (signing) {
    desktopEntry.signature = {
      alg: MANIFEST_SIGNATURE_ALG,
      key_id: signing.keyId,
      signature: inspected.signature,
    };
  }
  writeFileAtomic(
    join(releaseDir, `${desktopName}.sha256`),
    `${inspected.sha256} *${desktopName}\n`,
  );
  if (isPublished) {
    currentManifest.components.desktop = {
      ...(currentManifest.components.desktop ?? {}),
      [channel]: desktopEntry,
    };
  }
  currentVersions.versions = upsertVersion(currentVersions.versions, desktopEntry);
  currentChangelog.entries[`desktop:${channel}:${version}`] = {
    component: "desktop",
    channel,
    version,
    release_date: releaseDate,
    notes,
  };
  console.log(
    `[updates] desktop ${version} (${channel}${isPublished ? "" : ", draft"}) -> ${desktopName} ` +
      `(${inspected.size} bytes, sha256 ${inspected.sha256.slice(0, 12)}…` +
      `${signing ? ", assinado" : ""})`,
  );
}

if (mobileSource) {
  const published = publishArtifact(mobileSource, mobileName);
  const digest = published.digest;
  const previous = currentManifest.components?.mobile?.[channel];
  guardPublishedRelease(previous, {
    mobile: true,
    version: mobileVersion.versionName,
    versionCode: Number(mobileVersion.versionCode),
    sha256: digest.sha256,
  });
  const notes = readNotes(args, "mobile", mobileVersion.versionName, previous);
  const url = `${publicBaseUrl}/updates/releases/${channel}/${mobileName}`;
  mobileEntry = {
    component: "mobile",
    channel,
    version: mobileVersion.versionName,
    version_code: mobileVersion.versionCode,
    build_id: `${mobileVersion.versionName}+${mobileVersion.versionCode}`,
    release_date: releaseDate,
    published_at: publishedAt,
    status,
    mandatory,
    minimum_supported_version: mobileVersion.minimumSupportedVersionName,
    minimum_supported_version_code: mobileVersion.minimumSupportedVersionCode,
    minimum_supported_android: mobileVersion.minimumSupportedAndroid,
    runtime_version: mobileVersion.runtimeVersion,
    sha256: digest.sha256,
    size_bytes: digest.size,
    url,
    notes,
    rollout: { percentage: rolloutPercentage },
  };
  const unsignedManifest = {
    schema_version: 1,
    application_id: "com.gasflowdriver",
    channel,
    version_name: mobileVersion.versionName,
    version_code: mobileVersion.versionCode,
    minimum_supported_version_code: mobileVersion.minimumSupportedVersionCode,
    runtime_version: mobileVersion.runtimeVersion,
    apk_url: url,
    apk_sha256: digest.sha256,
    apk_size_bytes: digest.size,
    release_date: releaseDate,
    changelog: notes.length > 0 ? notes : [`Atualização ${mobileVersion.versionName} do GasFlow Entregador.`],
    mandatory,
    minimum_supported_android: mobileVersion.minimumSupportedAndroid,
  };
  if (signing) {
    const payload = canonicalManifestPayload(unsignedManifest);
    const signatureRaw = createSign("sha256");
    signatureRaw.update(payload, "utf8");
    const signature = signatureRaw
      .sign({ key: signing.privateKey, dsaEncoding: "der" })
      .toString("base64");
    if (
      !cryptoVerify(
        "sha256",
        Buffer.from(payload, "utf8"),
        { key: signing.publicKey, dsaEncoding: "der" },
        Buffer.from(signature, "base64"),
      )
    ) {
      fail("assinatura do manifesto mobile não verificou com a chave pública");
    }
    mobileManifest = {
      ...unsignedManifest,
      manifest_signature: {
        alg: MANIFEST_SIGNATURE_ALG,
        key_id: signing.keyId,
        signature,
      },
    };
  } else {
    mobileManifest = unsignedManifest;
  }
  writeFileAtomic(
    join(releaseDir, `${mobileName}.sha256`),
    `${digest.sha256} *${mobileName}\n`,
  );
  if (isPublished) {
    currentManifest.components.mobile = {
      ...(currentManifest.components.mobile ?? {}),
      [channel]: mobileEntry,
    };
  }
  currentVersions.versions = upsertVersion(currentVersions.versions, mobileEntry);
  currentChangelog.entries[`mobile:${channel}:${mobileVersion.versionName}`] = {
    component: "mobile",
    channel,
    version: mobileVersion.versionName,
    version_code: mobileVersion.versionCode,
    release_date: releaseDate,
    notes,
  };
  console.log(
    `[updates] mobile ${mobileVersion.versionName} (${channel}${isPublished ? "" : ", draft"}) -> ${mobileName} ` +
      `(${digest.size} bytes, sha256 ${digest.sha256.slice(0, 12)}…` +
      `${signing ? ", manifesto assinado" : ", SEM assinatura"})`,
  );

  if (isPublished && channel === "stable" && !args.flags.has("no-mirrors")) {
    // Espelhos do contrato legado `/api/v1/mobile/version` — mesma versão,
    // mesma URL própria (nunca mais GitHub Releases) e mesma integridade.
    // Beta não sobrescreve o espelho estável servido pelo endpoint legado.
    const previousMirror = readJson(ROOT_MIRROR) ?? readJson(BACKEND_MIRROR);
    const mirrorOptions = {
      apk: { sha256: digest.sha256, size: digest.size },
      downloadUrl: url,
      changelog: notes.join(" "),
      releaseDate,
    };
    writeFileAtomic(
      ROOT_MIRROR,
      renderMirror(mobileVersion, previousMirror, {
        ...mirrorOptions,
        applicationId: false,
      }),
    );
    writeFileAtomic(
      BACKEND_MIRROR,
      renderMirror(mobileVersion, previousMirror, {
        ...mirrorOptions,
        applicationId: true,
      }),
    );
  }
}

currentManifest.schema_version = 1;
currentManifest.generated_at = publishedAt;
currentManifest.public_base_url = publicBaseUrl;
if (signing) {
  currentManifest.signing = {
    alg: MANIFEST_SIGNATURE_ALG,
    key_id: signing.keyId,
  };
}
currentVersions.schema_version = 1;
currentVersions.updated_at = publishedAt;
currentChangelog.schema_version = 1;
currentChangelog.updated_at = publishedAt;

// Snapshot dos manifestos anteriores ANTES de trocar qualquer um deles.
archiveCurrentStore(outDir, readJson(manifestPath, null));

// Ordem de publicação: histórico/notas primeiro, manifesto mobile e, por
// último, manifest.json (o ponteiro que os clientes/backend consultam).
writeJsonAtomic(versionsPath, currentVersions);
writeJsonAtomic(changelogPath, currentChangelog);
if (isPublished && mobileManifest) {
  writeJsonAtomic(join(outDir, "mobile", `${channel}.json`), mobileManifest);
}
if (isPublished) {
  writeJsonAtomic(manifestPath, currentManifest);
} else {
  console.log("[updates] status=draft: manifesto ativo e mobile/*.json preservados");
}

// Espelho embutido na imagem do backend (contexto de build ./backend).
const shippedRoot = resolveInputPath(args["shipped-dir"]) ?? BACKEND_STORE;
writeJsonAtomic(join(shippedRoot, "versions.json"), currentVersions);
writeJsonAtomic(join(shippedRoot, "changelog.json"), currentChangelog);
if (isPublished && mobileManifest) {
  writeJsonAtomic(join(shippedRoot, "mobile", `${channel}.json`), mobileManifest);
}
if (isPublished) {
  writeJsonAtomic(join(shippedRoot, "manifest.json"), currentManifest);
}

if (!args.flags.has("no-copy-artifacts")) {
  // O espelho não leva binários: o nginx/backend serve `updates/` do volume.
  console.log(`[updates] store atualizado em ${outDir} (espelho em ${shippedRoot})`);
  if (!signing) {
    console.warn(
      "[updates] AVISO: store gerado SEM assinatura de manifesto/binário — " +
        "use --sign-key/--key-id (ou GASFLOW_MANIFEST_SIGNING_KEY/KEY_ID) antes de publicar em produção",
    );
  }
}
