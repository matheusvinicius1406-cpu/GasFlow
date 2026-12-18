/**
 * Input — campo do design system.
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

import { colors, fonts, radius, spacing, typography } from "../../theme";

interface Props extends Omit<TextInputProps, "style"> {
  label?: string;
  error?: string | null;
  hint?: string;
  /** Ícone/glifo opcional à esquerda (componente já montado). */
  leading?: React.ReactNode;
  /** Permite ao formulário focar o próximo campo (teclado "next"). */
  inputRef?: React.Ref<TextInput>;
}

export default function Input({
  label,
  error,
  hint,
  secureTextEntry,
  leading,
  inputRef,
  ...rest
}: Props) {
  const [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(true);

  return (
    <View style={styles.wrap}>
      {label ? (
        <Text style={styles.label} allowFontScaling maxFontSizeMultiplier={1.25}>
          {label}
        </Text>
      ) : null}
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
          ref={inputRef}
          secureTextEntry={secureTextEntry && hidden}
          onFocus={(e) => {
            setFocused(true);
            rest.onFocus?.(e);
          }}
          onBlur={(e) => {
            setFocused(false);
            rest.onBlur?.(e);
          }}
          accessibilityLabel={rest.accessibilityLabel ?? label}
          placeholderTextColor={colors.faint}
          style={styles.input}
          allowFontScaling
          maxFontSizeMultiplier={1.25}
        />
        {secureTextEntry ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={hidden ? "Mostrar senha" : "Ocultar senha"}
            accessibilityState={{ selected: !hidden }}
            onPress={() => setHidden((v) => !v)}
            hitSlop={8}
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
    color: colors.foreground,
    fontFamily: fonts.text,
    fontSize: typography.label,
    fontWeight: "600",
    marginBottom: spacing.sm,
  },
  field: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.surfaceInset,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.control,
    minHeight: 52,
    paddingHorizontal: spacing.md,
  },
  fieldFocused: {
    borderColor: colors.brand,
    backgroundColor: colors.surfaceCard,
  },
  fieldError: { borderColor: colors.danger },
  leading: { marginRight: spacing.sm },
  input: {
    flex: 1,
    color: colors.foreground,
    fontFamily: fonts.text,
    fontSize: typography.body,
    paddingVertical: spacing.md,
    minHeight: 48,
  },
  toggle: {
    paddingLeft: spacing.md,
    minHeight: 44,
    minWidth: 44,
    justifyContent: "center",
    alignItems: "flex-end",
  },
  toggleText: { color: colors.brand, fontSize: typography.label, fontWeight: "700" },
  error: { color: colors.danger, fontSize: typography.label, marginTop: spacing.sm, lineHeight: 18 },
  hint: {
    color: colors.mutedForeground,
    fontSize: typography.caption,
    marginTop: spacing.sm,
    lineHeight: 17,
  },
});
