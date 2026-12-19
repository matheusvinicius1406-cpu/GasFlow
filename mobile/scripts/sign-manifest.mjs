#!/usr/bin/env node
/**
 * Assina o manifesto OTA com a chave privada do dono (ECDSA P-256/SHA-256).
 *
 * A chave privada NUNCA entra no repositório nem no APK: ela vive fora do
 * repo (ex.: gerenciador de senhas / arquivo cifrado) e só é lida aqui, na
 * máquina de quem publica a release. O app verifica com a chave pública
 * embutida em `src/logic/manifestSignature.ts`.
 *
 * Gerar o par (UMA vez, fora do repo):
 *   node scripts/sign-manifest.mjs --generate-keypair ~/gasflow-ota-keys
 *   → grava ota-signing-private.pem (0600) e ota-signing-public.spki.b64
 *   → cole o conteúdo do .b64 em OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64 e
 *     defina OTA_MANIFEST_KEY_ID (ex.: "ota-2026-1"), depois gere um
 *     release do app com essa constante ANTES de publicar manifesto
 *     assinado (app antigo sem a chave recusa manifesto assinado).
 *
 * Assinar um manifesto já gerado:
 *   node scripts/sign-manifest.mjs dist/mobile/stable.json \
 *     --key ~/gasflow-ota-keys/ota-signing-private.pem --key-id ota-2026-1
 *   (reescreve o arquivo com `manifest_signature`; --out grava em outro)
 *
 * O payload assinado é `canonicalManifestPayload` importado do app — o
 * mesmo código que o app usa para verificar, sem chance de divergência.
 */

import { generateKeyPairSync, sign, createPrivateKey } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

import { parseUpdateManifest } from "../src/logic/updateManifest.ts";
import {
  canonicalManifestPayload,
  MANIFEST_SIGNATURE_ALG,
} from "../src/logic/manifestSignature.ts";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = resolve(join(MOBILE_ROOT, ".."));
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


function fail(message) {
  console.error(`[sign-manifest] ${message}`);
  process.exit(1);
}

function parseArgs(argv) {
  const args = { positional: [] };
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token.startsWith("--")) {
      const key = token.slice(2);
      const next = argv[i + 1];
      if (next === undefined || next.startsWith("--")) args[key] = true;
      else {
        args[key] = next;
        i += 1;
      }
    } else args.positional.push(token);
  }
  return args;
}

const args = parseArgs(process.argv.slice(2));

if (args["generate-keypair"]) {
  const dirArg = typeof args["generate-keypair"] === "string" ? args["generate-keypair"] : null;
  if (!dirArg) fail("uso: --generate-keypair <diretório FORA do repositório>");
  const dir = resolve(dirArg.replace(/^~(?=\/)/, process.env.HOME ?? "~"));
  // Chave privada dentro do repo é o erro que este script existe para evitar.
  if (isInsideDir(REPO_ROOT, dir)) {
    fail(`recusando gerar chave privada dentro do repositório (${dir}). Escolha um diretório fora dele.`);
  }
  mkdirSync(dir, { recursive: true });
  const privatePath = join(dir, "ota-signing-private.pem");
  const publicPath = join(dir, "ota-signing-public.spki.b64");
  if (existsSync(privatePath)) fail(`já existe ${privatePath} — não sobrescrevo chave de assinatura.`);
  const { privateKey, publicKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
  writeFileSync(privatePath, privateKey.export({ type: "pkcs8", format: "pem" }), { mode: 0o600 });
  chmodSync(privatePath, 0o600);
  const spkiB64 = publicKey.export({ type: "spki", format: "der" }).toString("base64");
  writeFileSync(publicPath, `${spkiB64}\n`, "utf8");
  console.log(`[sign-manifest] chave privada: ${privatePath} (0600 — faça backup cifrado, nunca commite)`);
  console.log(`[sign-manifest] chave pública SPKI base64: ${publicPath}`);
  console.log("[sign-manifest] próximo passo: colar a pública em OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64");
  console.log("                (src/logic/manifestSignature.ts) + OTA_MANIFEST_KEY_ID e gerar release.");
  process.exit(0);
}

const manifestPath = args.positional[0];
if (!manifestPath) fail("uso: sign-manifest.mjs <manifest.json> --key <private.pem> --key-id <id> [--out <arquivo>]");
if (!args.key || typeof args.key !== "string") fail("--key <caminho da chave privada PEM> é obrigatório");
if (!args["key-id"] || typeof args["key-id"] !== "string") fail("--key-id <identificador da chave> é obrigatório");

const keyPath = resolve(String(args.key).replace(/^~(?=\/)/, process.env.HOME ?? "~"));
if (isInsideDir(REPO_ROOT, keyPath)) {
  fail("a chave privada está dentro do repositório — mova-a para fora antes de assinar.");
}

let raw;
try {
  raw = JSON.parse(readFileSync(manifestPath, "utf8"));
} catch (error) {
  fail(`manifesto ilegível: ${error.message}`);
}
const parsed = parseUpdateManifest(raw);
if (!parsed.ok || !parsed.manifest) fail(`manifesto inválido: ${parsed.errors.join(", ")}`);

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
  fail("a chave precisa ser EC P-256 (prime256v1) — outra curva não verifica sob o alg declarado");
}
if (args["key-id"].length > 64) fail("--key-id deve ter no máximo 64 caracteres (o app recusa maior)");

const payload = canonicalManifestPayload(parsed.manifest);
const signature = sign("sha256", Buffer.from(payload, "utf8"), {
  key: privateKey,
  dsaEncoding: "der",
}).toString("base64");

const signed = {
  ...parsed.manifest,
  manifest_signature: {
    alg: MANIFEST_SIGNATURE_ALG,
    key_id: args["key-id"],
    signature,
  },
};
const outPath = typeof args.out === "string" ? args.out : manifestPath;
const absoluteOut = isAbsolute(outPath) ? outPath : join(process.cwd(), outPath);
writeFileSync(absoluteOut, `${JSON.stringify(signed, null, 2)}\n`, "utf8");
console.log(
  `[sign-manifest] ${outPath} assinado — ${signed.version_name} (${signed.version_code}), key_id ${args["key-id"]}`,
);
