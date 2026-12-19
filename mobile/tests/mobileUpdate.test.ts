/**
 * Contrato do endpoint de versão do Home Server (`GET /api/v1/mobile/version`).
 *
 * Cobre o que o app precisa para decidir se está desatualizado: validação do
 * payload, comparação x.y.z e detecção de atualização obrigatória.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  MOBILE_VERSION_PATH,
  compareVersions,
  evaluateMobileVersionUpdate,
  fetchMobileVersion,
  isUpdateRequired,
  parseMobileVersionInfo,
  type MobileVersionInfo,
} from "../src/logic/mobileUpdate.ts";

function payload(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    latest_version: "1.2.2",
    download_url: "https://github.com/matheusvinicius1406-cpu/GasFlow/releases/download/mobile-v1.2.2/GasFlowDriver-1.2.2.apk",
    changelog: "Correção do /arrive e fila offline.",
    min_required: "1.2.0",
    release_date: "2026-11-13",
    ...overrides,
  };
}

function fakeFetch(body: unknown, status = 200): typeof fetch {
  return (async () =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    })) as unknown as typeof fetch;
}

test("payload do backend é aceito e preserva os cinco campos do contrato", () => {
  const result = parseMobileVersionInfo(payload());
  assert.equal(result.ok, true);
  assert.deepEqual(Object.keys(result.info as MobileVersionInfo).sort(), [
    "changelog",
    "download_url",
    "latest_version",
    "min_required",
    "release_date",
  ]);
});

test("campo ausente ou não textual invalida o payload", () => {
  const withoutChangelog = payload();
  delete withoutChangelog.changelog;
  const missing = parseMobileVersionInfo(withoutChangelog);
  assert.equal(missing.ok, false);
  assert.ok(missing.errors.some((error) => error.includes("changelog")));

  const numeric = parseMobileVersionInfo(payload({ min_required: 1.2 }));
  assert.equal(numeric.ok, false);
});

test("versão fora de x.y.z e download não-HTTPS são recusados", () => {
  assert.equal(parseMobileVersionInfo(payload({ latest_version: "1.2" })).ok, false);
  assert.equal(parseMobileVersionInfo(payload({ min_required: "latest" })).ok, false);
  assert.equal(
    parseMobileVersionInfo(payload({ download_url: "http://gasflow.home/apk/app.apk" })).ok,
    false,
  );
  // Caminho relativo e vazio são válidos (APK publicado pelo próprio proxy).
  assert.equal(parseMobileVersionInfo(payload({ download_url: "/downloads/app.apk" })).ok, true);
  assert.equal(parseMobileVersionInfo(payload({ download_url: "" })).ok, true);
});

test("comparação de versões respeita numérico, não ordem alfabética", () => {
  assert.ok(compareVersions("1.2.9", "1.2.10") < 0);
  assert.equal(compareVersions("1.2.2", "1.2.2"), 0);
  assert.ok(compareVersions("1.3.0", "1.2.9") > 0);
});

test("atualização é obrigatória abaixo de min_required", () => {
  const info = parseMobileVersionInfo(payload()).info as MobileVersionInfo;
  assert.equal(isUpdateRequired("1.1.9", info), true);
  assert.equal(isUpdateRequired("1.2.0", info), false);
  assert.equal(isUpdateRequired("1.2.2", info), false);
});

test("fetch consulta a rota certa e trata erro HTTP sem lançar", async () => {
  const seen: string[] = [];
  const capture = (async (input: RequestInfo | URL) => {
    seen.push(String(input));
    return new Response(JSON.stringify(payload()), { status: 200 });
  }) as unknown as typeof fetch;

  const ok = await fetchMobileVersion("https://gasflow.home/", { fetchFn: capture });
  assert.equal(ok.ok, true);
  assert.deepEqual(seen, [`https://gasflow.home${MOBILE_VERSION_PATH}`]);

  const failed = await fetchMobileVersion("https://gasflow.home", {
    fetchFn: fakeFetch({ detail: "boom" }, 500),
  });
  assert.equal(failed.ok, false);
  assert.ok(failed.errors[0].includes("500"));
});

// --- Gate de instalação: SHA-256 obrigatório (transição segura) ---

const INSTALLED = { versionName: "1.2.1", versionCode: 4 };
const FULL = {
  version_code: 5,
  apk_sha256: "a".repeat(64),
  apk_size_bytes: 52_000_000,
};

test("payload legado sem hash: avisa atualização, mas NÃO instala", () => {
  const info = parseMobileVersionInfo(payload()).info as MobileVersionInfo;
  const ev = evaluateMobileVersionUpdate(info, INSTALLED);
  assert.equal(ev.available, true);
  assert.equal(ev.installable, false);
  assert.ok(ev.blockers.includes("apk_sha256_missing"));
  assert.ok(ev.blockers.includes("apk_size_bytes_missing"));
  assert.ok(ev.blockers.includes("version_code_missing"));
});

test("hash null (espelho antes do APK existir) bloqueia instalação", () => {
  const info = parseMobileVersionInfo(
    payload({ ...FULL, apk_sha256: null }),
  ).info as MobileVersionInfo;
  const ev = evaluateMobileVersionUpdate(info, INSTALLED);
  assert.equal(ev.installable, false);
  assert.ok(ev.blockers.includes("apk_sha256_missing"));
});

test("integridade completa + version_code maior = instalável", () => {
  const info = parseMobileVersionInfo(payload(FULL)).info as MobileVersionInfo;
  const ev = evaluateMobileVersionUpdate(info, INSTALLED);
  assert.equal(ev.installable, true);
  assert.deepEqual(ev.blockers, []);
  assert.equal(ev.reason, "update_installable");
});

test("anti-downgrade: version_code igual/menor nunca instala", () => {
  for (const code of [4, 3]) {
    const info = parseMobileVersionInfo(
      payload({ ...FULL, version_code: code }),
    ).info as MobileVersionInfo;
    const ev = evaluateMobileVersionUpdate(info, INSTALLED);
    assert.equal(ev.installable, false);
  }
  const older = parseMobileVersionInfo(
    payload({ ...FULL, latest_version: "1.2.0", version_code: 3 }),
  ).info as MobileVersionInfo;
  assert.equal(evaluateMobileVersionUpdate(older, INSTALLED).reason, "downgrade_blocked");
});

test("sem download_url ou tamanho implausível bloqueia", () => {
  const noUrl = parseMobileVersionInfo(
    payload({ ...FULL, download_url: "" }),
  ).info as MobileVersionInfo;
  assert.ok(evaluateMobileVersionUpdate(noUrl, INSTALLED).blockers.includes("no_download_url"));
  const tiny = parseMobileVersionInfo(
    payload({ ...FULL, apk_size_bytes: 10 }),
  ).info as MobileVersionInfo;
  assert.ok(
    evaluateMobileVersionUpdate(tiny, INSTALLED).blockers.includes("apk_size_bytes_implausible"),
  );
});

test("já na versão mais nova: sem atualização", () => {
  const info = parseMobileVersionInfo(payload(FULL)).info as MobileVersionInfo;
  const ev = evaluateMobileVersionUpdate(info, { versionName: "1.2.2", versionCode: 5 });
  assert.equal(ev.available, false);
  assert.equal(ev.reason, "already_current");
});
