/**
 * Assinatura do manifesto OTA (Onda 2): ECDSA P-256/SHA-256, política de
 * transição e integração com checkForAppUpdate.
 *
 * A chave de teste é gerada EM MEMÓRIA a cada execução — nenhuma chave
 * privada (nem de teste) é versionada, e a constante de produção segue
 * vazia até o dono gerar o par dele.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createPublicKey, generateKeyPairSync, sign, verify } from "node:crypto";

import type { UpdateManifest } from "../src/logic/updateManifest.ts";
import { evaluateUpdate, parseUpdateManifest } from "../src/logic/updateManifest.ts";
import {
  canonicalManifestPayload,
  evaluateManifestSignature,
  OTA_MANIFEST_KEY_ID,
  OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64,
  REQUIRE_MANIFEST_SIGNATURE,
  type ManifestSignatureConfig,
  type ManifestSignatureVerifier,
} from "../src/logic/manifestSignature.ts";
import { checkForAppUpdate } from "../src/logic/updateService.ts";
import type { ManifestStorage } from "../src/logic/updateCache.ts";

const { privateKey, publicKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
const SPKI_B64 = publicKey.export({ type: "spki", format: "der" }).toString("base64");
const KEY_ID = "test-only-key";

const CONFIG: ManifestSignatureConfig = {
  publicKeySpkiBase64: SPKI_B64,
  keyId: KEY_ID,
  requireSignature: false,
};

/** Verificador Node — mesmo contrato do nativo Kotlin (DER + SPKI base64). */
const nodeVerifier: ManifestSignatureVerifier = async (payload, signatureB64, spkiB64) => {
  try {
    const key = createPublicKey({
      key: Buffer.from(spkiB64, "base64"),
      format: "der",
      type: "spki",
    });
    return verify(
      "sha256",
      Buffer.from(payload, "utf8"),
      { key, dsaEncoding: "der" },
      Buffer.from(signatureB64, "base64"),
    );
  } catch {
    return false;
  }
};

const BASE: UpdateManifest = {
  schema_version: 1,
  application_id: "com.gasflowdriver",
  channel: "stable",
  version_name: "1.2.2",
  version_code: 5,
  minimum_supported_version_code: 4,
  runtime_version: "gasflow-rn076-1",
  apk_url:
    "https://gasflow-server.shares.zrok.io/updates/releases/stable/GasFlowDriver-1.2.2.apk",
  apk_sha256: "a".repeat(64),
  apk_size_bytes: 52_000_000,
  release_date: "2026-12-19",
  changelog: ["teste"],
  mandatory: false,
};

function signedManifest(overrides: Partial<UpdateManifest> = {}): UpdateManifest {
  const manifest = { ...BASE, ...overrides };
  const signature = sign(
    "sha256",
    Buffer.from(canonicalManifestPayload(manifest), "utf8"),
    { key: privateKey, dsaEncoding: "der" },
  ).toString("base64");
  return {
    ...manifest,
    manifest_signature: { alg: "ECDSA-P256-SHA256", key_id: KEY_ID, signature },
  };
}

test("chave pública de produção embutida é EC P-256 SPKI válida e key_id definido", () => {
  assert.match(OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64, /^MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE/);
  assert.equal(OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64.length, 124);
  assert.ok(OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64.endsWith("=="));
  assert.equal(OTA_MANIFEST_KEY_ID, "ota-2027-1");
  assert.equal(REQUIRE_MANIFEST_SIGNATURE, false);
  // A chave embutida precisa derivar uma chave pública EC P-256 carregável.
  const key = createPublicKey({
    key: Buffer.from(OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64, "base64"),
    format: "der",
    type: "spki",
  });
  assert.equal(key.asymmetricKeyType, "ec");
  assert.equal(key.asymmetricKeyDetails?.namedCurve, "prime256v1");
});

test("manifesto assinado válido verifica", async () => {
  const decision = await evaluateManifestSignature(signedManifest(), nodeVerifier, CONFIG);
  assert.deepEqual(decision, { ok: true, status: "verified" });
});

test("assinatura adulterada é recusada", async () => {
  const manifest = signedManifest();
  const raw = Buffer.from(manifest.manifest_signature!.signature, "base64");
  raw[raw.length - 1] ^= 0xff;
  manifest.manifest_signature = {
    ...manifest.manifest_signature!,
    signature: raw.toString("base64"),
  };
  const decision = await evaluateManifestSignature(manifest, nodeVerifier, CONFIG);
  assert.deepEqual(decision, { ok: false, status: "signature_invalid" });
});

test("hash do APK trocado depois de assinar invalida a assinatura", async () => {
  const manifest = { ...signedManifest(), apk_sha256: "b".repeat(64) };
  const decision = await evaluateManifestSignature(manifest, nodeVerifier, CONFIG);
  assert.deepEqual(decision, { ok: false, status: "signature_invalid" });
});

test("url/version_code adulterados depois de assinar invalidam", async () => {
  for (const tampered of [
    { ...signedManifest(), version_code: 999 },
    { ...signedManifest(), apk_url: BASE.apk_url.replace("1.2.2", "9.9.9") },
    { ...signedManifest(), mandatory: true },
  ]) {
    const decision = await evaluateManifestSignature(tampered, nodeVerifier, CONFIG);
    assert.equal(decision.ok, false);
    assert.equal(decision.status, "signature_invalid");
  }
});

test("sem assinatura: legado aceito com flag desligada, recusado com flag ligada", async () => {
  assert.deepEqual(await evaluateManifestSignature(BASE, nodeVerifier, CONFIG), {
    ok: true,
    status: "legacy_unsigned",
  });
  assert.deepEqual(
    await evaluateManifestSignature(BASE, nodeVerifier, { ...CONFIG, requireSignature: true }),
    { ok: false, status: "signature_missing" },
  );
});

test("assinado sem chave configurada ou sem verificador é fail-closed", async () => {
  const manifest = signedManifest();
  assert.deepEqual(
    await evaluateManifestSignature(manifest, nodeVerifier, {
      publicKeySpkiBase64: "",
      keyId: "",
      requireSignature: false,
    }),
    { ok: false, status: "signature_unverifiable" },
  );
  assert.deepEqual(await evaluateManifestSignature(manifest, null, CONFIG), {
    ok: false,
    status: "signature_unverifiable",
  });
});

test("key_id diferente do embutido é recusado", async () => {
  const manifest = signedManifest();
  manifest.manifest_signature = { ...manifest.manifest_signature!, key_id: "outra-chave" };
  const decision = await evaluateManifestSignature(manifest, nodeVerifier, CONFIG);
  assert.deepEqual(decision, { ok: false, status: "key_id_mismatch" });
});

test("downgrade com assinatura válida continua bloqueado pelo anti-downgrade", async () => {
  const manifest = signedManifest({ version_code: 3, version_name: "1.2.0" });
  const decision = await evaluateManifestSignature(manifest, nodeVerifier, CONFIG);
  assert.equal(decision.ok, true); // assinatura boa…
  const evaluation = evaluateUpdate(manifest, {
    versionName: "1.2.1",
    versionCode: 4,
    runtimeVersion: "gasflow-rn076-1",
    channel: "stable",
  });
  assert.equal(evaluation.available, false); // …mas nunca rebaixa
  assert.equal(evaluation.reason, "downgrade_blocked");
});

test("parse preserva assinatura válida e invalida forma quebrada", () => {
  const ok = parseUpdateManifest(signedManifest());
  assert.equal(ok.ok, true);
  assert.equal(ok.manifest?.manifest_signature?.key_id, KEY_ID);

  const broken = parseUpdateManifest({
    ...BASE,
    manifest_signature: { alg: "none", key_id: KEY_ID, signature: "AAAA" },
  });
  assert.equal(broken.ok, false);
  assert.ok(broken.errors.includes("manifest_signature_invalid"));
});

function memoryStorage(): ManifestStorage {
  const data = new Map<string, string>();
  return {
    getItem: async (key) => data.get(key) ?? null,
    setItem: async (key, value) => {
      data.set(key, value);
    },
    removeItem: async (key) => {
      data.delete(key);
    },
  };
}

const CURRENT = {
  versionName: "1.2.1",
  versionCode: 4,
  runtimeVersion: "gasflow-rn076-1",
  channel: "stable" as const,
};

function fetchOf(payload: unknown): typeof fetch {
  return (async () => ({
    ok: true,
    status: 200,
    json: async () => payload,
  })) as unknown as typeof fetch;
}

test("checkForAppUpdate aceita assinado válido e expõe signatureStatus", async () => {
  const outcome = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(signedManifest()),
    storage: memoryStorage(),
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(outcome.status, "update");
  assert.equal(outcome.signatureStatus, "verified");
});

test("checkForAppUpdate recusa assinado adulterado (não cai para legado)", async () => {
  const tampered = { ...signedManifest(), apk_sha256: "c".repeat(64) };
  const outcome = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(tampered),
    storage: memoryStorage(),
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(outcome.status, "error");
  assert.equal(outcome.manifest, null);
  assert.match(outcome.error ?? "", /signature_invalid/);
});

test("checkForAppUpdate mantém legado sem assinatura (parque instalado)", async () => {
  const outcome = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(BASE),
    storage: memoryStorage(),
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(outcome.status, "update");
  assert.equal(outcome.signatureStatus, "legacy_unsigned");
});

// ── Revisão adversarial (Fase 4) ─────────────────────────────

test("alg trocado é recusado no evaluate mesmo sem passar pelo parse", async () => {
  const manifest = signedManifest();
  manifest.manifest_signature = {
    ...manifest.manifest_signature!,
    alg: "none" as never,
  };
  const decision = await evaluateManifestSignature(manifest, nodeVerifier, CONFIG);
  assert.deepEqual(decision, { ok: false, status: "signature_invalid" });
});

test("key_id embutido vazio não aceita key_id qualquer (rotação ambígua)", async () => {
  const decision = await evaluateManifestSignature(signedManifest(), nodeVerifier, {
    ...CONFIG,
    keyId: "",
  });
  assert.deepEqual(decision, { ok: false, status: "signature_unverifiable" });
});

test("chave pública malformada ou de outra curva nunca é válida", async () => {
  const p384 = generateKeyPairSync("ec", { namedCurve: "P-384" });
  const p384Spki = p384.publicKey.export({ type: "spki", format: "der" }).toString("base64");
  const manifest384 = { ...BASE };
  const sig384 = sign(
    "sha256",
    Buffer.from(canonicalManifestPayload(manifest384), "utf8"),
    { key: p384.privateKey, dsaEncoding: "der" },
  ).toString("base64");
  const signed384: UpdateManifest = {
    ...manifest384,
    manifest_signature: { alg: "ECDSA-P256-SHA256", key_id: KEY_ID, signature: sig384 },
  };
  for (const publicKeySpkiBase64 of ["   ", "AAAA", p384Spki]) {
    const decision = await evaluateManifestSignature(signed384, nodeVerifier, {
      ...CONFIG,
      publicKeySpkiBase64,
    });
    assert.equal(decision.ok, false, `chave ${publicKeySpkiBase64.slice(0, 12)}…`);
    assert.equal(decision.status, "signature_unverifiable");
  }
});

test("REQUIRE ligado + chave vazia recusa assinado e não-assinado", async () => {
  const config = { publicKeySpkiBase64: "", keyId: "", requireSignature: true };
  assert.equal((await evaluateManifestSignature(BASE, nodeVerifier, config)).ok, false);
  assert.equal((await evaluateManifestSignature(signedManifest(), nodeVerifier, config)).ok, false);
});

test("replay de manifesto assinado antigo não substitui cache mais novo", async () => {
  const storage = memoryStorage();
  const newer = signedManifest({ version_code: 9, version_name: "1.3.0" });
  const first = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(newer),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(first.manifest?.version_code, 9);
  // Replay: manifesto antigo, assinatura válida, mandatory — não pode
  // rebaixar a oferta nem sobrescrever o cache.
  const replay = signedManifest({ version_code: 5, mandatory: true, release_date: "2020-01-01" });
  const second = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(replay),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(second.manifest?.version_code, 9);
  assert.equal(second.source, "cache");
});

test("mesmo manifesto repetido (mesmo version_code e payload) é idempotente", async () => {
  const storage = memoryStorage();
  const manifest = signedManifest({ version_code: 9, version_name: "1.3.0" });
  const first = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(manifest),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(first.source, "network");
  assert.equal(first.manifest?.version_code, 9);

  const second = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(manifest),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(second.source, "network");
  assert.equal(second.manifest?.version_code, 9);
  assert.equal(second.signatureStatus, "verified");
});

test("mesmo version_code com conteúdo diferente é recusado (não sobrescreve cache)", async () => {
  const storage = memoryStorage();
  const accepted = signedManifest({ version_code: 9, version_name: "1.3.0" });
  const first = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(accepted),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(first.manifest?.apk_sha256, "a".repeat(64));

  // Assinado válido, mas mesmo version_code com outro APK (artefato diferente).
  const divergent = signedManifest({
    version_code: 9,
    version_name: "1.3.0",
    apk_sha256: "b".repeat(64),
  });
  const second = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(divergent),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(second.source, "cache");
  assert.equal(second.manifest?.apk_sha256, "a".repeat(64));
  assert.match(second.error ?? "", /mesmo version_code com conteúdo diferente/);
});

test("mesmo version_code não pode perder a assinatura de manifesto antes assinado", async () => {
  const storage = memoryStorage();
  const signed = signedManifest({ version_code: 9, version_name: "1.3.0" });
  await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(signed),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });

  // Mesmos campos de decisão, porém manifesto não-assinado (downgrade de
  // autenticidade) no mesmo version_code: recusado.
  const unsigned = { ...BASE, version_code: 9, version_name: "1.3.0" };
  const second = await checkForAppUpdate(CURRENT, {
    fetchFn: fetchOf(unsigned),
    storage,
    verifyManifestSignature: nodeVerifier,
    manifestSignatureConfig: CONFIG,
  });
  assert.equal(second.source, "cache");
  assert.equal(second.manifest?.version_code, 9);
  assert.match(second.error ?? "", /mesmo version_code com conteúdo diferente/);
});
