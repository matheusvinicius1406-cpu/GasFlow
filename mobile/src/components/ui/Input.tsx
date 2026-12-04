/**
 * Input — campo do design system, em vidro.
 *
 * Mantém o contrato anterior (label/error/hint/secureTextEntry + props do
 * TextInput) e o botão de mostrar/ocultar senha. A borda acende no foco com a
 * cor da marca; o erro tem borda vermelha e mensagem própria (nunca só cor:
 * há também o texto, para leitores de tela e daltonismo).
 */

import React, { useState } from "react";
import {
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from "react-native";

import { colors, glass, radius, spacing, typography } from "../../theme";

interface Props extends Omit<TextInputProps, "style"> {
  label?: string;
  error?: string | null;
  hint?: string;
  /** Ícone/glifo opcional à esquerda (componente já montado). */
  leading?: React.ReactNode;
}

export default function Input({ label, error, hint, secureTextEntry, leading, ...rest }: Props) {
  const [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(true);

  return (
    <View style={styles.wrap}>
      {label ? <Text style={styles.label}>{label}</Text> : null}
      <View
        style={[
          styles.field,
          focused && styles.fieldFocused,
          Boolean(error) && styles.fieldError,
        ]}
      >
        {leading ? <View style={styles.leading}>{leading}</View> : null}
        <TextInput
          {...rest}
          secureTextEntry={secureTextEntry && hidden}
          onFocus={(e) => {
            setFocused(true);
            rest.onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            rest.onBlur?.(e);
          }}
          placeholderTextColor="rgba(162, 171, 187, 0.75)"
          style={styles.input}
          allowFontScaling
        />
        {secureTextEntry ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={hidden ? "Mostrar senha" : "Ocultar senha"}
            onPress={() => setHidden((v) => !v)}
            hitSlop={10}
            style={styles.toggle}
          >
            <Text style={styles.toggleText}>{hidden ? "Mostrar" : "Ocultar"}</Text>
          </Pressable>
        ) : null}
      </View>
      {error ? (
        <Text style={styles.error} accessibilityLiveRegion="polite">
          {error}
        </Text>
      ) : null}
      {!error && hint ? <Text style={styles.hint}>{hint}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginBottom: spacing.lg },
  label: {
    color: colors.mutedForeground,
    fontSize: typography.micro,
    fontWeight: "800",
    letterSpacing: 0.9,
    textTransform: "uppercase",
    marginBottom: spacing.xs + 2,
  },
  field: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: "rgba(255, 255, 255, 0.045)",
    borderWidth: 1,
    borderColor: glass.border,
    borderRadius: radius.md,
    minHeight: 52,
    paddingHorizontal: spacing.lg,
  },
  fieldFocused: {
    borderColor: "rgba(249, 115, 22, 0.55)",
    backgroundColor: "rgba(249, 115, 22, 0.05)",
  },
  fieldError: { borderColor: "rgba(248, 113, 113, 0.6)" },
  leading: { marginRight: spacing.sm },
  input: {
    flex: 1,
    color: colors.foreground,
    fontSize: typography.body,
    paddingVertical: spacing.md,
  },
  toggle: { paddingLeft: spacing.md, minHeight: 44, justifyContent: "center" },
  toggleText: { color: colors.brand, fontSize: typography.label, fontWeight: "700" },
  error: { color: colors.danger, fontSize: typography.label, marginTop: spacing.xs + 2 },
  hint: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    marginTop: spacing.xs + 2,
    lineHeight: 16,
  },
});
