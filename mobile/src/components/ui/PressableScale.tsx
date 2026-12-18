/**
 * PressableScale — feedback de toque com escala, sem custo de biblioteca.
 *
 * Regras de desempenho:
 * - `useNativeDriver` sempre (transform/opacity não tocam o layout);
 * - animação curta e única (nada de loop);
 * - respeita "remover animações" do sistema (`AccessibilityInfo`).
 */

import React, { useEffect, useRef, useState, type ReactNode } from "react";
import {
  AccessibilityInfo,
  Animated,
  Easing,
  Pressable,
  type StyleProp,
  type ViewStyle,
} from "react-native";

import { easing, motion } from "../../theme";

let reduceMotionCache: boolean | null = null;

/** Lê a preferência do sistema uma vez e mantém atualizada. */
function useReducedMotion(): boolean {
  const [reduce, setReduce] = useState(reduceMotionCache ?? false);

  useEffect(() => {
    let alive = true;
    if (reduceMotionCache === null) {
      void AccessibilityInfo.isReduceMotionEnabled().then((value) => {
        reduceMotionCache = value;
        if (alive) setReduce(value);
      });
    }
    const sub = AccessibilityInfo.addEventListener("reduceMotionChanged", (value) => {
      reduceMotionCache = value;
      setReduce(value);
    });
    return () => {
      alive = false;
      sub.remove();
    };
  }, []);

  return reduce;
}

interface Props {
  children: ReactNode;
  onPress?: () => void;
  onLongPress?: () => void;
  disabled?: boolean;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
  accessibilityRole?: "button" | "link" | "tab" | "checkbox" | "none";
  accessibilityState?: {
    disabled?: boolean;
    selected?: boolean;
    busy?: boolean;
    expanded?: boolean;
    checked?: boolean;
  };
  testID?: string;
  /** Escala final do toque (default 0.97). */
  scaleTo?: number;
  hitSlop?: number;
}

export default function PressableScale({
  children,
  onPress,
  onLongPress,
  disabled = false,
  style,
  accessibilityLabel,
  accessibilityRole = "button",
  accessibilityState,
  testID,
  scaleTo = motion.pressScale,
  hitSlop,
}: Props) {
  const scale = useRef(new Animated.Value(1)).current;
  const reduce = useReducedMotion();

  const animate = (to: number) => {
    if (reduce) return;
    Animated.timing(scale, {
      toValue: to,
      duration: motion.press,
      easing: Easing.bezier(easing[0], easing[1], easing[2], easing[3]),
      useNativeDriver: true,
    }).start();
  };

  return (
    <Pressable
      onPress={onPress}
      onLongPress={onLongPress}
      onPressIn={() => animate(scaleTo)}
      onPressOut={() => animate(1)}
      disabled={disabled}
      accessibilityRole={accessibilityRole}
      accessibilityLabel={accessibilityLabel}
      accessibilityState={{ disabled, ...accessibilityState }}
      testID={testID}
      hitSlop={hitSlop}
    >
      <Animated.View style={[style, { transform: [{ scale }] }]}>{children}</Animated.View>
    </Pressable>
  );
}
