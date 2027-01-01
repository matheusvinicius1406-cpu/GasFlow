#!/usr/bin/env node
/**
 * Publica um store de atualizações gerado pelo `generate-updates-store.mjs`
 * no destino final (diretório local ou servidor via SSH/rsync) de forma
 * atômica e mesclável entre releases de componentes diferentes.
 *
 * Por que existe: os workflows de Desktop (`v*`) e Mobile (`mobile-v*`) rodam
 * em paralelo e cada um gera um store contendo o seu componente novo + o
 * estado antigo do outro. Um `rsync` direto de `updates/` sobrescreveria o
 * release mais novo do outro componente e trocaria manifestos antes de os
 * binários estarem íntegros no servidor.
 *
 * Garantias:
 * 1. lock exclusivo no destino (`mkdir .publish.lock`, com timeout/stale);
 * 2. valida assinatura/chave dos pacotes e manifestos de origem antes de
 *    qualquer escrita (fail-closed; chave pública em trusted-keys.json);
 * 3. faz merge por componente/canal com o manifesto atualmente publicado,
 *    bloqueando downgrade/republicação divergente;
 * 4. copia cada binário para um nome temporário no MESMO diretório destino,
 *    confere SHA-256/tamanho remotos e só então faz `rename` para o nome
 *    final — tudo ANTES de tocar em qualquer manifesto;
 * 5. arquiva os manifestos anteriores em `releases/archive/<stamp>/`;
 * 6. grava `versions.json`/`changelog.json`, depois `mobile/{canal}.json` e,
 *    por último, `manifest.json` (o ponteiro consultado por clientes/backend).
 * 7. escreve sempre em arquivo temporário + rename atômico no mesmo FS.
 *
 * Uso local:
 *   node scripts/updates/publish-store.mjs --source updates --target-dir <dir>
 * Uso remoto:
 *   node scripts/updates/publish-store.mjs --source updates \
 *     --ssh-target user@host --remote-dir /srv/gasflow/updates \
 *     [--port 22] [--identity ~/.ssh/id_ed25519]
 * Opcionais: --allow-downgrade, --allow-republish, --allow-base-url-change,
 * --lock-timeout <segundos> (padrão 600), --skip-signature-verification.
 */

import {
  closeSync,
  copyFileSync,
  createReadStream,
  existsSync,
  mkdirSync,
  openSync,
  readFileSync,
  readdirSync,
  readSync,
  renameSync,
  rmSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { createHash, createPublicKey, createVerify, verify as cryptoVerify } from "node:crypto";
import { spawnSync } from "node:child_process";
import { basename, dirname, isAbsolute, join, posix, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import {
  canonicalManifestPayload,
  MANIFEST_SIGNATURE_ALG,
} from "../../mobile/src/logic/manifestSignature.ts";

const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const TRUSTED_KEYS_FILE = join(REPO_ROOT, "scripts", "updates", "trusted-keys.json");

function fail(message) {
  throw new Error(message);
}

function sleep(ms) {
  return new Promise((resolvePromise) => setTimeout(resolvePromise, ms));
}

function shq(value) {
  return `'${String(value).replace(/'/g, `'\\''`)}'`;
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

function readJsonFile(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch {
    return null;
  }
}

function parseSemver(value) {
  if (typeof value !== "string") return null;
  let text = value.trim();
  if (text.startsWith("v") || text.startsWith("V")) text = text.slice(1);
  const core = text.split("-", 1)[0].split("+", 1)[0];
  const parts = core.split(".");
  if (parts.length < 1 || parts.length > 4 || parts.some((part) => !/^\d+$/.test(part))) return null;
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

function sha256File(path) {
  const hash = createHash("sha256");
  const buffer = Buffer.allocUnsafe(1024 * 1024);
  const fd = openSync(path, "r");
  let size = 0;
  try {
    for (;;) {
      const read = readSync(fd, buffer, 0, buffer.length, null);
      if (read <= 0) break;
      size += read;
      hash.update(buffer.subarray(0, read));
    }
  } finally {
    closeSync(fd);
  }
  return { sha256: hash.digest("hex"), size };
}

function safeRel(rel) {
  if (typeof rel !== "string" || rel.length === 0) fail("caminho relativo vazio");
  if (rel.includes("\\")) fail(`caminho inválido (barra invertida): ${rel}`);
  if (rel.startsWith("/") || /^[A-Za-z]:/.test(rel)) fail(`caminho absoluto não permitido: ${rel}`);
  const parts = rel.split("/");
  if (parts.some((part) => part === "" || part === "." || part === "..")) {
    fail(`path traversal bloqueado: ${rel}`);
  }
  return rel;
}

function safeUrlBasename(rawUrl) {
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    fail(`URL inválida no manifesto: ${rawUrl}`);
  }
  if (parsed.protocol !== "https:") fail(`URL de pacote precisa ser HTTPS: ${rawUrl}`);
  const name = basename(decodeURIComponent(parsed.pathname));
  if (!name || name === "." || name === ".." || name.includes("\\")) {
    fail(`nome de arquivo inválido na URL: ${rawUrl}`);
  }
  return name;
}

function writeLocalAtomic(dest, data) {
  mkdirSync(dirname(dest), { recursive: true });
  const tmp = `${dest}.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}.tmp`;
  try {
    writeFileSync(tmp, data);
    renameSync(tmp, dest);
  } finally {
    if (existsSync(tmp)) {
      try {
        unlinkSync(tmp);
      } catch {
        /* melhor esforço */
      }
    }
  }
}

class LocalTarget {
  constructor(root) {
    this.root = resolve(root);
    this.label = this.root;
  }

  safe(rel) {
    safeRel(rel);
    const full = resolve(this.root, rel);
    const diff = relative(this.root, full);
    if (diff.startsWith("..") || isAbsolute(diff)) fail(`path traversal bloqueado: ${rel}`);
    return full;
  }

  async init() {
    mkdirSync(this.root, { recursive: true });
  }

  async exists(rel) {
    return existsSync(this.safe(rel));
  }

  async read(rel) {
    try {
      return readFileSync(this.safe(rel));
    } catch {
      return null;
    }
  }

  async writeAtomic(rel, data) {
    writeLocalAtomic(this.safe(rel), data);
  }

  async copyPlain(localPath, rel) {
    const dest = this.safe(rel);
    if (resolve(localPath) === dest) return;
    mkdirSync(dirname(dest), { recursive: true });
    const tmp = `${dest}.incoming.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}`;
    try {
      copyFileSync(localPath, tmp);
      renameSync(tmp, dest);
    } finally {
      if (existsSync(tmp)) {
        try {
          unlinkSync(tmp);
        } catch {
          /* melhor esforço */
        }
      }
    }
  }

  async copyArtifact(localPath, rel, expected) {
    const dest = this.safe(rel);
    if (resolve(localPath) === dest) {
      const actual = sha256File(dest);
      if (actual.sha256 !== expected.sha256 || actual.size !== expected.size) {
        fail(`artefato de origem diverge do manifesto: ${rel}`);
      }
      return;
    }
    mkdirSync(dirname(dest), { recursive: true });
    const tmp = `${dest}.incoming.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}`;
    try {
      copyFileSync(localPath, tmp);
      const actual = sha256File(tmp);
      if (actual.sha256 !== expected.sha256 || actual.size !== expected.size) {
        fail(
          `artefato copiado corrompeu: ${rel} (sha256 ${actual.sha256} != ${expected.sha256})`,
        );
      }
      renameSync(tmp, dest);
    } finally {
      if (existsSync(tmp)) {
        try {
          unlinkSync(tmp);
        } catch {
          /* melhor esforço */
        }
      }
    }
  }

  async fileDigest(rel) {
    const full = this.safe(rel);
    const actual = sha256File(full);
    return actual;
  }

  async verifyFile(rel, expected) {
    const actual = await this.fileDigest(rel);
    if (actual.sha256 !== expected.sha256 || actual.size !== expected.size) {
      fail(
        `verificação de integridade falhou em ${rel}: ` +
          `sha256 ${actual.sha256} (${actual.size} bytes) != ${expected.sha256} (${expected.size} bytes)`,
      );
    }
  }

  async acquireLock(timeoutMs) {
    mkdirSync(this.root, { recursive: true });
    const lockDir = this.safe(".publish.lock");
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      try {
        mkdirSync(lockDir);
        writeFileSync(join(lockDir, "owner"), `${process.pid} ${new Date().toISOString()}\n`);
        return;
      } catch (error) {
        if (error?.code !== "EEXIST") throw error;
        try {
          const stat = statSync(lockDir);
          if (Date.now() - stat.mtimeMs > 15 * 60 * 1000) {
            rmSync(lockDir, { recursive: true, force: true });
            continue;
          }
        } catch {
          continue;
        }
        if (Date.now() > deadline) fail("timeout aguardando lock de publicação (.publish.lock)");
        await sleep(2000);
      }
    }
  }

  async releaseLock() {
    try {
      rmSync(this.safe(".publish.lock"), { recursive: true, force: true });
    } catch {
      /* melhor esforço */
    }
  }
}

class SshTarget {
  constructor({ target, remoteDir, port = 22, identity = "" }) {
    this.target = target;
    this.dir = remoteDir.replace(/\/+$/, "");
    this.port = Number(port) || 22;
    this.identity = identity ? resolve(identity.replace(/^~(?=\/)/, process.env.HOME ?? "~")) : "";
    this.label = `${target}:${this.dir}`;
    this.sshArgs = [
      "-o",
      "BatchMode=yes",
      "-o",
      "StrictHostKeyChecking=yes",
      "-o",
      "ConnectTimeout=15",
      ...(this.identity ? ["-i", this.identity] : []),
      "-p",
      String(this.port),
      this.target,
    ];
  }

  remote(rel) {
    safeRel(rel);
    return posix.join(this.dir, rel);
  }

  run(command, { input = undefined, allowFail = false } = {}) {
    const result = spawnSync("ssh", [...this.sshArgs, command], {
      input,
      maxBuffer: 512 * 1024 * 1024,
    });
    if (result.error) fail(`ssh falhou: ${result.error.message}`);
    if (result.status !== 0 && !allowFail) {
      const stderr = result.stderr ? result.stderr.toString("utf8").trim() : "";
      fail(`ssh (${this.target}) comando falhou (${result.status}): ${stderr || command}`);
    }
    return result;
  }

  async init() {
    this.run(`mkdir -p -- ${shq(this.dir)}`);
  }

  async exists(rel) {
    return this.run(`test -e -- ${shq(this.remote(rel))}`, { allowFail: true }).status === 0;
  }

  async read(rel) {
    const result = this.run(`cat -- ${shq(this.remote(rel))}`, { allowFail: true });
    if (result.status !== 0) return null;
    return Buffer.from(result.stdout);
  }

  async writeAtomic(rel, data) {
    const dest = this.remote(rel);
    const tmp = `${dest}.tmp.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}`;
    const command =
      `set -e; mkdir -p -- ${shq(posix.dirname(dest))}; ` +
      `cat > ${shq(tmp)}; mv -f -- ${shq(tmp)} ${shq(dest)}`;
    this.run(command, { input: data });
  }

  rsyncToLocal(localPath, remoteTmp) {
    const sshCommand = [
      "ssh",
      "-o",
      "BatchMode=yes",
      "-o",
      "StrictHostKeyChecking=yes",
      "-o",
      "ConnectTimeout=15",
      ...(this.identity ? ["-i", this.identity] : []),
      "-p",
      String(this.port),
    ]
      .map(shq)
      .join(" ");
    const result = spawnSync(
      "rsync",
      ["-az", "--partial", "-e", sshCommand, localPath, `${this.target}:${shq(remoteTmp)}`],
      { maxBuffer: 64 * 1024 * 1024 },
    );
    if (result.error) fail(`rsync falhou: ${result.error.message}`);
    if (result.status !== 0) {
      const stderr = result.stderr ? result.stderr.toString("utf8").trim() : "";
      fail(`rsync falhou (${result.status}): ${stderr}`);
    }
  }

  async copyPlain(localPath, rel) {
    const dest = this.remote(rel);
    const tmp = `${dest}.incoming.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}`;
    this.run(`mkdir -p -- ${shq(posix.dirname(dest))}`);
    this.rsyncToLocal(localPath, tmp);
    this.run(`mv -f -- ${shq(tmp)} ${shq(dest)}`);
  }

  async copyArtifact(localPath, rel, expected) {
    const dest = this.remote(rel);
    const tmp = `${dest}.incoming.${process.pid}.${Date.now()}.${Math.random().toString(36).slice(2)}`;
    this.run(`mkdir -p -- ${shq(posix.dirname(dest))}`);
    this.rsyncToLocal(localPath, tmp);
    const check = this.run(
      `set -e; sha256sum -- ${shq(tmp)}; wc -c < ${shq(tmp)}`,
      { allowFail: true },
    );
    if (check.status !== 0) {
      this.run(`rm -f -- ${shq(tmp)}`, { allowFail: true });
      fail(`não foi possível conferir o artefato remoto ${rel}`);
    }
    const lines = Buffer.from(check.stdout).toString("utf8").trim().split(/\r?\n/);
    const sha = (lines[0] ?? "").split(/\s+/)[0];
    const size = Number((lines[1] ?? "").trim());
    if (sha !== expected.sha256 || size !== expected.size) {
      this.run(`rm -f -- ${shq(tmp)}`, { allowFail: true });
      fail(
        `artefato remoto corrompeu: ${rel} (sha256 ${sha} / ${size} bytes != ` +
          `${expected.sha256} / ${expected.size} bytes)`,
      );
    }
    this.run(`mv -f -- ${shq(tmp)} ${shq(dest)}`);
  }

  async verifyFile(rel, expected) {
    const dest = this.remote(rel);
    const check = this.run(
      `set -e; sha256sum -- ${shq(dest)}; wc -c < ${shq(dest)}`,
    );
    const lines = Buffer.from(check.stdout).toString("utf8").trim().split(/\r?\n/);
    const sha = (lines[0] ?? "").split(/\s+/)[0];
    const size = Number((lines[1] ?? "").trim());
    if (sha !== expected.sha256 || size !== expected.size) {
      fail(
        `verificação remota falhou em ${rel}: ${sha} (${size} bytes) != ` +
          `${expected.sha256} (${expected.size} bytes)`,
      );
    }
  }

  async acquireLock(timeoutMs) {
    const lockDir = this.remote(".publish.lock");
    const deadline = Date.now() + timeoutMs;
    for (;;) {
      const result = this.run(`mkdir -- ${shq(lockDir)}`, { allowFail: true });
      if (result.status === 0) {
        this.run(
          `printf '%s %s\\n' ${shq(String(process.pid))} ${shq(new Date().toISOString())} > ${shq(posix.join(lockDir, "owner"))}`,
        );
        return;
      }
      const stale = this.run(
        `find ${shq(lockDir)} -maxdepth 0 -mmin +15 -print 2>/dev/null`,
        { allowFail: true },
      );
      if (stale.status === 0 && Buffer.from(stale.stdout).toString("utf8").trim().length > 0) {
        this.run(`rm -rf -- ${shq(lockDir)}`, { allowFail: true });
        continue;
      }
      if (Date.now() > deadline) fail("timeout aguardando lock remoto de publicação (.publish.lock)");
      await sleep(2000);
    }
  }

  async releaseLock() {
    this.run(`rm -rf -- ${shq(this.remote(".publish.lock"))}`, { allowFail: true });
  }
}

function loadTrustedKeys() {
  const data = readJsonFile(TRUSTED_KEYS_FILE);
  if (!data || typeof data.keys !== "object") {
    fail("scripts/updates/trusted-keys.json inválido ou ausente");
  }
  return data.keys;
}

function trustedPublicKey(trustedKeys, keyId) {
  const raw = keyId ? trustedKeys?.[keyId] : undefined;
  if (!raw) fail(`key_id desconhecido/não confiável: ${keyId || "(vazio)"}`);
  let key;
  try {
    key = createPublicKey({
      key: Buffer.from(String(raw).trim(), "base64"),
      format: "der",
      type: "spki",
    });
  } catch (error) {
    fail(`chave pública inválida para ${keyId}: ${error.message}`);
  }
  if (
    key.asymmetricKeyType !== "ec" ||
    key.asymmetricKeyDetails?.namedCurve !== "prime256v1"
  ) {
    fail(`chave pública de ${keyId} não é EC P-256 (prime256v1)`);
  }
  return key;
}

function verifyDesktopSignature(filePath, signature, trustedKeys) {
  if (!signature || typeof signature !== "object") fail("instalador Desktop sem assinatura no manifesto");
  if (signature.alg !== MANIFEST_SIGNATURE_ALG) {
    fail(`algoritmo de assinatura do instalador não suportado: ${signature.alg}`);
  }
  const key = trustedPublicKey(trustedKeys, signature.key_id);
  const encoded = signature.signature || signature.value;
  if (typeof encoded !== "string" || encoded.length === 0) fail("assinatura do instalador vazia");
  const verifier = createVerify("sha256");
  const buffer = Buffer.allocUnsafe(1024 * 1024);
  const fd = openSync(filePath, "r");
  try {
    for (;;) {
      const read = readSync(fd, buffer, 0, buffer.length, null);
      if (read <= 0) break;
      verifier.update(buffer.subarray(0, read));
    }
  } finally {
    closeSync(fd);
  }
  const ok = verifier.verify(
    { key, dsaEncoding: "der" },
    Buffer.from(encoded, "base64"),
  );
  if (!ok) fail(`assinatura do instalador Desktop não confere (key_id ${signature.key_id})`);
}

function verifyMobileManifest(raw, trustedKeys) {
  if (!raw || typeof raw !== "object") fail("manifesto mobile ausente/inválido");
  const signature = raw.manifest_signature;
  if (!signature || typeof signature !== "object") fail("manifesto mobile sem manifest_signature");
  if (signature.alg !== MANIFEST_SIGNATURE_ALG) {
    fail(`algoritmo de assinatura do manifesto mobile não suportado: ${signature.alg}`);
  }
  const key = trustedPublicKey(trustedKeys, signature.key_id);
  if (typeof signature.signature !== "string" || signature.signature.length === 0) {
    fail("assinatura do manifesto mobile vazia");
  }
  let payload;
  try {
    payload = canonicalManifestPayload(raw);
  } catch (error) {
    fail(`manifesto mobile inválido para canonicalização: ${error.message}`);
  }
  const ok = cryptoVerify(
    "sha256",
    Buffer.from(payload, "utf8"),
    { key, dsaEncoding: "der" },
    Buffer.from(signature.signature, "base64"),
  );
  if (!ok) fail(`assinatura do manifesto mobile não confere (key_id ${signature.key_id})`);
}

function asStoreJson(raw, label) {
  let data;
  try {
    data = JSON.parse(raw.toString("utf8"));
  } catch (error) {
    fail(`${label} inválido: ${error.message}`);
  }
  if (!data || typeof data !== "object") fail(`${label} precisa ser objeto JSON`);
  return data;
}

function mergeVersions(targetVersions, sourceVersions, accepted) {
  const targetArray = Array.isArray(targetVersions?.versions) ? targetVersions.versions : [];
  const sourceArray = Array.isArray(sourceVersions?.versions) ? sourceVersions.versions : [];
  const byKey = new Map();
  const order = [];
  const keyOf = (entry) => `${entry.component}:${entry.channel}:${entry.version}`;
  for (const entry of targetArray) {
    if (!entry || typeof entry !== "object") continue;
    const key = keyOf(entry);
    if (!byKey.has(key)) order.push(key);
    byKey.set(key, entry);
  }
  for (const item of accepted) {
    const key = keyOf(item.entry);
    let entry = sourceArray.find(
      (candidate) =>
        candidate &&
        candidate.component === item.component &&
        candidate.channel === item.channel &&
        candidate.version === item.entry.version,
    );
    if (!entry) entry = item.entry;
    if (!byKey.has(key)) order.push(key);
    byKey.set(key, entry);
  }
  return {
    schema_version: 1,
    updated_at: new Date().toISOString(),
    versions: order.map((key) => byKey.get(key)),
  };
}

function mergeChangelog(targetChangelog, sourceChangelog, accepted) {
  const targetEntries =
    targetChangelog?.entries && typeof targetChangelog.entries === "object"
      ? targetChangelog.entries
      : {};
  const sourceEntries =
    sourceChangelog?.entries && typeof sourceChangelog.entries === "object"
      ? sourceChangelog.entries
      : {};
  const merged = { ...targetEntries };
  for (const item of accepted) {
    for (const [key, value] of Object.entries(sourceEntries)) {
      if (
        value &&
        value.component === item.component &&
        value.channel === item.channel &&
        value.version === item.entry.version
      ) {
        merged[key] = value;
      }
    }
  }
  return {
    schema_version: 1,
    updated_at: new Date().toISOString(),
    entries: merged,
  };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const sourceDir = resolve(args.source ? resolve(REPO_ROOT, args.source) : fail("--source é obrigatório"));
  const requireSignature = !args.flags.has("skip-signature-verification");
  const allowDowngrade = args.flags.has("allow-downgrade");
  const allowRepublish = args.flags.has("allow-republish");
  const allowBaseUrlChange = args.flags.has("allow-base-url-change");
  const lockTimeoutMs = Math.max(10, Number(args["lock-timeout"] ?? 600)) * 1000;

  let target;
  if (args["target-dir"]) {
    target = new LocalTarget(resolve(REPO_ROOT, args["target-dir"]));
  } else if (args["ssh-target"] && args["remote-dir"]) {
    target = new SshTarget({
      target: args["ssh-target"],
      remoteDir: args["remote-dir"],
      port: args.port ?? 22,
      identity: args.identity ?? "",
    });
  } else {
    fail("informe --target-dir <dir> OU --ssh-target <user@host> --remote-dir <dir>");
  }

  const sourceManifestPath = join(sourceDir, "manifest.json");
  if (!existsSync(sourceManifestPath)) fail(`manifesto de origem ausente: ${sourceManifestPath}`);
  const sourceManifest = readJsonFile(sourceManifestPath);
  if (!sourceManifest || !sourceManifest.components) fail("manifesto de origem inválido");
  const sourceVersions = readJsonFile(join(sourceDir, "versions.json"));
  const sourceChangelog = readJsonFile(join(sourceDir, "changelog.json"));
  const trustedKeys = loadTrustedKeys();

  // ── 1) Validação da origem (assinaturas + arquivos) ANTES de qualquer escrita ──
  const pending = [];
  for (const component of ["desktop", "mobile"]) {
    const channels = sourceManifest.components?.[component] ?? {};
    for (const channel of ["stable", "beta"]) {
      const entry = channels[channel];
      if (!entry) continue;
      const filename = safeUrlBasename(entry.url);
      const rel = `releases/${channel}/${filename}`;
      const localPath = join(sourceDir, rel);
      if (!existsSync(localPath)) fail(`artefato de origem ausente: ${localPath}`);
      const digest = sha256File(localPath);
      if (digest.sha256 !== entry.sha256 || digest.size !== entry.size_bytes) {
        fail(
          `artefato de origem diverge do manifesto: ${rel} ` +
            `(${digest.sha256}/${digest.size} != ${entry.sha256}/${entry.size_bytes})`,
        );
      }
      let sourceMobileManifest = null;
      if (component === "desktop") {
        if (requireSignature) verifyDesktopSignature(localPath, entry.signature, trustedKeys);
      } else {
        const mobileManifestPath = join(sourceDir, "mobile", `${channel}.json`);
        if (!existsSync(mobileManifestPath)) fail(`manifesto mobile ausente: ${mobileManifestPath}`);
        sourceMobileManifest = readJsonFile(mobileManifestPath);
        if (!sourceMobileManifest) fail(`manifesto mobile inválido: ${mobileManifestPath}`);
        if (requireSignature) verifyMobileManifest(rawMobileManifest(mobileManifestPath), trustedKeys);
        // Consistência manifesto mobile x entrada do manifest.json.
        if (
          sourceMobileManifest.application_id !== "com.gasflowdriver" ||
          sourceMobileManifest.channel !== channel ||
          sourceMobileManifest.version_name !== entry.version ||
          Number(sourceMobileManifest.version_code) !== Number(entry.version_code) ||
          sourceMobileManifest.apk_url !== entry.url ||
          sourceMobileManifest.apk_sha256 !== entry.sha256 ||
          Number(sourceMobileManifest.apk_size_bytes) !== Number(entry.size_bytes)
        ) {
          fail(`manifesto mobile ${channel}.json inconsistente com manifest.json`);
        }
        if (!sourceMobileManifest.manifest_signature && requireSignature) {
          fail(`manifesto mobile ${channel}.json sem manifest_signature`);
        }
      }
      pending.push({
        component,
        channel,
        entry,
        filename,
        rel,
        localPath,
        sourceMobileManifest,
      });
    }
  }
  if (pending.length === 0) fail("manifesto de origem não contém nenhum componente publicável");

  // ── 2) Lock no destino e leitura do estado atual ──
  await target.init();
  await target.acquireLock(lockTimeoutMs);
  try {
    const targetManifestRaw = await target.read("manifest.json");
    const targetVersionsRaw = await target.read("versions.json");
    const targetChangelogRaw = await target.read("changelog.json");
    const targetManifest = targetManifestRaw ? asStoreJson(targetManifestRaw, "manifest.json remoto") : null;
    const targetVersions = targetVersionsRaw ? asStoreJson(targetVersionsRaw, "versions.json remoto") : null;
    const targetChangelog = targetChangelogRaw
      ? asStoreJson(targetChangelogRaw, "changelog.json remoto")
      : null;

    if (
      targetManifest?.public_base_url &&
      sourceManifest.public_base_url &&
      targetManifest.public_base_url !== sourceManifest.public_base_url &&
      !allowBaseUrlChange
    ) {
      fail(
        `public_base_url divergente: publicado ${targetManifest.public_base_url} != ` +
          `origem ${sourceManifest.public_base_url} (use --allow-base-url-change para migrar)`,
      );
    }

    // ── 3) Merge por componente/canal + bloqueio de downgrade ──
    const merged = targetManifest ? structuredClone(targetManifest) : { schema_version: 1, components: {} };
    merged.schema_version = 1;
    if (!merged.components || typeof merged.components !== "object") merged.components = {};
    const accepted = [];
    for (const item of pending) {
      const { component, channel, entry } = item;
      const previous = targetManifest?.components?.[component]?.[channel] ?? null;
      if (previous) {
        let cmp;
        if (component === "mobile") {
          const nextCode = Number(entry.version_code);
          const prevCode = Number(previous.version_code);
          if (!Number.isFinite(nextCode) || !Number.isFinite(prevCode)) {
            fail(`version_code inválido ao mesclar mobile/${channel}`);
          }
          cmp = nextCode - prevCode;
        } else {
          cmp = compareSemver(entry.version, previous.version);
          if (cmp === null) fail(`versão inválida ao mesclar desktop/${channel}`);
        }
        if (cmp < 0 && !allowDowngrade) {
          fail(
            `downgrade bloqueado para ${component}/${channel}: origem ${entry.version} < publicado ${previous.version} ` +
              "(use --allow-downgrade somente para rollback deliberado)",
          );
        }
        if (cmp === 0 && entry.sha256 !== previous.sha256 && !allowRepublish) {
          fail(
            `republicação divergente bloqueada para ${component}/${channel} ${entry.version}: ` +
              "mesmo número de versão com pacote diferente (incremente a versão ou use --allow-republish)",
          );
        }
      }
      merged.components[component] = {
        ...(merged.components[component] ?? {}),
        [channel]: entry,
      };
      accepted.push(item);
    }
    merged.generated_at = new Date().toISOString();
    merged.public_base_url = sourceManifest.public_base_url ?? merged.public_base_url;
    if (sourceManifest.signing) merged.signing = sourceManifest.signing;

    const mergedVersions = mergeVersions(targetVersions, sourceVersions, accepted);
    const mergedChangelog = mergeChangelog(targetChangelog, sourceChangelog, accepted);

    // ── 4) Binários primeiro: temp + verify + rename atômico ──
    for (const item of accepted) {
      const { entry, rel, localPath } = item;
      await target.copyArtifact(localPath, rel, {
        sha256: entry.sha256,
        size: entry.size_bytes,
      });
      await target.verifyFile(rel, { sha256: entry.sha256, size: entry.size_bytes });
      const shaRel = `${rel}.sha256`;
      const localSha = join(sourceDir, shaRel);
      if (existsSync(localSha)) {
        await target.writeAtomic(shaRel, readFileSync(localSha));
      }
      // Metadados opcionais da release Desktop (assinatura Authenticode/hashes).
      if (item.component === "desktop") {
        for (const extra of ["SHA256SUMS.txt", "signature-status.txt"]) {
          const localExtra = join(sourceDir, "releases", item.channel, extra);
          if (existsSync(localExtra)) {
            await target.copyPlain(localExtra, `releases/${item.channel}/${extra}`);
          }
        }
      }
    }

    // ── 5) Snapshot dos manifestos anteriores (mesmo após verificar tudo) ──
    if (targetManifest) {
      const stamp = new Date()
        .toISOString()
        .replace(/[-:]/g, "")
        .replace(/\.\d+Z$/, "Z");
      const archiveFiles = [
        ["manifest.json", targetManifestRaw],
        ["versions.json", targetVersionsRaw],
        ["changelog.json", targetChangelogRaw],
        ["mobile/stable.json", await target.read("mobile/stable.json")],
        ["mobile/beta.json", await target.read("mobile/beta.json")],
      ];
      let copied = 0;
      for (const [rel, data] of archiveFiles) {
        if (!data) continue;
        await target.writeAtomic(`releases/archive/${stamp}/${rel}`, data);
        copied += 1;
      }
      if (copied > 0) {
        const indexRaw = await target.read("releases/archive/index.json");
        let index = { schema_version: 1, snapshots: [] };
        if (indexRaw) {
          try {
            index = JSON.parse(indexRaw.toString("utf8"));
          } catch {
            index = { schema_version: 1, snapshots: [] };
          }
        }
        if (!Array.isArray(index.snapshots)) index.snapshots = [];
        index.snapshots.push({
          snapshot: stamp,
          archived_at: new Date().toISOString(),
          components: Object.keys(targetManifest.components ?? {}),
          manifest_generated_at: targetManifest.generated_at ?? null,
        });
        await target.writeAtomic("releases/archive/index.json", `${JSON.stringify(index, null, 2)}\n`);
        console.log(`[publish] snapshot anterior arquivado em releases/archive/${stamp}/`);
      }
    }

    // ── 6) Manifestos: histórico primeiro, mobile depois, manifest.json por último ──
    await target.writeAtomic("versions.json", `${JSON.stringify(mergedVersions, null, 2)}\n`);
    await target.writeAtomic("changelog.json", `${JSON.stringify(mergedChangelog, null, 2)}\n`);
    for (const item of accepted) {
      if (item.component === "mobile" && item.sourceMobileManifest) {
        await target.writeAtomic(
          `mobile/${item.channel}.json`,
          `${JSON.stringify(item.sourceMobileManifest, null, 2)}\n`,
        );
      }
    }
    await target.writeAtomic("manifest.json", `${JSON.stringify(merged, null, 2)}\n`);

    for (const item of accepted) {
      console.log(
        `[publish] ${item.component} ${item.entry.version} (${item.channel}) -> ` +
          `${merged.public_base_url ?? ""}/updates/${item.rel}`,
      );
    }
    console.log(`[publish] store publicado em ${target.label}`);
  } finally {
    await target.releaseLock();
  }
}

// Helper separado para manter a leitura binária do manifesto mobile explícita
// (o parse JSON é feito antes, aqui só devolvemos o mesmo conteúdo).
function rawMobileManifest(path) {
  try {
    return JSON.parse(readFileSync(path, "utf8"));
  } catch (error) {
    fail(`manifesto mobile ilegível: ${error.message}`);
  }
}

main().catch((error) => {
  console.error(`[publish] ${error.message}`);
  process.exit(1);
});
