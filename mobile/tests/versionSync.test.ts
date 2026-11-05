/**
 * Fonte única de versionamento: `version.json` precisa estar refletido no
 * TypeScript gerado, no package.json, no package-lock.json e no Gradle.
 *
 * Se alguém digitar uma versão à mão em outro arquivo, este teste quebra.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { APP_VERSION } from "../src/generated/version.ts";

const MOBILE_ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative: string) => readFileSync(join(MOBILE_ROOT, relative), "utf8");

const version = JSON.parse(read("version.json")) as Record<string, unknown>;
const pkg = JSON.parse(read("package.json")) as { version: string };
const lock = JSON.parse(read("package-lock.json")) as {
  version: string;
  packages: Record<string, { version?: string }>;
};
const gradle = read("android/app/build.gradle");

test("version.json: campos obrigatórios e tipos válidos", () => {
  assert.equal(version.schemaVersion, 1);
  assert.match(String(version.versionName), /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/);
  assert.ok(Number.isInteger(version.versionCode));
  assert.ok((version.versionCode as number) > 4, "versionCode precisa superar o publicado (4)");
  assert.equal(typeof version.runtimeVersion, "string");
  assert.ok(["stable", "beta"].includes(String(version.releaseChannel)));
  assert.ok(Number.isInteger(version.minimumSupportedVersionCode));
  assert.ok(
    (version.minimumSupportedVersionCode as number) <= (version.versionCode as number),
  );
  assert.ok(Number.isInteger(version.minimumSupportedAndroid));
});

test("src/generated/version.ts espelha version.json", () => {
  assert.equal(APP_VERSION.versionName, version.versionName);
  assert.equal(APP_VERSION.versionCode, version.versionCode);
  assert.equal(APP_VERSION.runtimeVersion, version.runtimeVersion);
  assert.equal(APP_VERSION.releaseChannel, version.releaseChannel);
  assert.equal(
    APP_VERSION.minimumSupportedVersionCode,
    version.minimumSupportedVersionCode,
  );
  assert.equal(APP_VERSION.minimumSupportedAndroid, version.minimumSupportedAndroid);
});

test("package.json e package-lock.json usam a mesma versão", () => {
  assert.equal(pkg.version, version.versionName);
  assert.equal(lock.version, version.versionName);
  assert.equal(lock.packages[""].version, version.versionName);
});

test("Gradle lê version.json e não tem versão digitada à mão", () => {
  assert.match(gradle, /rootProject\.file\("\.\.\/version\.json"\)/);
  assert.match(gradle, /versionCode mobileVersion\.versionCode/);
  assert.match(gradle, /versionName mobileVersion\.versionName/);
  assert.doesNotMatch(gradle, /versionCode\s+\d+/);
  assert.doesNotMatch(gradle, /versionName\s+"\d+\.\d+\.\d+"/);
});

test("Release sem keystore falha e nunca cai na debug key", () => {
  assert.match(gradle, /Build de release exige/);
  assert.match(gradle, /preReleaseBuild/);
  assert.doesNotMatch(gradle, /signingConfig hasReleaseKeystore \?[^\n]*debug/);
  assert.match(
    gradle,
    /if \(hasReleaseKeystore\) \{\s*signingConfig signingConfigs\.release\s*\}/s,
  );
});
