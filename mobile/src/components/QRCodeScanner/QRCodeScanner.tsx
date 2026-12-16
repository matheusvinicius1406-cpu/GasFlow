/**
 * QRCodeScanner — contrato de leitura óptica por adapter.
 *
 * O app **não** fixa biblioteca de câmera: o host injeta um
 * `QrScannerAdapter` (react-native-vision-camera, expo-camera, leitor
 * industrial...). Isso mantém a lógica de vinculação (`logic/qrPairing.ts`)
 * testável em Node e evita acoplar o bundle a um módulo nativo opcional.
 *
 * O arquivo anterior importava `useBarcodeScanner` de `react-native-camera` —
 * pacote que não existe no projeto — e por isso era inimportável. Esta versão
 * compila com apenas `react` + `react-native`.
 */

import React, { useEffect } from "react";
import { StyleSheet, Text, View } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";

export interface QrScannerAdapter {
  /** Inicia a câmera e devolve a função de limpeza. */
  start(onScan: (payload: string) => void): () => void;
}

interface Props {
  adapter: QrScannerAdapter | null;
  onScan: (payload: string) => void;
}

export const QRCodeScanner: React.FC<Props> = ({ adapter, onScan }) => {
  useEffect(() => {
    if (!adapter) return undefined;
    return adapter.start(onScan);
  }, [adapter, onScan]);

  if (!adapter) {
    return (
      <View style={styles.fallback} testID="qr-scanner-unavailable">
        <Text style={styles.title}>Leitor de câmera não instalado</Text>
        <Text style={styles.body}>
          Este build não inclui um módulo de câmera. Cole o conteúdo do QR Code no campo abaixo para
          concluir a vinculação.
        </Text>
      </View>
    );
  }

  return (
    <View style={styles.preview} testID="qr-scanner-preview">
      <Text style={styles.title}>Aponte para o QR Code</Text>
      <Text style={styles.body}>A leitura é automática. Não é necessário tocar na tela.</Text>
    </View>
  );
};

const styles = StyleSheet.create({
  preview: {
    borderRadius: radius.control,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceInset,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  fallback: {
    borderRadius: radius.control,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surfaceCard,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  title: {
    color: colors.foreground,
    fontSize: typography.body,
    fontWeight: "700",
    marginBottom: spacing.xs,
  },
  body: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
  },
});

export default QRCodeScanner;
