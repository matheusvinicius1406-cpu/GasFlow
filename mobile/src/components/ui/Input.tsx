/**
 * Input — campo do design system.
 *
 * Altura generosa (56) para uso em pé/na rua, rótulo em caixa alta discreta,
 * anel laranja no foco e erro em vermelho. O olho da senha é um alvo grande.
 */

import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View, type TextInputProps } from "react-native";

import { colors, radius, spacing, typography } from "../../theme";

interface Props extends Omit<TextInputProps, "style"> {
  label?: string;
  error?: string | null;
  hint?: string;
}

export default function Input({ label, error, hint, secureTextEntry, ...rest }: Props) {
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
          placeholderTextColor={colors.textSubtle}
          selectionColor={colors.brand}
          style={styles.input}
        />
        {secureTextEntry ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={hidden ? "Mostrar senha" : "Ocultar senha"}
            onPress={() => setHidden((v) => !v)}
            hitSlop={10}
            style={styles.toggle}
          >
            <Text style={styles.toggleText}>{hidden ? "Ver" : "Ocultar"}</Text>
          </Pressable>
        ) : null}
      </View>
      {error ? <Text style={styles.error}>{error}</Text> : null}
      {!error && hint ? <Text style={styles.hint}>{hint}</Text> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginBottom: spacing.lg },
  label: {
    color: colors.textSubtle,
    fontSize: typography.caption,
    fontWeight: "800",
    letterSpacing: 1.1,
    textTransform: "uppercase",
    marginBottom: spacing.sm,
  },
  field: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.backgroundSecondary,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.md,
    minHeight: 56,
    paddingHorizontal: spacing.lg,
  },
  fieldFocused: { borderColor: colors.brand, backgroundColor: colors.surface },
  fieldError: { borderColor: colors.danger },
  input: {
    flex: 1,
    color: colors.foreground,
    fontSize: typography.body,
    paddingVertical: spacing.md,
  },
  toggle: { paddingLeft: spacing.md, height: "100%", justifyContent: "center" },
  toggleText: { color: colors.brand, fontSize: typography.label, fontWeight: "800" },
  error: { color: colors.danger, fontSize: typography.label, marginTop: spacing.sm },
  hint: { color: colors.textSubtle, fontSize: typography.caption, marginTop: spacing.sm, lineHeight: 16 },
});
