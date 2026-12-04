/**
 * Comprovantes — validação no cliente antes de gastar rede.
 *
 * O servidor é a autoridade (decodifica a imagem, re-codifica e calcula o
 * SHA-256). Aqui só evitamos enviar algo obviamente inválido e mantemos os
 * limites iguais aos do backend, para a mensagem ser imediata e honesta.
 */

export const MAX_PHOTO_BYTES = 6 * 1024 * 1024;
export const MAX_PHOTOS_PER_DELIVERY = 3;
export const MAX_SIGNATURES_PER_DELIVERY = 1;

export type ProofKind = "PHOTO" | "SIGNATURE";

export interface ProofCandidate {
  kind: ProofKind;
  sizeBytes?: number;
  mimeType?: string;
  existingPhotos?: number;
  existingSignatures?: number;
}

const ALLOWED_MIME = new Set(["image/jpeg", "image/png", "image/webp"]);

/** Motivo legível de recusa, ou `null` quando o candidato pode ser enviado. */
export function proofCandidateError(candidate: ProofCandidate): string | null {
  const { kind } = candidate;
  if (kind !== "PHOTO" && kind !== "SIGNATURE") return "Tipo de comprovante inválido.";

  if (typeof candidate.sizeBytes === "number") {
    if (candidate.sizeBytes <= 0) return "Arquivo vazio.";
    if (candidate.sizeBytes > MAX_PHOTO_BYTES) return "Arquivo acima de 6 MB.";
  }
  if (candidate.mimeType && !ALLOWED_MIME.has(candidate.mimeType)) {
    return "Formato não aceito (use JPEG, PNG ou WebP).";
  }

  const photos = Math.max(0, candidate.existingPhotos ?? 0);
  const signatures = Math.max(0, candidate.existingSignatures ?? 0);
  if (kind === "PHOTO" && photos >= MAX_PHOTOS_PER_DELIVERY) {
    return `Limite de ${MAX_PHOTOS_PER_DELIVERY} fotos por entrega atingido.`;
  }
  if (kind === "SIGNATURE" && signatures >= MAX_SIGNATURES_PER_DELIVERY) {
    return "Esta entrega já tem assinatura.";
  }
  return null;
}

export function proofKindLabel(kind: ProofKind): string {
  return kind === "PHOTO" ? "Foto" : "Assinatura";
}

/** Arquivo devolvido pela captura nativa (foto do app de câmera ou assinatura). */
export interface CapturedProofFile {
  uri: string;
  name?: string;
  mimeType?: string;
  sizeBytes?: number;
  width?: number;
  height?: number;
}

/** Nome/mime do multipart. A extensão segue o tipo real informado pela captura. */
export function toProofPick(
  file: CapturedProofFile,
  kind: ProofKind,
): { uri: string; name: string; type: string } {
  const mime = file.mimeType ?? (kind === "SIGNATURE" ? "image/png" : "image/jpeg");
  const ext = mime === "image/png" ? "png" : mime === "image/webp" ? "webp" : "jpg";
  return {
    uri: file.uri,
    name: file.name && file.name.trim() ? file.name : `${kind.toLowerCase()}.${ext}`,
    type: mime,
  };
}

/** Valida o arquivo capturado com os mesmos limites do envio. */
export function capturedProofError(
  kind: ProofKind,
  file: CapturedProofFile | null | undefined,
  existingPhotos = 0,
  existingSignatures = 0,
): string | null {
  if (!file || !file.uri) return "Nenhum arquivo capturado.";
  return proofCandidateError({
    kind,
    sizeBytes: file.sizeBytes,
    mimeType: file.mimeType,
    existingPhotos,
    existingSignatures,
  });
}

/**
 * O comprovante só é oferecido em estados em que faz sentido anexar prova.
 * Entrega já concluída/falha é bloqueada também no servidor (409).
 */
export function canAttachProof(status: string): boolean {
  return ["ASSIGNED", "DISPATCHED", "EN_ROUTE", "ARRIVED"].includes(status);
}
