#!/usr/bin/env node
/**
 * Gera o manifesto de atualização (`stable.json` / `beta.json`) a partir do
 * APK já compilado + `mobile/version.json`.
 *
 * O manifesto só é escrito depois de passar pelo MESMO validador que o app usa
 * em runtime (`parseUpdateManifest`), então é impossível publicar um manifesto
 * que o app rejeitaria.
 *
 * Uso:
 *   node scripts/generate-manifest.mjs \
 *     --apk android/app/build/outputs/apk/release/app-release.apk \
 *     --apk-url https://gasflow-server.example/updates/releases/stable/GasFlowDriver-1.2.2.apk \
 *     --changelog-file release-notes/1.2.2.md \
 *     --out dist/mobile/stable.json
 *
 * Sem `--apk-url`, a URL é derivada de `publicBaseUrl` do version.json +
 * `/updates/releases/{channel}/GasFlowDriver-{versionName}.apk`.
 *
 * Opcionais: --release-date YYYY-MM-DD, --mandatory, --out -
 *
 * `--mirror <arquivo>` (repetivel) grava tambem o espelho do contrato com o
 * SHA-256/tamanho do APK desta run. E o arquivo que o endpoint
 * `/api/v1/mobile/version` serve — sem ele o endpoint descreve a versao, mas
 * nao consegue entregar a integridade do APK.
 */

import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, realpathSync, statSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { parseUpdateManifest, UPDATER_APPLICATION_ID } from "../src/logic/updateManifest.ts";
import { canonicalManifestPayload, MANIFEST_SIGNATURE_ALG } from "../src/logic/manifestSignature.ts";
import { createPrivateKey, sign } from "node:crypto";
import { renderMirror } from "./updateContract.mjs";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const VERSION_FILE = join(MOBILE_ROOT, "version.json");

function fail(message) {
  console.error(`[manifest] ${message}`);
  process.exit(1);
}

/**
 * `candidate` está dentro de `root`? Compara caminhos resolvidos via
 * `relative` (separador da plataforma — prefixo com "/" quebra no Windows)
 * e, quando o caminho existe, o realpath (symlink de fora apontando para
 * dentro do repo não contorna a recusa da chave privada).
 */
function isInsideDir(root, candidate) {
  const real = (p) => { try { return realpathSync(p); } catch { return resolve(p); } };
  const rel = relative(real(root), real(candidate));
  return rel === "" || (!rel.startsWith(`..${sep}`) && rel !== ".." && !isAbsolute(rel));
}

function parseArgs(argv) {
  const args = { positional: [], flags: new Set() };
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith("--")) {
      args.positional.push(token);
      continue;
    }
    const key = token.slice(2);
    const next = argv[index + 1];
    if (next === undefined || next.startsWith("--")) {
      args.flags.add(key);
      continue;
    }
    args[key] = next;
    if (key === "mirror") {
      args.mirrors = [...(args.mirrors ?? []), next];
    }
    index += 1;
  }
  return args;
}

function readJsonOrNull(path) {
  if (!path) return null;
  try {
    const parsed = JSON.parse(readFileSync(path, "utf8"));
    return typeof parsed === "object" && parsed !== null ? parsed : null;
  } catch {
    return null;
  }
}

function todayUtc() {
  return new Date().toISOString().slice(0, 10);
}

function readChangelog(args, versionName) {
  if (args["changelog-file"]) {
    const path = isAbsolute(args["changelog-file"])
      ? args["changelog-file"]
      : join(MOBILE_ROOT, args["changelog-file"]);
    if (!existsSync(path)) fail(`changelog não encontrado: ${path}`);
    const lines = readFileSync(path, "utf8")
      .split(/\r?\n/)
      .map((line) => line.replace(/^[-*#\s]+/, "").trim())
      .filter((line) => line.length > 0);
    if (lines.length === 0) fail("changelog vazio");
    return lines.slice(0, 20);
  }
  if (args.changelog) return [args.changelog];
  return [`Atualização ${versionName} do GasFlow Entregador.`];
}

const args = parseArgs(process.argv.slice(2));
if (!args.apk) fail("--apk <caminho do APK> é obrigatório");

const apkPath = args.apk;
if (!existsSync(apkPath)) fail(`APK não encontrado: ${apkPath}`);
if (!statSync(apkPath).isFile()) fail(`APK inválido: ${apkPath}`);

let version;
try {
  version = JSON.parse(readFileSync(VERSION_FILE, "utf8"));
} catch (error) {
  fail(`não foi possível ler version.json: ${error.message}`);
}

const publicBaseUrl = String(
  process.env.GASFLOW_PUBLIC_BASE_URL ?? version.publicBaseUrl ?? "",
).replace(/\/+$/, "");
const apkUrl =
  args["apk-url"] ??
  (publicBaseUrl
    ? `${publicBaseUrl}/updates/releases/${version.releaseChannel}/GasFlowDriver-${version.versionName}.apk`
    : "");
if (!apkUrl) fail("--apk-url <URL https do APK> é obrigatório (ou defina publicBaseUrl no version.json)");

const apkBuffer = readFileSync(apkPath);
const manifest = {
  schema_version: 1,
  application_id: UPDATER_APPLICATION_ID,
  channel: version.releaseChannel,
  version_name: version.versionName,
  version_code: version.versionCode,
  minimum_supported_version_code: version.minimumSupportedVersionCode,
  runtime_version: version.runtimeVersion,
  apk_url: apkUrl,
  apk_sha256: createHash("sha256").update(apkBuffer).digest("hex"),
  apk_size_bytes: apkBuffer.length,
  release_date: args["release-date"] ?? todayUtc(),
  changelog: readChangelog(args, version.versionName),
  mandatory: args.flags.has("mandatory"),
  minimum_supported_android: version.minimumSupportedAndroid,
};

const validation = parseUpdateManifest(manifest);
if (!validation.ok || !validation.manifest) {
  fail(`manifesto gerado é inválido:\n  ${validation.errors.join("\n  ")}`);
}

// Espelhos do contrato: mesma versão do manifesto, com a integridade do APK
// desta run — é o arquivo que o backend serve em `/api/v1/mobile/version`.
const apkMeta = {
  sha256: validation.manifest.apk_sha256,
  size: validation.manifest.apk_size_bytes,
};
for (const mirrorPath of args.mirrors ?? []) {
  const mirrorAbsolute = isAbsolute(mirrorPath) ? mirrorPath : join(MOBILE_ROOT, mirrorPath);
  const previous =
    readJsonOrNull(mirrorAbsolute) ?? readJsonOrNull(join(MOBILE_ROOT, "..", "mobile_version.json"));
  mkdirSync(dirname(mirrorAbsolute), { recursive: true });
  writeFileSync(
    mirrorAbsolute,
    renderMirror(version, previous, {
      applicationId: resolve(mirrorAbsolute) !== join(MOBILE_ROOT, "..", "mobile_version.json"),
      apk: apkMeta,
      downloadUrl: apkUrl,
      changelog: readChangelog(args, version.versionName).join(" "),
      releaseDate: validation.manifest.release_date,
    }),
    "utf8",
  );
  console.log(`[manifest] espelho atualizado — ${mirrorPath}`);
}

// Assinatura opcional (Onda 2): --sign-key <private.pem fora do repo>
// --key-id <id>. Sem isso o manifesto sai legado (sem assinatura), como hoje.
let finalManifest = validation.manifest;
if (args["sign-key"]) {
  if (!args["key-id"]) fail("--sign-key exige --key-id <identificador da chave>");
  if (String(args["key-id"]).length > 64) fail("--key-id deve ter no máximo 64 caracteres");
  const keyPath = resolve(String(args["sign-key"]).replace(/^~(?=\/)/, process.env.HOME ?? "~"));
  const repoRoot = resolve(join(MOBILE_ROOT, ".."));
  if (isInsideDir(repoRoot, keyPath)) {
    fail("a chave privada está dentro do repositório — mova-a para fora antes de assinar.");
  }
  let privateKey;
  try {
    privateKey = createPrivateKey(readFileSync(keyPath, "utf8"));
  } catch (error) {
    fail(`chave privada ilegível: ${error.message}`);
  }
  if (
    privateKey.asymmetricKeyType !== "ec" ||
    privateKey.asymmetricKeyDetails?.namedCurve !== "prime256v1"
  ) {
    fail("a chave de assinatura precisa ser EC P-256 (prime256v1)");
  }
  const signature = sign(
    "sha256",
    Buffer.from(canonicalManifestPayload(finalManifest), "utf8"),
    { key: privateKey, dsaEncoding: "der" },
  ).toString("base64");
  finalManifest = {
    ...finalManifest,
    manifest_signature: { alg: MANIFEST_SIGNATURE_ALG, key_id: args["key-id"], signature },
  };
}

const output = `${JSON.stringify(finalManifest, null, 2)}\n`;
if (args.out && args.out !== "-") {
  const outPath = isAbsolute(args.out) ? args.out : join(MOBILE_ROOT, args.out);
  mkdirSync(dirname(outPath), { recursive: true });
  writeFileSync(outPath, output, "utf8");
  console.log(
    `[manifest] ${args.out} — ${manifest.version_name} (${manifest.version_code}), ` +
      `${manifest.apk_size_bytes} bytes, sha256 ${manifest.apk_sha256.slice(0, 12)}…`,
  );
} else {
  process.stdout.write(output);
}
