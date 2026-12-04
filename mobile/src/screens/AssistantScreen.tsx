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
  FlatList,
  KeyboardAvoidingView,
  Platform,
  StyleSheet,
  Text,
  TextInput,
  TouchableOpacity,
  View,
} from "react-native";

import Banner from "../components/ui/Banner";
import Button from "../components/ui/Button";
import EmptyState from "../components/ui/EmptyState";
import { colors, radius, spacing, typography } from "../theme";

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
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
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
        <Banner tone="warning">Sem conexão — o assistente precisa do servidor.</Banner>
      ) : null}
      {error ? <Banner tone="danger">{error}</Banner> : null}

      <FlatList
        data={messages}
        keyExtractor={(item) => item.id}
        contentContainerStyle={styles.list}
        keyboardShouldPersistTaps="handled"
        ListEmptyComponent={
          <EmptyState
            glyph="?"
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
            <Text style={styles.bubbleText}>{item.text}</Text>
          </View>
        )}
      />

      <View style={styles.composer}>
        <TextInput
          value={draft}
          onChangeText={setDraft}
          placeholder="Escreva sua mensagem"
          placeholderTextColor={colors.mutedForeground}
          style={styles.input}
          multiline
          maxLength={2000}
          editable={!busy}
          testID="assistant-input"
          accessibilityLabel="Mensagem para o assistente"
        />
        <Button
          title={busy ? "Enviando..." : "Enviar"}
          onPress={() => void send()}
          disabled={busy || offline || draft.trim().length === 0}
          testID="assistant-send"
          accessibilityLabel="Enviar mensagem ao assistente"
        />
      </View>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  list: {
    padding: spacing.lg,
    gap: spacing.sm,
    flexGrow: 1,
  },
  bubble: {
    maxWidth: "88%",
    borderRadius: radius.md,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    borderWidth: 1,
  },
  bubbleUser: {
    alignSelf: "flex-end",
    backgroundColor: colors.brandSoft,
    borderColor: colors.brand,
  },
  bubbleAssistant: {
    alignSelf: "flex-start",
    backgroundColor: colors.backgroundSecondary,
    borderColor: colors.border,
  },
  bubbleText: {
    color: colors.foreground,
    fontSize: typography.body,
    lineHeight: 20,
  },
  composer: {
    borderTopWidth: 1,
    borderTopColor: colors.border,
    padding: spacing.md,
    gap: spacing.sm,
    backgroundColor: colors.backgroundSecondary,
  },
  input: {
    minHeight: 44,
    maxHeight: 120,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    color: colors.foreground,
    backgroundColor: colors.background,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.sm,
    fontSize: typography.body,
  },
});
