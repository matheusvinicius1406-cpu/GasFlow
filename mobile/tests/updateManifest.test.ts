/**
 * Manifesto de atualização: schema fechado, host confiável, decisão de
 * atualização e bloqueio de downgrade.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  ALLOWED_APK_HOSTS,
  UPDATER_APPLICATION_ID,
  evaluateUpdate,
  formatBytes,
  manifestUrlForChannel,
  normalizeSha256,
  parseUpdateManifest,
  type UpdateManifest,
} from "../src/logic/updateManifest.ts";

const VALID_SHA = "a".repeat(64);
const VALID_URL =
  "https://gasflow-server.shares.zrok.io/updates/releases/stable/GasFlowDriver-1.2.2.apk";

function makeManifest(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    schema_version: 1,
    application_id: UPDATER_APPLICATION_ID,
    channel: "stable",
    version_name: "1.2.2",
    version_code: 5,
    minimum_supported_version_code: 4,
    runtime_version: "gasflow-rn076-1",
    apk_url: VALID_URL,
    apk_sha256: VALID_SHA,
    apk_size_bytes: 52_000_000,
    release_date: "2026-11-05",
    changelog: ["Correções e novo atualizador."],
    mandatory: false,
    minimum_supported_android: 24,
    ...overrides,
  };
}

const current = {
  versionName: "1.2.1",
  versionCode: 4,
  runtimeVersion: "gasflow-rn076-1",
  channel: "stable" as const,
};

test("manifesto válido passa e normaliza o SHA-256", () => {
  const parsed = parseUpdateManifest(makeManifest({ apk_sha256: "AA:BB".repeat(0) + "A".repeat(64) }));
  assert.equal(parsed.ok, true);
  assert.equal(parsed.manifest?.apk_sha256, "a".repeat(64));
  assert.equal(parsed.errors.length, 0);
});

test("manifesto não-objeto é rejeitado", () => {
  for (const value of [null, undefined, 42, "texto", []]) {
    const parsed = parseUpdateManifest(value);
    assert.equal(parsed.ok, false);
    assert.deepEqual(parsed.errors, ["manifest_not_object"]);
  }
});

test("campos ausentes são rejeitados", () => {
  const parsed = parseUpdateManifest({});
  assert.equal(parsed.ok, false);
  assert.ok(parsed.errors.includes("schema_version_unsupported"));
  assert.ok(parsed.errors.includes("application_id_mismatch"));
  assert.ok(parsed.errors.includes("channel_invalid"));
  assert.ok(parsed.errors.includes("version_name_invalid"));
  assert.ok(parsed.errors.includes("version_code_invalid"));
  assert.ok(parsed.errors.includes("apk_url_missing"));
  assert.ok(parsed.errors.includes("apk_sha256_invalid"));
  assert.ok(parsed.errors.includes("apk_size_bytes_invalid"));
});

test("application id incorreto", () => {
  const parsed = parseUpdateManifest(makeManifest({ application_id: "com.outro.app" }));
  assert.equal(parsed.ok, false);
  assert.ok(parsed.errors.includes("application_id_mismatch"));
});

test("canal inválido", () => {
  const parsed = parseUpdateManifest(makeManifest({ channel: "nightly" }));
  assert.equal(parsed.ok, false);
  assert.ok(parsed.errors.includes("channel_invalid"));
});

test("URL HTTP é rejeitada", () => {
  const parsed = parseUpdateManifest(
    makeManifest({ apk_url: VALID_URL.replace("https://", "http://") }),
  );
  assert.equal(parsed.ok, false);
  assert.ok(parsed.errors.includes("apk_url_not_https"));
});

test("host não autorizado é rejeitado", () => {
  const parsed = parseUpdateManifest(
    makeManifest({ apk_url: "https://evil.example.com/app.apk" }),
  );
  assert.equal(parsed.ok, false);
  assert.ok(parsed.errors.includes("apk_url_untrusted_host"));
});

test("URL com credenciais ou porta inesperada é rejeitada", () => {
  assert.ok(
    parseUpdateManifest(
      makeManifest({ apk_url: "https://user:pass@gasflow-server.shares.zrok.io/app.apk" }),
    ).errors.includes("apk_url_has_credentials"),
  );
  assert.ok(
    parseUpdateManifest(
      makeManifest({ apk_url: "https://gasflow-server.shares.zrok.io:8443/app.apk" }),
    ).errors.includes("apk_url_unexpected_port"),
  );
});

test("SHA-256 inválido", () => {
  for (const sha of ["", "abc", "z".repeat(64)]) {
    const parsed = parseUpdateManifest(makeManifest({ apk_sha256: sha }));
    assert.equal(parsed.ok, false);
    assert.ok(parsed.errors.includes("apk_sha256_invalid"));
  }
});

test("tamanho do APK fora da faixa plausível", () => {
  assert.ok(
    parseUpdateManifest(makeManifest({ apk_size_bytes: 10 })).errors.includes(
      "apk_size_bytes_invalid",
    ),
  );
  assert.ok(
    parseUpdateManifest(makeManifest({ apk_size_bytes: 10_000_000_000 })).errors.includes(
      "apk_size_bytes_invalid",
    ),
  );
});

test("minimum_supported_version_code acima do version_code", () => {
  const parsed = parseUpdateManifest(
    makeManifest({ version_code: 5, minimum_supported_version_code: 6 }),
  );
  assert.equal(parsed.ok, false);
  assert.ok(parsed.errors.includes("minimum_supported_version_code_above_version_code"));
});

test("changelog vazio e datas inválidas", () => {
  assert.ok(
    parseUpdateManifest(makeManifest({ changelog: [] })).errors.includes("changelog_invalid"),
  );
  assert.ok(
    parseUpdateManifest(makeManifest({ release_date: "05/11/2026" })).errors.includes(
      "release_date_invalid",
    ),
  );
});

test("atualização opcional disponível", () => {
  const parsed = parseUpdateManifest(makeManifest());
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current);
  assert.equal(evaluation.available, true);
  assert.equal(evaluation.required, false);
  assert.equal(evaluation.reason, "update_available");
});

test("atualização obrigatória por minimum_supported_version_code", () => {
  const parsed = parseUpdateManifest(
    makeManifest({ version_code: 6, minimum_supported_version_code: 6 }),
  );
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current);
  assert.equal(evaluation.available, true);
  assert.equal(evaluation.required, true);
});

test("flag mandatory também torna a atualização obrigatória", () => {
  const parsed = parseUpdateManifest(makeManifest({ mandatory: true }));
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current);
  assert.equal(evaluation.available, true);
  assert.equal(evaluation.required, true);
});

test("versão instalada já é a mais nova", () => {
  const parsed = parseUpdateManifest(makeManifest());
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, {
    ...current,
    versionCode: 5,
    versionName: "1.2.2",
  });
  assert.equal(evaluation.available, false);
  assert.equal(evaluation.reason, "already_current");
});

test("downgrade é bloqueado", () => {
  const parsed = parseUpdateManifest(
    makeManifest({ version_code: 3, minimum_supported_version_code: 3 }),
  );
  assert.equal(parsed.ok, true);
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current);
  assert.equal(evaluation.available, false);
  assert.equal(evaluation.downgradeBlocked, true);
  assert.equal(evaluation.reason, "downgrade_blocked");
});

test("canal beta não atualiza instalação stable", () => {
  const parsed = parseUpdateManifest(makeManifest({ channel: "beta" }));
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current);
  assert.equal(evaluation.available, false);
  assert.equal(evaluation.reason, "channel_mismatch");
});

test("runtime diferente é sinalizado, mas não impede APK", () => {
  const parsed = parseUpdateManifest(makeManifest({ runtime_version: "outro-runtime" }));
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current);
  assert.equal(evaluation.runtimeCompatible, false);
  assert.equal(evaluation.available, true);
});

test("Android abaixo do mínimo declarado não recebe a atualização", () => {
  const parsed = parseUpdateManifest(makeManifest());
  const evaluation = evaluateUpdate(parsed.manifest as UpdateManifest, current, 23);
  assert.equal(evaluation.available, false);
  assert.equal(evaluation.reason, "android_unsupported");
});

test("URLs dos canais e hosts autorizados", () => {
  assert.match(manifestUrlForChannel("stable"), /\/updates\/mobile\/stable\.json$/);
  assert.match(manifestUrlForChannel("beta"), /\/updates\/mobile\/beta\.json$/);
  assert.ok(ALLOWED_APK_HOSTS.includes("gasflow-server.shares.zrok.io"));
  assert.ok(!ALLOWED_APK_HOSTS.includes("github.com"));
  assert.ok(!ALLOWED_APK_HOSTS.includes("objects.githubusercontent.com"));
  assert.equal(normalizeSha256("AA:BB"), "aabb");
});

test("formatBytes", () => {
  assert.equal(formatBytes(0), "0 MB");
  assert.equal(formatBytes(52_000_000), "50 MB");
  assert.equal(formatBytes(1_500_000), "1,4 MB");
});
