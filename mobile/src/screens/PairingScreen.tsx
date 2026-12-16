/**
 * PairingScreen — vinculação do aparelho por QR Code (D2).
 *
 * Fluxo: o painel administrativo gera o QR; o entregador lê o código (ou cola
 * o conteúdo, quando o build não tem módulo de câmera) e o app troca o payload
 * por uma sessão DRIVER no backend (`POST /auth/challenge/consume`).
 *
 * A validação local do formato acontece antes de qualquer chamada de rede.
 */

import React, { useCallback, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import Button from "../components/ui/Button";
import Card from "../components/ui/Card";
import Input from "../components/ui/Input";
import { QRCodeScanner, type QrScannerAdapter } from "../components/QRCodeScanner/QRCodeScanner";
import { parsePairingPayload } from "../logic/qrPairing.ts";
import { colors, fonts, spacing, typography } from "../theme";

interface Props {
  /** Recebe o payload já validado e completa a vinculação. */
  onSubmit: (payload: string) => Promise<void>;
  onCancel: () => void;
  /** Opcional: adapter de câmera fornecido pelo host. */
  scannerAdapter?: QrScannerAdapter | null;
}

export default function PairingScreen({ onSubmit, onCancel, scannerAdapter = null }: Props) {
  const [payload, setPayload] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const submit = useCallback(
    async (raw: string) => {
      setError(null);
      const value = raw.trim();
      if (!parsePairingPayload(value)) {
        setError("QR Code inválido ou expirado. Gere um novo no painel e tente novamente.");
        return;
      }
      setLoading(true);
      try {
        await onSubmit(value);
      } catch (err) {
        setError(err instanceof Error && err.message ? err.message : "Não foi possível vincular o aparelho.");
      } finally {
        setLoading(false);
      }
    },
    [onSubmit],
  );

  const onScan = useCallback(
    (scanned: string) => {
      setPayload(scanned);
      void submit(scanned);
    },
    [submit],
  );

  return (
    <Card>
      <Text style={styles.title}>Vincular este aparelho</Text>
      <Text style={styles.subtitle}>
        No painel administrativo, abra o cadastro do entregador e gere o QR Code de vinculação. Ele
        vale por 2 minutos e só pode ser usado uma vez.
      </Text>

      <QRCodeScanner adapter={scannerAdapter} onScan={onScan} />

      <Input
        label="Conteúdo do QR Code"
        value={payload}
        onChangeText={(text) => {
          setPayload(text);
          setError(null);
        }}
        placeholder="GASFLOW_DRIVER_PAIR_V1:..."
        autoCapitalize="none"
        autoCorrect={false}
        error={error}
      />

      <View style={styles.actions}>
        <Button
          title="Vincular aparelho"
          onPress={() => void submit(payload)}
          loading={loading}
          disabled={loading || payload.trim().length === 0}
        />
        <Button title="Voltar" variant="ghost" onPress={onCancel} disabled={loading} />
      </View>
    </Card>
  );
}

const styles = StyleSheet.create({
  title: {
    fontFamily: fonts.display,
    color: colors.foreground,
    fontSize: typography.h3,
    fontWeight: "700",
    marginBottom: spacing.xs,
  },
  subtitle: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    lineHeight: 18,
    marginBottom: spacing.md,
  },
  actions: {
    gap: spacing.sm,
  },
});
