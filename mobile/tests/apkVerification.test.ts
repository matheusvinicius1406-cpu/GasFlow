/**
 * Verificação do APK baixado antes de entregar ao Android.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  describeApkError,
  verifyDownloadedApk,
  type ApkInspection,
} from "../src/logic/apkVerification.ts";
import type { UpdateManifest } from "../src/logic/updateManifest.ts";

const SHA = "b".repeat(64);
const SIGNER = "c".repeat(64);

const manifest: UpdateManifest = {
  schema_version: 1,
  application_id: "com.gasflowdriver",
  channel: "stable",
  version_name: "1.2.2",
  version_code: 5,
  minimum_supported_version_code: 4,
  runtime_version: "gasflow-rn076-1",
  apk_url:
    "https://github.com/matheusvinicius1406-cpu/GasFlow/releases/download/mobile-v1.2.2/GasFlowDriver-1.2.2.apk",
  apk_sha256: SHA,
  apk_size_bytes: 52_000_000,
  release_date: "2026-11-05",
  changelog: ["teste"],
  mandatory: false,
};

const inspection: ApkInspection = {
  fileSizeBytes: 52_000_000,
  sha256: SHA,
  applicationId: "com.gasflowdriver",
  versionCode: 5,
  versionName: "1.2.2",
  signerSha256: SIGNER,
};

test("APK íntegro passa", () => {
  const result = verifyDownloadedApk(manifest, inspection, SIGNER);
  assert.equal(result.ok, true);
  assert.deepEqual(result.errors, []);
});

test("tamanho divergente", () => {
  const result = verifyDownloadedApk(manifest, { ...inspection, fileSizeBytes: 1 }, SIGNER);
  assert.equal(result.ok, false);
  assert.deepEqual(result.errors, ["size_mismatch"]);
});

test("SHA-256 divergente (arquivo corrompido)", () => {
  const result = verifyDownloadedApk(manifest, { ...inspection, sha256: "d".repeat(64) }, SIGNER);
  assert.equal(result.ok, false);
  assert.deepEqual(result.errors, ["sha256_mismatch"]);
});

test("SHA-256 inválido não é confundido com divergência", () => {
  const result = verifyDownloadedApk(manifest, { ...inspection, sha256: "xyz" }, SIGNER);
  assert.equal(result.ok, false);
  assert.ok(result.errors.includes("sha256_invalid"));
});

test("Application ID divergente", () => {
  const result = verifyDownloadedApk(
    manifest,
    { ...inspection, applicationId: "com.outro.app" },
    SIGNER,
  );
  assert.deepEqual(result.errors, ["application_id_mismatch"]);
});

test("versionCode/versionName divergentes", () => {
  const code = verifyDownloadedApk(manifest, { ...inspection, versionCode: 4 }, SIGNER);
  assert.deepEqual(code.errors, ["version_code_mismatch"]);

  const name = verifyDownloadedApk(manifest, { ...inspection, versionName: "1.2.1" }, SIGNER);
  assert.deepEqual(name.errors, ["version_name_mismatch"]);
});

test("assinatura divergente bloqueia antes do Android", () => {
  const result = verifyDownloadedApk(manifest, inspection, "e".repeat(64));
  assert.equal(result.ok, false);
  assert.deepEqual(result.errors, ["signer_mismatch"]);
});

test("assinatura inválida", () => {
  const result = verifyDownloadedApk(manifest, { ...inspection, signerSha256: "" }, "");
  assert.equal(result.ok, false);
  assert.ok(result.errors.includes("signer_invalid"));
});

test("mensagens de erro são específicas e não vazam detalhes", () => {
  assert.match(describeApkError("sha256_mismatch"), /corrompido|adulterado/i);
  assert.match(describeApkError("signer_mismatch"), /assinatura/i);
  assert.match(describeApkError("application_id_mismatch"), /não é o GasFlow/i);
});
