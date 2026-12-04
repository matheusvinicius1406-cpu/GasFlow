/**
 * Glyph — ícones geométricos do app, sem biblioteca externa.
 *
 * Por que desenhar em vez de instalar `react-native-vector-icons`: fonte de
 * ícones exige linking de assets e aumentou o risco de build (RN 0.76 old arch),
 * além de peso no APK. Estes glifos são compostos de Views, escalam com `size`
 * (dp) e herdam a cor do tema — nítidos em qualquer densidade.
 */

import React from "react";
import { StyleSheet, View } from "react-native";

export type GlyphName =
  | "home"
  | "route"
  | "history"
  | "profile"
  | "chevron"
  | "check"
  | "alert"
  | "camera"
  | "pen"
  | "pin"
  | "signal"
  | "close"
  | "arrow-right";

interface Props {
  name: GlyphName;
  size?: number;
  color: string;
  /** Espessura do traço em dp (default proporcional ao tamanho). */
  weight?: number;
  opacity?: number;
}

export default function Glyph({ name, size = 20, color, weight, opacity = 1 }: Props) {
  const stroke = weight ?? Math.max(1.6, Math.round(size * 0.11 * 10) / 10);
  const container = { width: size, height: size, opacity };

  const line = (style: object) => (
    <View style={[{ position: "absolute", backgroundColor: color }, style]} />
  );

  switch (name) {
    case "home": {
      const body = size * 0.62;
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: body,
              height: body * 0.78,
              borderWidth: stroke,
              borderTopWidth: 0,
              borderColor: color,
              borderBottomLeftRadius: size * 0.12,
              borderBottomRightRadius: size * 0.12,
              marginTop: size * 0.16,
            }}
          />
          <View
            style={{
              position: "absolute",
              top: size * 0.06,
              width: size * 0.46,
              height: size * 0.46,
              borderTopWidth: stroke,
              borderLeftWidth: stroke,
              borderColor: color,
              borderTopLeftRadius: 2,
              transform: [{ rotate: "45deg" }],
            }}
          />
        </View>
      );
    }
    case "route": {
      const w = size * 0.66;
      const h = size * 0.5;
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: w,
              height: h,
              borderWidth: stroke,
              borderColor: color,
              borderRadius: size * 0.1,
              marginTop: size * 0.14,
            }}
          />
          <View
            style={{
              position: "absolute",
              top: size * 0.14,
              width: w * 0.42,
              height: stroke,
              backgroundColor: color,
              opacity: 0.75,
            }}
          />
        </View>
      );
    }
    case "history": {
      const d = size * 0.74;
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: d,
              height: d,
              borderWidth: stroke,
              borderColor: color,
              borderRadius: d / 2,
            }}
          />
          {line({
            width: stroke,
            height: d * 0.26,
            left: size / 2 - stroke / 2,
            top: size * 0.24,
            borderRadius: stroke,
          })}
          {line({
            width: d * 0.24,
            height: stroke,
            left: size / 2,
            top: size / 2 + d * 0.2,
            borderRadius: stroke,
          })}
        </View>
      );
    }
    case "profile": {
      const head = size * 0.34;
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: head,
              height: head,
              borderRadius: head / 2,
              borderWidth: stroke,
              borderColor: color,
              marginTop: -size * 0.12,
            }}
          />
          <View
            style={{
              position: "absolute",
              bottom: size * 0.02,
              width: size * 0.7,
              height: size * 0.34,
              borderWidth: stroke,
              borderBottomWidth: 0,
              borderColor: color,
              borderTopLeftRadius: size * 0.35,
              borderTopRightRadius: size * 0.35,
            }}
          />
        </View>
      );
    }
    case "chevron":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.34,
              height: size * 0.34,
              borderTopWidth: stroke,
              borderRightWidth: stroke,
              borderColor: color,
              transform: [{ rotate: "45deg" }],
              marginTop: -size * 0.08,
            }}
          />
        </View>
      );
    case "check":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.44,
              height: size * 0.24,
              borderLeftWidth: stroke,
              borderBottomWidth: stroke,
              borderColor: color,
              transform: [{ rotate: "-45deg" }],
              marginTop: -size * 0.05,
            }}
          />
        </View>
      );
    case "alert":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.72,
              height: size * 0.72,
              borderRadius: size * 0.36,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
          {line({
            width: stroke,
            height: size * 0.26,
            left: size / 2 - stroke / 2,
            top: size * 0.24,
            borderRadius: stroke,
          })}
          <View
            style={{
              position: "absolute",
              bottom: size * 0.24,
              width: stroke,
              height: stroke,
              borderRadius: stroke,
              backgroundColor: color,
            }}
          />
        </View>
      );
    case "camera":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.78,
              height: size * 0.56,
              borderWidth: stroke,
              borderColor: color,
              borderRadius: size * 0.12,
            }}
          />
          <View
            style={{
              position: "absolute",
              width: size * 0.26,
              height: size * 0.26,
              borderRadius: size * 0.13,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
        </View>
      );
    case "pen":
      return (
        <View style={[styles.center, container]}>
          {line({
            width: stroke,
            height: size * 0.62,
            borderRadius: stroke,
            transform: [{ rotate: "38deg" }],
          })}
          <View
            style={{
              position: "absolute",
              bottom: size * 0.12,
              left: size * 0.16,
              width: size * 0.5,
              height: stroke,
              backgroundColor: color,
              borderRadius: stroke,
            }}
          />
        </View>
      );
    case "pin":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.56,
              height: size * 0.56,
              borderRadius: size * 0.28,
              borderWidth: stroke,
              borderColor: color,
              marginTop: -size * 0.1,
            }}
          />
          <View
            style={{
              position: "absolute",
              bottom: size * 0.14,
              width: stroke,
              height: size * 0.2,
              backgroundColor: color,
            }}
          />
        </View>
      );
    case "signal": {
      const bars = [0.34, 0.56, 0.78];
      return (
        <View style={[styles.row, container, { alignItems: "flex-end", gap: size * 0.1 }]}>
          {bars.map((ratio, index) => (
            <View
              key={ratio}
              style={{
                width: Math.max(2, size * 0.14),
                height: size * ratio,
                borderRadius: 2,
                backgroundColor: color,
                opacity: index === 2 ? 0.55 : 1,
              }}
            />
          ))}
        </View>
      );
    }
    case "close":
      return (
        <View style={[styles.center, container]}>
          {line({
            width: size * 0.62,
            height: stroke,
            borderRadius: stroke,
            transform: [{ rotate: "45deg" }],
          })}
          {line({
            width: size * 0.62,
            height: stroke,
            borderRadius: stroke,
            transform: [{ rotate: "-45deg" }],
          })}
        </View>
      );
    case "arrow-right":
    default:
      return (
        <View style={[styles.center, container]}>
          {line({ width: size * 0.56, height: stroke, borderRadius: stroke })}
          <View
            style={{
              position: "absolute",
              right: size * 0.16,
              width: size * 0.26,
              height: size * 0.26,
              borderTopWidth: stroke,
              borderRightWidth: stroke,
              borderColor: color,
              transform: [{ rotate: "45deg" }],
            }}
          />
        </View>
      );
  }
}

const styles = StyleSheet.create({
  center: { alignItems: "center", justifyContent: "center" },
  row: { flexDirection: "row", justifyContent: "center" },
});
