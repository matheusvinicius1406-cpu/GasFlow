/**
 * AppNav — decide a navegação pelo espaço disponível, não pelo aparelho.
 *
 * < 600 dp  → barra inferior de vidro (polegar, uma mão);
 * ≥ 600 dp  → sidebar lateral (rail + expansão), aproveitando a tela grande.
 *
 * O componente é burro de propósito: recebe o estado atual e um callback. Quem
 * navega é o contêiner (`containers/wired.tsx`), preservando as rotas do
 * React Navigation.
 */

import React from "react";
import { StyleSheet, View } from "react-native";

import { useResponsive } from "../../hooks/useResponsive";
import type { DriverAvailability } from "../../logic/availability";
import type { LocationState } from "../../logic/location/provider";
import type { ConnectionMode } from "../ui/ConnectionIndicator";
import GlassSidebar from "./GlassSidebar";
import GlassTabBar, { type TabKey } from "./GlassTabBar";

export type { TabKey };

export interface AppNavProps {
  active: TabKey;
  onNavigate: (tab: TabKey) => void;
  driverName?: string | null;
  connectionMode?: ConnectionMode;
  locationState?: LocationState | null;
  availability?: DriverAvailability;
  onLogout?: () => void;
  testIDPrefix?: string;
}

export default function AppNav(props: AppNavProps) {
  const responsive = useResponsive();

  if (responsive.navigation === "rail") {
    return (
      <View style={{ position: "absolute", top: 0, bottom: 0, left: 0 }}>
        <GlassSidebar {...props} />
      </View>
    );
  }

  return (
    <View pointerEvents="box-none" style={StyleSheet.absoluteFill}>
      <View pointerEvents="box-none" style={styles.bottom}>
        <GlassTabBar
          active={props.active}
          onNavigate={props.onNavigate}
          compact={responsive.compact}
          testIDPrefix={props.testIDPrefix}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bottom: { position: "absolute", left: 0, right: 0, bottom: 0 },
});
