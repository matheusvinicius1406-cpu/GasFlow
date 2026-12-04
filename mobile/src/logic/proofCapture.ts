/**
 * proofCapture — ponte para o módulo Kotlin `GasFlowProofCapture`.
 *
 * Por que nativo: o app não usa biblioteca de câmera de terceiros (custo,
 * licença e risco de build). Foto = app de câmera do aparelho via
 * `ACTION_IMAGE_CAPTURE` com FileProvider; assinatura = traços desenhados no
 * RN (PanResponder) rasterizados em PNG pelo Kotlin. Zero dependência nova.
 *
 * Sem o módulo (build antigo/teste), `getProofCapture()` devolve `null` e a
 * tela informa que a captura não está disponível — nunca finge que enviou.
 */

import { NativeModules } from "react-native";

/** Resultado da captura nativa (mesmo formato de `CapturedProofFile`). */
export interface NativeCapturedProof {
  uri: string;
  path?: string;
  name?: string;
  mimeType?: string;
  sizeBytes?: number;
  width?: number;
  height?: number;
}

export interface SignaturePoint {
  x: number;
  y: number;
}

export interface NativeProofModule {
  capturePhoto: () => Promise<NativeCapturedProof>;
  renderSignature: (options: {
    strokes: SignaturePoint[][];
    width: number;
    height: number;
    strokeWidth?: number;
  }) => Promise<NativeCapturedProof>;
  clearCache: () => Promise<boolean>;
}

export const PROOF_MODULE_NAME = "GasFlowProofCapture";

export function getProofCapture(
  modules: Record<string, unknown> | null | undefined = NativeModules as unknown as Record<string, unknown>,
): NativeProofModule | null {
  const candidate = modules?.[PROOF_MODULE_NAME] as Partial<NativeProofModule> | undefined;
  if (
    !candidate ||
    typeof candidate.capturePhoto !== "function" ||
    typeof candidate.renderSignature !== "function"
  ) {
    return null;
  }
  return {
    capturePhoto: () => candidate.capturePhoto!(),
    renderSignature: (options) => candidate.renderSignature!(options),
    clearCache: async () => {
      try {
        return Boolean(await candidate.clearCache?.());
      } catch {
        return false;
      }
    },
  };
}

/** Mensagem legível para o erro do módulo (nunca inclui caminho/segredo). */
export function captureErrorMessage(error: unknown): string {
  const code = (error as { code?: string } | null)?.code;
  if (code === "E_CANCELLED") return "Captura cancelada.";
  if (code === "E_NO_CAMERA") return "Este aparelho não tem app de câmera disponível.";
  if (code === "E_NO_ACTIVITY") return "A tela de captura não está ativa. Tente novamente.";
  if (code === "E_EMPTY") return "Assine antes de enviar.";
  if (code === "E_INVALID_SIZE") return "Área de assinatura não medida ainda. Tente novamente.";
  if (code === "E_BUSY") return "Já existe uma captura em andamento.";
  const message = (error as { message?: string } | null)?.message;
  return message && message.trim() ? message : "Não foi possível capturar o comprovante.";
}
