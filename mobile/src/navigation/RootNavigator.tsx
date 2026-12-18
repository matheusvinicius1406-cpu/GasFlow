/**
 * RootNavigator — auth gate + consent gate do App do Entregador.
 *
 * Ordem de navegacao:
 *   login → consentimento LGPD (1o acesso) → rota do dia → detalhe da entrega
 *
 * - Sem sessao → Login (swipe desabilitado: gates nao sao pulaveis).
 * - Com sessao e sem consentimento valido → Consent (bloqueante).
 * - Com sessao + consentimento → RouteToday.
 * - `consentLoaded` evita flash do consent enquanto o storage carrega.
 *
 * Transicoes animadas:
 * - Login/Consent → RouteToday: slide_from_right
 * - RouteToday → DeliveryDetail: slide_from_bottom
 * - Login/Consent: fade
 */

import React from "react";
import { StatusBar, StyleSheet, View } from "react-native";
import { DarkTheme, NavigationContainer, type Theme } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";

import AnimatedSplash from "../screens/AnimatedSplash";
import ConsentScreen from "../screens/ConsentScreen";
import {
  LoginScreenWired,
  ChangePasswordScreenWired,
  RouteTodayScreenWired,
  DeliveriesScreenWired,
  DeliveryDetailScreenWired,
  HistoryScreenWired,
  ProfileScreenWired,
  ProofScreenWired,
  AssistantScreenWired,
  RouteTodayScreenWiredProps,
  DeliveriesScreenWiredProps,
  DeliveryDetailScreenWiredProps,
  HistoryScreenWiredProps,
  ProfileScreenWiredProps,
  ProofScreenWiredProps,
} from "../containers/wired";
import { useSessionStore } from "../logic/session";
import { colors, fonts, typography } from "../theme";

/** Tema do React Navigation no design system dark do projeto. */
const theme: Theme = {
  ...DarkTheme,
  dark: true,
  colors: {
    ...DarkTheme.colors,
    primary: colors.brand,
    background: colors.background,
    card: colors.background,
    text: colors.foreground,
    border: colors.border,
    notification: colors.brand,
  },
};

export type RootStackParamList = {
  Login: undefined;
  ChangePassword: undefined;
  Consent: undefined;
  RouteToday: undefined;
  Deliveries: undefined;
  DeliveryDetail: { deliveryId: string };
  History: undefined;
  Profile: undefined;
  Proof: { deliveryId: string; status: string };
  Assistant: undefined;
};

const Stack = createNativeStackNavigator<RootStackParamList>();

export default function RootNavigator() {
  const accessToken = useSessionStore((s) => s.accessToken);
  const consentLoaded = useSessionStore((s) => s.consentLoaded);
  const mustChangePassword = useSessionStore((s) => s.mustChangePassword);
  const hasConsentDecision = useSessionStore((s) => s.hasConsentDecision());

  // Ordem: login → troca de senha (bloqueante) → decisão LGPD (aceitar OU
  // recusar) → rota. Recusar não bloqueia: apenas desliga o rastreamento.
  const initialRoute: keyof RootStackParamList = !consentLoaded
    ? "RouteToday" // placeholder durante o load (evita flash do consent)
    : !accessToken
      ? "Login"
      : mustChangePassword
        ? "ChangePassword"
        : !hasConsentDecision
          ? "Consent"
          : "RouteToday";

  return (
    <NavigationContainer theme={theme}>
      <StatusBar
        barStyle="light-content"
        backgroundColor={colors.background}
        translucent={false}
      />
      <Stack.Navigator
        initialRouteName={initialRoute}
        screenOptions={{
          gestureEnabled: false,
          animation: "slide_from_right",
          headerStyle: { backgroundColor: colors.background },
          headerTintColor: colors.foreground,
          headerTitleStyle: { fontFamily: fonts.display, fontWeight: "700", fontSize: typography.h3 },
          headerShadowVisible: false,
          headerBackButtonDisplayMode: "minimal",
          contentStyle: { backgroundColor: colors.background },
        }}
      >
        {!consentLoaded ? (
          // Splash minimo enquanto o consentimento persistido carrega.
          <Stack.Screen name="RouteToday" options={{ headerShown: false }}>
            {() => (
              <View style={styles.splash} testID="boot-splash">
                <AnimatedSplash visible={true} />
              </View>
            )}
          </Stack.Screen>
        ) : !accessToken ? (
          <Stack.Screen name="Login" options={{ headerShown: false, animation: "fade" }}>
            {() => <LoginScreenWired />}
          </Stack.Screen>
        ) : mustChangePassword ? (
          <Stack.Screen name="ChangePassword" options={{ headerShown: false, animation: "fade" }}>
            {() => <ChangePasswordScreenWired />}
          </Stack.Screen>
        ) : !hasConsentDecision ? (
          <Stack.Screen name="Consent" options={{ headerShown: false, title: "Consentimento", animation: "fade" }}>
            {() => <ConsentScreen />}
          </Stack.Screen>
        ) : (
          <>
            <Stack.Screen
              name="RouteToday"
              options={{ title: "Rota do Dia", headerShown: false, animation: "slide_from_right" }}
            >
              {(props: RouteTodayScreenWiredProps) => <RouteTodayScreenWired {...props} />}
            </Stack.Screen>
            <Stack.Screen
              name="Deliveries"
              options={{ title: "Entregas", headerShown: false, animation: "fade" }}
            >
              {(props: DeliveriesScreenWiredProps) => <DeliveriesScreenWired {...props} />}
            </Stack.Screen>
            <Stack.Screen name="DeliveryDetail" options={{ title: "Entrega", animation: "slide_from_bottom" }}>
              {(props: DeliveryDetailScreenWiredProps) => <DeliveryDetailScreenWired {...props} />}
            </Stack.Screen>
            <Stack.Screen
              name="History"
              options={{ title: "Histórico", animation: "slide_from_right" }}
            >
              {(props: HistoryScreenWiredProps) => <HistoryScreenWired {...props} />}
            </Stack.Screen>
            <Stack.Screen
              name="Profile"
              options={{ title: "Perfil", animation: "slide_from_right" }}
            >
              {(props: ProfileScreenWiredProps) => <ProfileScreenWired {...props} />}
            </Stack.Screen>
            <Stack.Screen name="Proof" options={{ title: "Comprovante", animation: "slide_from_bottom" }}>
              {(props: ProofScreenWiredProps) => <ProofScreenWired {...props} />}
            </Stack.Screen>
            <Stack.Screen
              name="Assistant"
              options={{ title: "Assistente", animation: "slide_from_right" }}
              component={AssistantScreenWired}
            />
          </>
        )}
      </Stack.Navigator>
    </NavigationContainer>
  );
}

const styles = StyleSheet.create({
  splash: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.background,
  },
});
