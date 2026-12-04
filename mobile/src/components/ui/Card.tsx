/**
 * Card — compatibilidade com o design anterior.
 *
 * Toda a aplicação agora usa o vidro (`GlassCard`). Este arquivo permanece para
 * não quebrar `import Card from "../components/ui/Card"` espalhado nas telas e
 * em testes: a API e o comportamento são os mesmos, o visual é o novo.
 */

import React, { type ReactNode } from "react";
import { type StyleProp, type ViewStyle } from "react-native";

import GlassCard, { type GlassTone } from "./GlassCard";

interface Props {
  children: ReactNode;
  padded?: boolean;
  style?: StyleProp<ViewStyle>;
  tone?: GlassTone;
}

export default function Card({ children, padded = true, style, tone = "default" }: Props) {
  return (
    <GlassCard padded={padded} tone={tone} style={style}>
      {children}
    </GlassCard>
  );
}
