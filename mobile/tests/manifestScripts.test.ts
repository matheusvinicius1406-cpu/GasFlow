/**
 * Scripts de manifesto: geram a partir do APK real (hash/tamanho) e recusam
 * inconsistências. Roda os scripts de verdade em um APK temporário.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, symlinkSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const NODE_FLAGS = ["--disable-warning=MODULE_TYPELESS_PACKAGE_JSON"];
const VERSION = JSON.parse(readFileSync(join(MOBILE_ROOT, "version.json"), "utf8")) as {
  versionName: string;
  versionCode: number;
};
const APK_URL = `https://github.com/matheusvinicius1406-cpu/GasFlow/releases/download/mobile-v${VERSION.versionName}/GasFlowDriver-${VERSION.versionName}.apk`;

function run(script: string, args: string[]): string {
  return execFileSync(process.execPath, [...NODE_FLAGS, join(MOBILE_ROOT, "scripts", script), ...args], {
    cwd: MOBILE_ROOT,
    encoding: "utf8",
  });
}

function runFails(script: string, args: string[]): string {
  try {
    run(script, args);
  } catch (error) {
    const output = error as { stdout?: string; stderr?: string };
    return `${output.stdout ?? ""}${output.stderr ?? ""}`;
  }
  assert.fail(`${script} deveria falhar`);
}

function fixture(): { dir: string; apk: string; manifest: string } {
  const dir = mkdtempSync(join(tmpdir(), "gasflow-manifest-"));
  const apk = join(dir, "app-release.apk");
  // 6 MiB: acima do mínimo de sanidade do manifesto.
  writeFileSync(apk, Buffer.alloc(6 * 1024 * 1024, 7));
  return { dir, apk, manifest: join(dir, "stable.json") };
}

test("generate-manifest calcula hash/tamanho e validate aceita", () => {
  const { apk, manifest } = fixture();
  const output = run("generate-manifest.mjs", [
    "--apk",
    apk,
    "--apk-url",
    APK_URL,
    "--changelog",
    "Teste automatizado.",
    "--release-date",
    "2026-11-05",
    "--out",
    manifest,
  ]);
  assert.match(output, new RegExp(`${VERSION.versionName.replace(/\./g, "\\.")} \\(${VERSION.versionCode}\\)`));

  const parsed = JSON.parse(readFileSync(manifest, "utf8"));
  assert.equal(parsed.application_id, "com.gasflowdriver");
  assert.equal(parsed.version_name, VERSION.versionName);
  assert.equal(parsed.version_code, VERSION.versionCode);
  assert.equal(parsed.channel, "stable");
  assert.equal(parsed.apk_size_bytes, 6 * 1024 * 1024);
  assert.match(parsed.apk_sha256, /^[0-9a-f]{64}$/);
  assert.deepEqual(parsed.changelog, ["Teste automatizado."]);

  assert.match(run("validate-manifest.mjs", [manifest]), /OK/);
});

test("validate recusa downgrade/republicação", () => {
  const { apk, manifest } = fixture();
  run("generate-manifest.mjs", ["--apk", apk, "--apk-url", APK_URL, "--out", manifest]);
  const output = runFails("validate-manifest.mjs", [manifest, "--current-version-code", String(VERSION.versionCode)]);
  assert.match(output, /downgrade/);
});

test("generate --mirror grava o espelho do endpoint com hash/tamanho do APK", () => {
  const { apk, manifest } = fixture();
  const mirror = join(dirname(manifest), "mobile_version.json");
  run("generate-manifest.mjs", [
    "--apk",
    apk,
    "--apk-url",
    APK_URL,
    "--changelog",
    "Teste automatizado.",
    "--release-date",
    "2026-11-05",
    "--out",
    manifest,
    "--mirror",
    mirror,
  ]);

  const published = JSON.parse(readFileSync(manifest, "utf8"));
  const espelho = JSON.parse(readFileSync(mirror, "utf8"));
  // O endpoint so consegue validar integridade se o espelho tiver o hash real.
  assert.equal(espelho.apk_sha256, published.apk_sha256);
  assert.equal(espelho.apk_size_bytes, published.apk_size_bytes);
  assert.equal(espelho.latest_version, VERSION.versionName);
  assert.equal(espelho.version_code, VERSION.versionCode);
  assert.equal(espelho.application_id, "com.gasflowdriver");
  assert.equal(espelho.channel, "stable");
});

test("validate recusa manifesto adulterado", () => {
  const { apk, manifest } = fixture();
  run("generate-manifest.mjs", ["--apk", apk, "--apk-url", APK_URL, "--out", manifest]);
  const parsed = JSON.parse(readFileSync(manifest, "utf8"));
  parsed.version_code = 99;
  writeFileSync(manifest, JSON.stringify(parsed));
  const output = runFails("validate-manifest.mjs", [manifest]);
  assert.match(output, /version_code 99/);
});

test("generate recusa URL HTTP e host não autorizado", () => {
  const { dir, apk } = fixture();
  const httpOutput = runFails("generate-manifest.mjs", [
    "--apk",
    apk,
    "--apk-url",
    "http://github.com/app.apk",
    "--out",
    join(dir, "http.json"),
  ]);
  assert.match(httpOutput, /not_https/);

  const hostOutput = runFails("generate-manifest.mjs", [
    "--apk",
    apk,
    "--apk-url",
    "https://evil.example.com/app.apk",
    "--out",
    join(dir, "host.json"),
  ]);
  assert.match(hostOutput, /untrusted_host/);
});

test("generate recusa APK inexistente e arquivo pequeno demais", () => {
  const { dir } = fixture();
  assert.match(
    runFails("generate-manifest.mjs", [
      "--apk",
      join(dir, "nao-existe.apk"),
      "--apk-url",
      APK_URL,
    ]),
    /APK não encontrado/,
  );

  const tiny = join(dir, "tiny.apk");
  writeFileSync(tiny, Buffer.alloc(1024));
  assert.match(
    runFails("generate-manifest.mjs", ["--apk", tiny, "--apk-url", APK_URL]),
    /apk_size_bytes_invalid/,
  );
});

test("sign-manifest recusa chave privada dentro do repo (antes de ler a chave)", () => {
  const { dir, manifest } = fixture();
  writeFileSync(manifest, "{}");
  const insideRepo = join(MOBILE_ROOT, "chave-privada-que-nao-deve-existir.pem");
  const output = runFails("sign-manifest.mjs", [
    manifest,
    "--key",
    insideRepo,
    "--key-id",
    "ota-teste",
    "--out",
    join(dir, "signed.json"),
  ]);
  assert.match(output, /dentro do repositório/);
  const genOutput = runFails("sign-manifest.mjs", [
    "--generate-keypair",
    join(MOBILE_ROOT, "chaves"),
  ]);
  assert.match(genOutput, /dentro do repositório/);
});

test("sign-manifest recusa caminho relativo com .. que resolve dentro do repo", () => {
  const { dir, manifest } = fixture();
  writeFileSync(manifest, "{}");
  const output = runFails("sign-manifest.mjs", [
    manifest,
    "--key",
    join("..", "backend", "chave-que-nao-deve-existir.pem"),
    "--key-id",
    "ota-teste",
    "--out",
    join(dir, "signed.json"),
  ]);
  assert.match(output, /dentro do repositório/);
});

test("sign-manifest recusa symlink de fora apontando para dentro do repo", (t) => {
  const { dir, manifest } = fixture();
  writeFileSync(manifest, "{}");
  const link = join(dir, "link-para-dentro.pem");
  try {
    symlinkSync(join(MOBILE_ROOT, "package.json"), link, "file");
  } catch {
    // Windows sem privilégio de symlink: não há como exercitar aqui.
    t.skip("symlink não suportado neste ambiente");
    return;
  }
  const output = runFails("sign-manifest.mjs", [
    manifest,
    "--key",
    link,
    "--key-id",
    "ota-teste",
    "--out",
    join(dir, "signed.json"),
  ]);
  assert.match(output, /dentro do repositório/);
});

test("validate recusa --key-id sem --public-key (não ignora em silêncio)", () => {
  const { apk, manifest } = fixture();
  run("generate-manifest.mjs", ["--apk", apk, "--apk-url", APK_URL, "--out", manifest]);
  const output = runFails("validate-manifest.mjs", [manifest, "--key-id", "ota-teste"]);
  assert.match(output, /--key-id exige --public-key/);
});
