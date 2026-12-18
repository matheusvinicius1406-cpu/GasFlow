/**
 * ProofScreen — captura e envio de comprovante.
 *
 * Honestidade do fluxo (inalterada):
 * - a foto vem do app de câmera do aparelho (ACTION_IMAGE_CAPTURE), sem
 *   biblioteca de câmera de terceiros;
 * - a assinatura é desenhada na tela e rasterizada em PNG pelo módulo nativo;
 * - nada é enviado sem toque explícito em "Enviar";
 * - o servidor é a autoridade (Pillow, hash, 3 fotos / 1 assinatura, 409 após
 *   conclusão) e o app nunca diz "enviado" sem resposta 2xx.
 */

import React, { useCallback, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Image,
  PanResponder,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";

import Banner from "../components/ui/Banner";
import Button from "../components/ui/Button";
import GlassCard from "../components/ui/GlassCard";
import Glyph from "../components/ui/Glyph";
import Screen from "../components/ui/Screen";
import {
  captureErrorMessage,
  getProofCapture,
  type NativeCapturedProof,
  type SignaturePoint,
} from "../logic/proofCapture";
import {
  MAX_PHOTOS_PER_DELIVERY,
  MAX_SIGNATURES_PER_DELIVERY,
  canAttachProof,
  capturedProofError,
  toProofPick,
  type ProofKind,
} from "../logic/proofs";
import { useResponsive } from "../hooks/useResponsive";
import { colors, fonts, radius, spacing, typography } from "../theme";

interface Props {
  deliveryId: string;
  deliveryStatus: string;
  photoCount: number;
  signatureCount: number;
  uploading: boolean;
  error: string | null;
  success: string | null;
  onUpload: (kind: ProofKind, pick: { uri: string; name: string; type: string }) => Promise<void>;
  onClose: () => void;
}

const SIGNATURE_HEIGHT = 190;
const MAX_POINTS_PER_STROKE = 400;

export default function ProofScreen({
  deliveryId,
  deliveryStatus,
  photoCount,
  signatureCount,
  uploading,
  error,
  success,
  onUpload,
  onClose,
}: Props) {
  const responsive = useResponsive();
  const native = useMemo(() => getProofCapture(), []);
  const [photo, setPhoto] = useState<NativeCapturedProof | null>(null);
  const [strokes, setStrokes] = useState<SignaturePoint[][]>([]);
  const [localError, setLocalError] = useState<string | null>(null);
  const [capturing, setCapturing] = useState(false);
  const [padSize, setPadSize] = useState({ width: 0, height: 0 });

  const padRef = useRef<View>(null);
  const originRef = useRef({ x: 0, y: 0 });
  const currentStroke = useRef<SignaturePoint[]>([]);

  const measurePad = useCallback(() => {
    padRef.current?.measureInWindow((x, y, width, height) => {
      originRef.current = { x, y };
      setPadSize({ width, height });
    });
  }, []);

  const panic = (errorValue: unknown) => {
    setLocalError(captureErrorMessage(errorValue));
  };

  const takePhoto = useCallback(async () => {
    if (!native) {
      setLocalError("Captura indisponível neste build (módulo nativo ausente).");
      return;
    }
    setLocalError(null);
    setCapturing(true);
    try {
      const captured = await native.capturePhoto();
      const problem = capturedProofError("PHOTO", captured, photoCount, signatureCount);
      if (problem) {
        setLocalError(problem);
        return;
      }
      setPhoto(captured);
    } catch (errorValue) {
      panic(errorValue);
    } finally {
      setCapturing(false);
    }
  }, [native, photoCount, signatureCount]);

  const send = useCallback(
    async (kind: ProofKind, captured: NativeCapturedProof) => {
      const problem = capturedProofError(kind, captured, photoCount, signatureCount);
      if (problem) {
        setLocalError(problem);
        return;
      }
      setLocalError(null);
      try {
        await onUpload(kind, toProofPick(captured, kind));
        if (kind === "PHOTO") setPhoto(null);
        else setStrokes([]);
      } catch (errorValue) {
        setLocalError(captureErrorMessage(errorValue));
      }
    },
    [onUpload, photoCount, signatureCount],
  );

  const commitStroke = useCallback(() => {
    const stroke = currentStroke.current;
    currentStroke.current = [];
    if (stroke.length === 0) return;
    setStrokes((prev) => [...prev, stroke]);
  }, []);

  const responder = useMemo(
    () =>
      PanResponder.create({
        onStartShouldSetPanResponder: () => true,
        onMoveShouldSetPanResponder: () => true,
        onPanResponderGrant: (event) => {
          const { pageX, pageY } = event.nativeEvent;
          currentStroke.current = [
            { x: pageX - originRef.current.x, y: pageY - originRef.current.y },
          ];
        },
        onPanResponderMove: (event) => {
          const { pageX, pageY } = event.nativeEvent;
          const point = { x: pageX - originRef.current.x, y: pageY - originRef.current.y };
          const last = currentStroke.current[currentStroke.current.length - 1];
          if (last && Math.hypot(point.x - last.x, point.y - last.y) < 3) return;
          if (currentStroke.current.length >= MAX_POINTS_PER_STROKE) return;
          currentStroke.current = [...currentStroke.current, point];
          setStrokes((prev) => [...prev.slice(0, -1), [...currentStroke.current]]);
        },
        onPanResponderRelease: () => commitStroke(),
        onPanResponderTerminate: () => commitStroke(),
      }),
    [commitStroke],
  );

  const sendSignature = useCallback(async () => {
    if (!native) {
      setLocalError("Captura indisponível neste build (módulo nativo ausente).");
      return;
    }
    if (strokes.length === 0 || padSize.width < 32) {
      setLocalError("Assine na área branca antes de enviar.");
      return;
    }
    setLocalError(null);
    setCapturing(true);
    try {
      const rendered = await native.renderSignature({
        strokes,
        width: Math.round(padSize.width),
        height: Math.round(padSize.height),
        strokeWidth: 3,
      });
      await send("SIGNATURE", rendered);
    } catch (errorValue) {
      panic(errorValue);
    } finally {
      setCapturing(false);
    }
  }, [native, strokes, padSize, send]);

  const attachable = canAttachProof(deliveryStatus);
  const busy = uploading || capturing;
  const stacked = responsive.compact;

  return (
    <Screen scroll reserveNav={false}>
      <View style={styles.header}>
        <View style={styles.titleBadge}>
          <Glyph name="camera" size={20} color={colors.brand} />
        </View>
        <View style={styles.headerText}>
          <Text style={styles.title} allowFontScaling maxFontSizeMultiplier={1.2}>
            Comprovante da entrega
          </Text>
          <Text style={styles.subtitle}>
            Pedido {deliveryId}
            {attachable ? "" : " · esta entrega não aceita mais comprovante"}
          </Text>
        </View>
      </View>

      {!native ? (
        <View style={styles.bannerWrap}>
          <Banner tone="warning">
            A captura de comprovante não está disponível neste build. Atualize o aplicativo.
          </Banner>
        </View>
      ) : null}

      {error || localError ? (
        <View style={styles.bannerWrap}>
          <Banner tone="danger">{error ?? localError}</Banner>
        </View>
      ) : null}
      {success ? (
        <View style={styles.bannerWrap}>
          <Banner tone="success">{success}</Banner>
        </View>
      ) : null}

      <GlassCard style={styles.card}>
        <View style={styles.cardHead}>
          <Text style={styles.cardTitle}>Fotos</Text>
          <View style={styles.counter}>
            <Text style={styles.counterText}>
              {photoCount}/{MAX_PHOTOS_PER_DELIVERY}
            </Text>
          </View>
        </View>
        <Text style={styles.help}>
          A foto é tirada pelo app de câmera do aparelho. O servidor reduz, remove metadados e
          calcula o hash da imagem recebida.
        </Text>

        {photo ? (
          <View style={styles.previewBox}>
            <Image
              source={{ uri: photo.uri }}
              style={styles.preview}
              resizeMode="cover"
              accessible
              accessibilityLabel="Prévia da foto capturada para o comprovante"
            />
            <Text style={styles.photoMeta}>
              {photo.width ?? "?"}×{photo.height ?? "?"} px ·{" "}
              {photo.sizeBytes ? `${Math.round(photo.sizeBytes / 1024)} KB` : "tamanho desconhecido"}
            </Text>
          </View>
        ) : (
          <View style={styles.photoPlaceholder}>
            <Glyph name="camera" size={26} color={colors.mutedForeground} />
            <Text style={styles.photoPlaceholderText}>Nenhuma foto capturada</Text>
          </View>
        )}

        <View style={[styles.actions, stacked && styles.actionsStacked]}>
          <Button
            title={photo ? "Tirar outra foto" : "Tirar foto"}
            variant="glass"
            size="sm"
            onPress={() => void takePhoto()}
            disabled={busy || !attachable || !native || photoCount >= MAX_PHOTOS_PER_DELIVERY}
            loading={capturing && !photo}
            testID="proof-take-photo"
            style={styles.action}
          />
          <Button
            title="Enviar foto"
            size="sm"
            onPress={() => photo && void send("PHOTO", photo)}
            disabled={busy || !photo || !attachable}
            loading={uploading && Boolean(photo)}
            testID="proof-send-photo"
            style={styles.action}
          />
        </View>
      </GlassCard>

      <GlassCard style={styles.card}>
        <View style={styles.cardHead}>
          <Text style={styles.cardTitle}>Assinatura</Text>
          <View style={styles.counter}>
            <Text style={styles.counterText}>
              {signatureCount}/{MAX_SIGNATURES_PER_DELIVERY}
            </Text>
          </View>
        </View>
        <Text style={styles.help}>Peça para o cliente assinar com o dedo na área branca.</Text>

        <View
          ref={padRef}
          onLayout={measurePad}
          style={styles.pad}
          testID="proof-signature-pad"
          accessible
          accessibilityLabel="Área de assinatura do cliente"
          accessibilityHint="Peça para o cliente assinar com o dedo. Depois toque em Enviar assinatura."
          {...responder.panHandlers}
        >
          {strokes.flatMap((stroke, strokeIndex) =>
            stroke.map((point, pointIndex) => (
              <View
                key={`${strokeIndex}-${pointIndex}`}
                pointerEvents="none"
                style={[styles.dot, { left: point.x - 2, top: point.y - 2 }]}
              />
            )),
          )}
          {strokes.length === 0 ? (
            <View style={styles.padHintWrap}>
              <Glyph name="pen" size={20} color={colors.surfaceMuted} />
              <Text style={styles.padHint}>assine aqui</Text>
            </View>
          ) : null}
        </View>

        <View style={[styles.actions, stacked && styles.actionsStacked]}>
          <Button
            title="Limpar"
            variant="ghost"
            size="sm"
            onPress={() => setStrokes([])}
            disabled={busy || strokes.length === 0}
            style={styles.action}
          />
          <Button
            title="Enviar assinatura"
            size="sm"
            onPress={() => void sendSignature()}
            disabled={busy || strokes.length === 0 || !attachable || signatureCount >= 1}
            loading={uploading && strokes.length > 0}
            testID="proof-send-signature"
            style={styles.action}
          />
        </View>
      </GlassCard>

      {uploading ? (
        <View style={styles.uploadingRow}>
          <ActivityIndicator color={colors.brand} />
          <Text style={styles.help}>Enviando comprovante…</Text>
        </View>
      ) : null}

      <Button title="Voltar para a entrega" variant="secondary" onPress={onClose} />

      <Text style={styles.footer}>
        A captura fica no aparelho até o envio confirmado. Sem conexão, mantenha a tela aberta e
        toque em Enviar novamente.
      </Text>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: "row", gap: spacing.md, alignItems: "center", marginBottom: spacing.lg },
  titleBadge: {
    width: 44,
    height: 44,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.brandBorder,
    backgroundColor: colors.brandSoft,
    alignItems: "center",
    justifyContent: "center",
  },
  headerText: { flex: 1 },
  title: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h2,
    fontWeight: "800",
  },
  subtitle: { color: colors.mutedForeground, fontSize: typography.caption, marginTop: 2 },
  bannerWrap: { marginHorizontal: -spacing.lg, marginBottom: spacing.md },
  card: { padding: spacing.lg, marginBottom: spacing.md },
  cardHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  cardTitle: { color: colors.foreground, fontSize: typography.h3, fontWeight: "700" },
  counter: {
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.full,
    paddingHorizontal: spacing.sm + 2,
    paddingVertical: 2,
  },
  counterText: { color: colors.mutedForeground, fontSize: typography.micro, fontWeight: "800" },
  help: { color: colors.mutedForeground, fontSize: typography.caption, lineHeight: 18, marginTop: spacing.xs },
  previewBox: { marginTop: spacing.md, gap: spacing.xs },
  preview: {
    width: "100%",
    height: 190,
    borderRadius: radius.lg,
    backgroundColor: colors.surfaceMuted,
  },
  photoMeta: { color: colors.mutedForeground, fontSize: typography.micro },
  photoPlaceholder: {
    marginTop: spacing.md,
    height: 120,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderStyle: "dashed",
    borderColor: colors.border,
    backgroundColor: colors.surfaceInset,
    alignItems: "center",
    justifyContent: "center",
    gap: spacing.sm,
  },
  photoPlaceholderText: { color: colors.mutedForeground, fontSize: typography.caption },
  actions: { flexDirection: "row", gap: spacing.sm, marginTop: spacing.md },
  actionsStacked: { flexDirection: "column" },
  action: { flex: 1 },
  pad: {
    height: SIGNATURE_HEIGHT,
    backgroundColor: colors.white,
    borderRadius: radius.lg,
    marginTop: spacing.md,
    overflow: "hidden",
    justifyContent: "center",
    alignItems: "center",
    borderWidth: 1,
    borderColor: colors.white,
  },
  padHintWrap: { alignItems: "center", gap: spacing.xs },
  padHint: { color: colors.surfaceMuted, fontSize: typography.bodySm },
  dot: { position: "absolute", width: 4, height: 4, borderRadius: 2, backgroundColor: colors.background },
  uploadingRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginBottom: spacing.md },
  footer: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
    marginTop: spacing.lg,
    textAlign: "center",
  },
});
