/**
 * manifestSignature — autenticidade do manifesto OTA (Onda 2).
 *
 * Até a Onda 1 a autenticidade do manifesto repousava só em HTTPS/pinagem:
 * o SHA-256 prova que o APK é o que o manifesto anuncia, mas nada provava
 * que o manifesto veio do dono. Este módulo fecha isso com assinatura
 * assimétrica sobre os campos de segurança do manifesto:
 *
 *   manifest_signature: { alg: "ECDSA-P256-SHA256", key_id, signature }
 *
 * - Algoritmo: ECDSA P-256 + SHA-256, assinatura DER em base64. Escolhido
 *   porque verifica em qualquer Android suportado via `java.security`
 *   (Ed25519 só existe a partir da API 33) e assina com Node `crypto`
 *   padrão no script de release — nenhuma dependência nova.
 * - A chave PRIVADA nunca entra no repo nem no APK: vive com o dono e só
 *   é usada por `scripts/sign-manifest.mjs` na hora de publicar.
 * - A chave PÚBLICA (SPKI DER em base64) é a constante abaixo.
 *
 * POLÍTICA (transição sem quebrar o parque instalado):
 * - Manifesto SEM assinatura + `REQUIRE_MANIFEST_SIGNATURE=false`
 *   (estado atual, sem chave do dono): comportamento legado — aceito,
 *   autenticidade continua sendo HTTPS/pinagem + SHA-256 + certificado
 *   do APK. É o comportamento documentado até o dono gerar o par.
 * - Manifesto COM assinatura: verificação é OBRIGATÓRIA e fail-closed.
 *   Assinatura presente mas chave pública não configurada, verificador
 *   indisponível ou assinatura inválida ⇒ manifesto recusado. Nunca
 *   tratar "assinado mas não verificável" como legado.
 * - Depois que o dono embutir a chave pública e publicar manifestos
 *   assinados por um ciclo, ele liga `REQUIRE_MANIFEST_SIGNATURE=true`
 *   num release seguinte: aí manifesto sem assinatura também é recusado.
 *
 * Módulo puro: a verificação criptográfica é injetada (nativo Kotlin no
 * app — Hermes não tem WebCrypto garantido; Node `crypto` nos testes e
 * nos scripts). Aqui vivem canonicalização e política, testáveis.
 */

import type { UpdateManifest } from "./updateManifest.ts";

export const MANIFEST_SIGNATURE_ALG = "ECDSA-P256-SHA256" as const;

/**
 * Chave pública do dono (SPKI DER, base64) — SUBSTITUIR ao gerar o par.
 *
 * Vazia = nenhuma chave configurada ainda: manifesto assinado é recusado
 * (fail-closed) e manifesto legado segue o caminho atual. NÃO colocar
 * chave de teste aqui: ela viraria confiança de produção silenciosa.
 * Passo a passo do dono: `mobile/docs/OTA-ASSINATURA-E-RELAY.md`.
 */
export const OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64 = "";

/** Identificador da chave embutida (rotação futura: key_id novo + chave nova). */
export const OTA_MANIFEST_KEY_ID = "";

/**
 * Ligar (`true`) só num release DEPOIS que os manifestos publicados já
 * estiverem assinados e a chave pública acima estiver embutida.
 */
export const REQUIRE_MANIFEST_SIGNATURE = false;

export interface ManifestSignature {
  alg: typeof MANIFEST_SIGNATURE_ALG;
  key_id: string;
  /** Assinatura ECDSA DER em base64 (padrão, com padding). */
  signature: string;
}

export interface ManifestSignatureConfig {
  publicKeySpkiBase64: string;
  keyId: string;
  requireSignature: boolean;
}

export const DEFAULT_SIGNATURE_CONFIG: ManifestSignatureConfig = {
  publicKeySpkiBase64: OTA_MANIFEST_PUBLIC_KEY_SPKI_BASE64,
  keyId: OTA_MANIFEST_KEY_ID,
  requireSignature: REQUIRE_MANIFEST_SIGNATURE,
};

/**
 * Verificador injetado: devolve true só se a assinatura DER (base64)
 * confere sobre o payload canônico com a chave pública SPKI (base64).
 * Deve devolver false (nunca lançar) para entrada malformada.
 */
export type ManifestSignatureVerifier = (
  canonicalPayload: string,
  signatureBase64: string,
  publicKeySpkiBase64: string,
) => Promise<boolean>;

export type ManifestSignatureStatus =
  | "verified"
  | "legacy_unsigned"
  | "signature_missing"
  | "signature_invalid"
  | "signature_unverifiable"
  | "key_id_mismatch";

export interface ManifestSignatureDecision {
  /** Pode seguir para avaliação/instalação. */
  ok: boolean;
  status: ManifestSignatureStatus;
}

const BASE64 = /^[A-Za-z0-9+/]+={0,2}$/;

/** Valida a forma do campo `manifest_signature` (não a criptografia). */
export function parseManifestSignature(raw: unknown): ManifestSignature | null {
  if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return null;
  const record = raw as Record<string, unknown>;
  if (record.alg !== MANIFEST_SIGNATURE_ALG) return null;
  if (typeof record.key_id !== "string" || record.key_id.length === 0 || record.key_id.length > 64) {
    return null;
  }
  if (
    typeof record.signature !== "string" ||
    record.signature.length < 40 ||
    record.signature.length > 512 ||
    !BASE64.test(record.signature)
  ) {
    return null;
  }
  return {
    alg: MANIFEST_SIGNATURE_ALG,
    key_id: record.key_id,
    signature: record.signature,
  };
}

/**
 * Payload canônico assinado: todos os campos de decisão do manifesto
 * (inclusive `apk_sha256`, `apk_url`, `version_code` e changelog), em
 * JSON com chaves ordenadas e prefixo de domínio/versionamento. Qualquer
 * adulteração pós-assinatura — inclusive trocar o hash do APK — muda o
 * payload e invalida a assinatura. O script de assinatura usa ESTA
 * função (importa do app), então assinante e verificador nunca divergem.
 */
export function canonicalManifestPayload(manifest: UpdateManifest): string {
  const fields: Record<string, unknown> = {
    schema_version: manifest.schema_version,
    application_id: manifest.application_id,
    channel: manifest.channel,
    version_name: manifest.version_name,
    version_code: manifest.version_code,
    minimum_supported_version_code: manifest.minimum_supported_version_code,
    runtime_version: manifest.runtime_version,
    apk_url: manifest.apk_url,
    apk_sha256: manifest.apk_sha256,
    apk_size_bytes: manifest.apk_size_bytes,
    release_date: manifest.release_date,
    changelog: manifest.changelog,
    mandatory: manifest.mandatory,
    minimum_supported_android: manifest.minimum_supported_android ?? null,
  };
  const sorted: Record<string, unknown> = {};
  for (const key of Object.keys(fields).sort()) sorted[key] = fields[key];
  return `gasflow-ota-manifest-v1\n${JSON.stringify(sorted)}`;
}

/**
 * Política de aceitação do manifesto quanto à assinatura.
 *
 * Anti-downgrade NÃO mora aqui: continua em `evaluateUpdate`/
 * `verifyDownloadedApk` e vale igual para manifesto assinado válido —
 * assinatura boa não autoriza rebaixar version_code.
 */
export async function evaluateManifestSignature(
  manifest: UpdateManifest,
  verifier: ManifestSignatureVerifier | null | undefined,
  config: ManifestSignatureConfig = DEFAULT_SIGNATURE_CONFIG,
): Promise<ManifestSignatureDecision> {
  const signature = manifest.manifest_signature;

  if (!signature) {
    return config.requireSignature
      ? { ok: false, status: "signature_missing" }
      : { ok: true, status: "legacy_unsigned" };
  }

  // Assinado: fail-closed em qualquer elo que falte.
  if (!config.publicKeySpkiBase64 || !verifier) {
    return { ok: false, status: "signature_unverifiable" };
  }
  if (config.keyId && signature.key_id !== config.keyId) {
    return { ok: false, status: "key_id_mismatch" };
  }
  let valid = false;
  try {
    valid = await verifier(
      canonicalManifestPayload(manifest),
      signature.signature,
      config.publicKeySpkiBase64,
    );
  } catch {
    valid = false;
  }
  return valid
    ? { ok: true, status: "verified" }
    : { ok: false, status: "signature_invalid" };
}
