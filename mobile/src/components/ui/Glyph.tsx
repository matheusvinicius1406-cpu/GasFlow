/**
 * Glyph — ícones geométricos do app, sem biblioteca externa.
 *
 * Por que desenhar em vez de instalar `react-native-vector-icons`: fonte de
 * ícones exige linking de assets e aumentou o risco de build (RN 0.76 old arch),
 * além de peso no APK. Estes glifos são compostos de Views, escalam com `size`
 * (dp) e herdam a cor do tema — nítidos em qualquer densidade.
 *
 * Família única: traço consistente (`stroke`), cantos arredondados e mesmo
 * peso visual em todos os nomes.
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
  | "arrow-right"
  | "search"
  | "refresh"
  | "sync"
  | "bot"
  | "navigation"
  | "clock"
  | "pause"
  | "play"
  | "lock";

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
      const dot = size * 0.28;
      const offset = size * 0.56;
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              position: "absolute",
              top: size * 0.8,
              left: size * 0.8,
              width: size * 0.46,
              height: size * 0.34,
              borderTopWidth: stroke,
              borderRightWidth: stroke,
              borderColor: color,
              borderTopRightRadius: size * 0.16,
              transform: [{ rotate: "45deg" }],
            }}
          />
          <View
            style={{
              position: "absolute",
              top: size * 0.07,
              right: size * 0.07,
              width: dot,
              height: dot,
              borderRadius: dot / 2,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
          <View
            style={{
              position: "absolute",
              bottom: size * 0.07,
              left: size * 0.07,
              width: dot,
              height: dot,
              borderRadius: dot / 2,
              backgroundColor: color,
            }}
          />
          <View style={{ width: offset, height: offset }} />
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
              width: size * 0.48,
              height: size * 0.26,
              borderLeftWidth: stroke,
              borderBottomWidth: stroke,
              borderColor: color,
              transform: [{ rotate: "-45deg" }],
              marginTop: -size * 0.06,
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
    case "search":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              position: "absolute",
              top: size * 0.08,
              left: size * 0.08,
              width: size * 0.54,
              height: size * 0.54,
              borderRadius: size * 0.27,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
          {line({
            width: stroke,
            height: size * 0.3,
            borderRadius: stroke,
            right: size * 0.16,
            bottom: size * 0.12,
            transform: [{ rotate: "-45deg" }],
          })}
        </View>
      );
    case "refresh":
    case "sync":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.68,
              height: size * 0.68,
              borderRadius: size * 0.34,
              borderWidth: stroke,
              borderColor: color,
              borderRightColor: "transparent",
              transform: [{ rotate: "-35deg" }],
            }}
          />
          <View
            style={{
              position: "absolute",
              top: size * 0.12,
              right: size * 0.1,
              width: size * 0.22,
              height: size * 0.22,
              borderTopWidth: stroke,
              borderRightWidth: stroke,
              borderColor: color,
              transform: [{ rotate: "22deg" }],
            }}
          />
        </View>
      );
    case "bot":
      return (
        <View style={[styles.center, container]}>
          {line({
            width: stroke,
            height: size * 0.16,
            left: size / 2 - stroke / 2,
            top: size * 0.12,
            borderRadius: stroke,
          })}
          <View
            style={{
              position: "absolute",
              top: size * 0.28,
              width: size * 0.74,
              height: size * 0.56,
              borderRadius: size * 0.2,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
          <View
            style={{
              position: "absolute",
              top: size * 0.5,
              left: size * 0.32,
              width: stroke + 0.6,
              height: stroke + 0.6,
              borderRadius: stroke,
              backgroundColor: color,
            }}
          />
          <View
            style={{
              position: "absolute",
              top: size * 0.5,
              right: size * 0.32,
              width: stroke + 0.6,
              height: stroke + 0.6,
              borderRadius: stroke,
              backgroundColor: color,
            }}
          />
        </View>
      );
    case "navigation":
      return (
        <View style={[styles.center, container, { transform: [{ rotate: "-45deg" }] }]}>
          {line({ width: size * 0.58, height: stroke, borderRadius: stroke })}
          <View
            style={{
              position: "absolute",
              right: size * 0.14,
              width: size * 0.28,
              height: size * 0.28,
              borderTopWidth: stroke,
              borderRightWidth: stroke,
              borderColor: color,
            }}
          />
        </View>
      );
    case "clock":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: size * 0.76,
              height: size * 0.76,
              borderRadius: size * 0.38,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
          {line({
            width: stroke,
            height: size * 0.2,
            left: size / 2 - stroke / 2,
            top: size * 0.3,
            borderRadius: stroke,
          })}
          {line({
            width: size * 0.18,
            height: stroke,
            left: size / 2,
            top: size * 0.52,
            borderRadius: stroke,
            transform: [{ rotate: "28deg" }],
            transformOrigin: "left center",
          })}
        </View>
      );
    case "pause":
      return (
        <View style={[styles.row, container, { gap: size * 0.16 }]}>
          <View style={{ width: size * 0.18, height: size * 0.64, borderRadius: 2, backgroundColor: color }} />
          <View style={{ width: size * 0.18, height: size * 0.64, borderRadius: 2, backgroundColor: color }} />
        </View>
      );
    case "play":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              width: 0,
              height: 0,
              marginLeft: size * 0.12,
              borderTopWidth: size * 0.28,
              borderBottomWidth: size * 0.28,
              borderLeftWidth: size * 0.48,
              borderTopColor: "transparent",
              borderBottomColor: "transparent",
              borderLeftColor: color,
            }}
          />
        </View>
      );
    case "lock":
      return (
        <View style={[styles.center, container]}>
          <View
            style={{
              position: "absolute",
              top: size * 0.08,
              width: size * 0.36,
              height: size * 0.38,
              borderWidth: stroke,
              borderBottomWidth: 0,
              borderColor: color,
              borderTopLeftRadius: size * 0.18,
              borderTopRightRadius: size * 0.18,
            }}
          />
          <View
            style={{
              position: "absolute",
              bottom: size * 0.08,
              width: size * 0.66,
              height: size * 0.46,
              borderRadius: size * 0.1,
              borderWidth: stroke,
              borderColor: color,
            }}
          />
        </View>
      );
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
