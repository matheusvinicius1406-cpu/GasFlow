/**
 * Screen — moldura de todas as telas.
 *
 * Entrega de uma vez o que cada tela estava reimplementando:
 * - fundo Obsidian sólido, sem brilhos decorativos;
 * - safe area respeitada (status bar, navegação por gestos ou botões);
 * - gutters e largura máxima de leitura por breakpoint;
 * - espaço reservado para a navegação (barra inferior ou rail lateral), para
 *   nada ficar coberto;
 * - rolagem opcional com `keyboardShouldPersistTaps` (teclado aberto).
 */

import React, { type ReactNode } from "react";
import {
  ScrollView,
  StyleSheet,
  View,
  type StyleProp,
  type ViewStyle,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useResponsive } from "../../hooks/useResponsive";
import { colors, layout, spacing } from "../../theme";

interface Props {
  children: ReactNode;
  /** Habilita rolagem interna (formulários). */
  scroll?: boolean;
  /** Aplica o inset superior (telas sem header nativo). */
  topInset?: boolean;
  /** Reserva espaço no rodapé para a barra de navegação. */
  reserveNav?: boolean;
  /** Renderiza a navegação (barra inferior/rail) dentro da moldura. */
  nav?: ReactNode;
  style?: StyleProp<ViewStyle>;
  contentStyle?: StyleProp<ViewStyle>;
  /** Mantido por compatibilidade; o fundo atual é Obsidian sólido. */
  decorative?: boolean;
}

export default function Screen({
  children,
  scroll = false,
  topInset = false,
  reserveNav = true,
  nav,
  style,
  contentStyle,
}: Props) {
  const insets = useSafeAreaInsets();
  const responsive = useResponsive();

  const horizontal = responsive.gutter + responsive.sidebarInset;
  // Reserva a altura total da barra + safe area + respiro para o último item
  // da lista nunca ficar sob a navegação.
  const bottom =
    (reserveNav && responsive.navigation === "tabs" ? layout.tabBarReserve + insets.bottom : 0) +
    spacing.lg;

  const inner = (
    <View
      style={[
        styles.content,
        {
          paddingHorizontal: horizontal,
          paddingBottom: bottom,
          paddingTop: (topInset ? insets.top : 0) + spacing.lg,
          maxWidth: responsive.contentMaxWidth ?? undefined,
        },
        contentStyle,
      ]}
    >
      {children}
    </View>
  );

  return (
    <View style={[styles.root, style]}>
      {scroll ? (
        <ScrollView
          style={styles.flex}
          contentContainerStyle={styles.scrollContent}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          {inner}
        </ScrollView>
      ) : (
        <View style={styles.flex}>{inner}</View>
      )}

      {nav ? (
        <View pointerEvents="box-none" style={styles.navSlot}>
          {nav}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.background },
  flex: { flex: 1 },
  scrollContent: { flexGrow: 1, alignItems: "center" },
  content: { width: "100%", alignSelf: "center", flexGrow: 1 },
  // Ocupa a tela inteira, mas deixa o toque passar fora da barra/rail.
  navSlot: { ...StyleSheet.absoluteFillObject },
});
