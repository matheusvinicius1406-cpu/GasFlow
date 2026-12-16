/**
 * AssistantScreen — assistente de IA do entregador.
 *
 * A tela só conversa com `onSend`, que o contêiner liga ao backend central
 * (`POST /ai/chat`). Nenhum provedor é chamado pelo aplicativo.
 *
 * O assistente é opcional: se a conexão cair, a última conversa continua
 * visível e o envio é bloqueado com aviso — não há fila offline para chat
 * (mensagem de IA não é operação de entrega e não deve ser reenviada depois).
 */

import React, { useCallback, useRef, useState } from "react";
import {
  ActivityIndicator,
  FlatList,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import Banner from "../components/ui/Banner";
import Button from "../components/ui/Button";
import EmptyState from "../components/ui/EmptyState";
import Glyph from "../components/ui/Glyph";
import { colors, fonts, radius, spacing, typography } from "../theme";

export interface AssistantMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
}

interface Props {
  onSend: (message: string, conversationId: string | null) => Promise<{
    message: string;
    error: string | null;
    conversation_id: string | null;
  }>;
  /** Sem conexão o envio fica bloqueado; o histórico local permanece. */
  offline?: boolean;
}

let nextId = 0;
function messageId(prefix: string): string {
  nextId += 1;
  return `${prefix}-${Date.now()}-${nextId}`;
}

export default function AssistantScreen({ onSend, offline = false }: Props) {
  const insets = useSafeAreaInsets();
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const conversationId = useRef<string | null>(null);

  const send = useCallback(async () => {
    const text = draft.trim();
    if (!text || busy || offline) return;

    setBusy(true);
    setError(null);
    setMessages((prev) => [...prev, { id: messageId("user"), role: "user", text }]);
    setDraft("");

    try {
      const reply = await onSend(text, conversationId.current);
      conversationId.current = reply.conversation_id ?? conversationId.current;
      if (reply.error) {
        setError(reply.error);
        return;
      }
      if (!reply.message || !reply.message.trim()) {
        setError("O assistente não retornou uma resposta. Tente novamente.");
        return;
      }
      setMessages((prev) => [
        ...prev,
        { id: messageId("assistant"), role: "assistant", text: reply.message },
      ]);
    } catch {
      setError("Não foi possível falar com o assistente agora. Tente novamente.");
    } finally {
      setBusy(false);
    }
  }, [draft, busy, offline, onSend]);

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      {offline ? (
        <View style={styles.bannerWrap}>
          <Banner tone="warning">Sem conexão — o assistente precisa do servidor.</Banner>
        </View>
      ) : null}
      {error ? (
        <View style={styles.bannerWrap}>
          <Banner tone="danger">{error}</Banner>
        </View>
      ) : null}

      <FlatList
        data={messages}
        keyExtractor={(item) => item.id}
        style={styles.listView}
        contentContainerStyle={styles.list}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
        ListEmptyComponent={
          <EmptyState
            glyph="bot"
            tone="brand"
            title="Assistente GasFlow"
            message="Pergunte sobre suas entregas, rota ou pedidos. As respostas vêm do servidor do depósito."
          />
        }
        renderItem={({ item }) => (
          <View
            style={[
              styles.bubble,
              item.role === "user" ? styles.bubbleUser : styles.bubbleAssistant,
            ]}
            testID={`assistant-message-${item.role}`}
          >
            {item.role === "assistant" ? (
              <View style={styles.senderRow}>
                <Glyph name="bot" size={14} color={colors.brand} />
                <Text style={styles.sender}>Assistente</Text>
              </View>
            ) : null}
            <Text style={styles.bubbleText}>{item.text}</Text>
          </View>
        )}
        ListFooterComponent={
          busy ? (
            <View
              style={[styles.bubble, styles.bubbleAssistant, styles.busyBubble]}
              accessibilityLiveRegion="polite"
              testID="assistant-busy"
            >
              <ActivityIndicator size="small" color={colors.brand} />
              <Text style={styles.busyText}>Assistente respondendo…</Text>
            </View>
          ) : null
        }
      />

      <View style={[styles.composer, { paddingBottom: Math.max(insets.bottom, spacing.md) }]}>
        <TextInput
          value={draft}
          onChangeText={setDraft}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          placeholder="Escreva sua mensagem"
          placeholderTextColor={colors.faint}
          style={[styles.input, focused && styles.inputFocused]}
          multiline
          maxLength={2000}
          editable={!busy}
          testID="assistant-input"
          accessibilityLabel="Mensagem para o assistente"
          allowFontScaling
          maxFontSizeMultiplier={1.25}
        />
        <Button
          title="Enviar"
          onPress={() => void send()}
          loading={busy}
          disabled={busy || offline || draft.trim().length === 0}
          fullWidth={false}
          size="sm"
          testID="assistant-send"
          accessibilityLabel="Enviar mensagem ao assistente"
        />
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  bannerWrap: { paddingTop: spacing.xs },
  listView: { flex: 1 },
  list: {
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.lg,
    paddingBottom: spacing.lg,
    gap: spacing.sm,
    flexGrow: 1,
  },
  bubble: {
    maxWidth: "86%",
    borderRadius: radius.lg,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm + 2,
    borderWidth: 1,
  },
  bubbleUser: {
    alignSelf: "flex-end",
    backgroundColor: colors.brandSoft,
    borderColor: colors.brandBorder,
    borderBottomRightRadius: 6,
  },
  bubbleAssistant: {
    alignSelf: "flex-start",
    backgroundColor: colors.surfaceCard,
    borderColor: colors.border,
    borderBottomLeftRadius: 6,
  },
  senderRow: { flexDirection: "row", alignItems: "center", gap: 5, marginBottom: spacing.xs },
  sender: { color: colors.brand, fontSize: typography.micro, fontWeight: "700" },
  bubbleText: {
    color: colors.foreground,
    fontSize: typography.body,
    lineHeight: 21,
  },
  busyBubble: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    paddingVertical: spacing.md,
  },
  busyText: { color: colors.mutedForeground, fontSize: typography.label },
  composer: {
    flexDirection: "row",
    alignItems: "flex-end",
    gap: spacing.sm,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    paddingHorizontal: spacing.md,
    paddingTop: spacing.md,
    backgroundColor: colors.backgroundSecondary,
  },
  input: {
    flex: 1,
    minHeight: 48,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.control,
    color: colors.foreground,
    fontFamily: fonts.text,
    backgroundColor: colors.surfaceInset,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm + 2,
    fontSize: typography.body,
  },
  inputFocused: { borderColor: colors.brand },
});
