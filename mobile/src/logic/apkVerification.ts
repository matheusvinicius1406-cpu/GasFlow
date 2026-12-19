/**
 * apkVerification — checagens de integridade antes de pedir a instalação.
 *
 * O download (Kotlin) devolve o que conseguiu inspecionar do arquivo; aqui a
 * decisão é pura e testável. O Android continua sendo a autoridade final da
 * assinatura no momento da instalação — esta camada evita entregar ao sistema
 * um arquivo que já sabemos estar errado.
 */

import type { UpdateManifest } from "./updateManifest.ts";
import { isValidSha256, normalizeSha256 } from "./updateManifest.ts";

export interface ApkInspection {
  fileSizeBytes: number;
  sha256: string;
  applicationId: string;
  versionCode: number;
  versionName: string;
  /** SHA-256 do certificado que assinou o APK baixado. */
  signerSha256: string;
}

export type ApkVerificationError =
  | "size_mismatch"
  | "download_incomplete"
  | "sha256_missing"
  | "sha256_mismatch"
  | "sha256_invalid"
  | "downgrade_blocked"
  | "application_id_mismatch"
  | "version_code_mismatch"
  | "version_name_mismatch"
  | "signer_mismatch"
  | "signer_invalid";

export interface ApkVerificationResult {
  ok: boolean;
  errors: ApkVerificationError[];
}

/**
 * Compara o APK baixado com o manifesto e com o certificado do app instalado.
 *
 * `installedSignerSha256` vem do próprio pacote em execução; se o APK baixado
 * tiver outro certificado, o Android rejeitaria a instalação e o usuário
 * perderia o download — então bloqueamos antes.
 */
export function verifyDownloadedApk(
  manifest: UpdateManifest,
  inspection: ApkInspection,
  installedSignerSha256: string,
  installedVersionCode?: number,
): ApkVerificationResult {
  const errors: ApkVerificationError[] = [];

  // Download interrompido/corrompido: menor que o anunciado nunca instala.
  // Maior também não (outro arquivo), mas é divergência, não interrupção.
  if (
    !Number.isFinite(inspection.fileSizeBytes) ||
    inspection.fileSizeBytes <= 0 ||
    inspection.fileSizeBytes < manifest.apk_size_bytes
  ) {
    errors.push("download_incomplete");
  } else if (inspection.fileSizeBytes !== manifest.apk_size_bytes) {
    errors.push("size_mismatch");
  }

  // SHA-256 é obrigatório: ausente (manifesto/servidor antigo sem o campo,
  // ou inspeção que não calculou) bloqueia igual a divergente — nunca é
  // tratado como "sem verificação".
  const expected = normalizeSha256(manifest.apk_sha256 ?? "");
  const actual = normalizeSha256(inspection.sha256 ?? "");
  if (!(manifest.apk_sha256 ?? "").trim() || !(inspection.sha256 ?? "").trim()) {
    errors.push("sha256_missing");
  } else if (!isValidSha256(expected) || !isValidSha256(actual)) {
    errors.push("sha256_invalid");
  } else if (expected !== actual) {
    errors.push("sha256_mismatch");
  }

  // Anti-downgrade na borda da instalação (defesa em profundidade além de
  // evaluateUpdate): versão menor OU igual à instalada nunca instala por
  // este caminho. Sem regra explícita de rollback, não há exceção.
  if (
    installedVersionCode !== undefined &&
    Number.isInteger(installedVersionCode) &&
    inspection.versionCode <= installedVersionCode
  ) {
    errors.push("downgrade_blocked");
  }

  if (inspection.applicationId !== manifest.application_id) {
    errors.push("application_id_mismatch");
  }
  if (inspection.versionCode !== manifest.version_code) {
    errors.push("version_code_mismatch");
  }
  if (inspection.versionName !== manifest.version_name) {
    errors.push("version_name_mismatch");
  }

  const installed = normalizeSha256(installedSignerSha256);
  const downloaded = normalizeSha256(inspection.signerSha256);
  if (!isValidSha256(installed) || !isValidSha256(downloaded)) {
    errors.push("signer_invalid");
  } else if (installed !== downloaded) {
    errors.push("signer_mismatch");
  }

  return { ok: errors.length === 0, errors };
}

/** Mensagem curta para a UI (não expõe detalhes internos). */
export function describeApkError(error: ApkVerificationError): string {
  switch (error) {
    case "size_mismatch":
    case "download_incomplete":
      return "O arquivo baixado está incompleto.";
    case "sha256_missing":
      return "Não foi possível confirmar a integridade do arquivo baixado.";
    case "downgrade_blocked":
      return "Esta versão não é mais nova que a instalada.";
    case "sha256_mismatch":
    case "sha256_invalid":
      return "O arquivo baixado foi corrompido ou adulterado.";
    case "application_id_mismatch":
      return "O pacote baixado não é o GasFlow.";
    case "version_code_mismatch":
    case "version_name_mismatch":
      return "A versão baixada não é a anunciada.";
    case "signer_mismatch":
    case "signer_invalid":
      return "A assinatura do pacote não confere com a instalação atual.";
    default:
      return "Não foi possível validar o pacote.";
  }
}
