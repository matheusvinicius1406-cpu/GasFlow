/**
 * useResponsive — lê a janela real e devolve o layout resolvido.
 *
 * Usa `useWindowDimensions()` (re-renderiza em rotação/redimensionamento) e
 * `PixelRatio.getFontScale()` para respeitar a fonte ampliada do Android.
 * A matemática fica em `theme/responsive.ts` (pura e testada).
 */

import { useMemo } from "react";
import { PixelRatio, useWindowDimensions } from "react-native";

import { resolveLayout, type ResponsiveLayout } from "../theme/responsive";

export function useResponsive(): ResponsiveLayout {
  const { width, height, fontScale } = useWindowDimensions();
  const systemScale = fontScale ?? PixelRatio.getFontScale();

  return useMemo(
    () => resolveLayout({ width, height, fontScale: systemScale }),
    [width, height, systemScale],
  );
}
