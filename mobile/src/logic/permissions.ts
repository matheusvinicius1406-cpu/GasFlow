/**
 * permissions.ts — solicitacao de permissoes runtime no Android.
 *
 * react-native-permissions esta no package.json mas nunca foi importado.
 * Este modulo implementa a solicitacao de ACCESS_FINE_LOCATION antes de
 * usar o GPS, evitando crash no Android 6+.
 *
 * Sem react-native-permissions: usamos a API nativa do Android via
 * PermissionsAndroid do React Native (ja disponivel sem dependencia extra).
 */

import { PermissionsAndroid, Platform } from "react-native";

/**
 * Solicita permissao de localizacao fine (GPS).
 * Retorna true se concedida, false se negada.
 * No Android 5 (API < 23) sempre retorna true (permissoes no manifest).
 */
export async function requestLocationPermission(): Promise<boolean> {
  if (Platform.OS !== "android") return true;

  const apiLevel = Platform.Version;
  if (apiLevel < 23) return true;

  const granted = await PermissionsAndroid.request(
    PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION,
    {
      title: "Permissao de Localizacao",
      message:
        "O GasFlow precisa da sua localizacao para acompanhar as entregas durante o trabalho.",
      buttonPositive: "Permitir",
      buttonNegative: "Agora nao",
    }
  );

  return granted === PermissionsAndroid.RESULTS.GRANTED;
}

/**
 * Notificacao (Android 13+, API 33).
 *
 * O foreground service de localizacao RECUSA iniciar sem esta permissao —
 * rastrear sem notificacao visivel seria rastreamento oculto. Sem pedir aqui,
 * o rastreamento em segundo plano simplesmente nao comecaria no Android 13/14.
 * Em versoes anteriores a permissao nao existe: retorna true.
 */
export async function requestNotificationPermission(): Promise<boolean> {
  if (Platform.OS !== "android") return true;
  if (Platform.Version < 33) return true;

  try {
    const granted = await PermissionsAndroid.request(
      PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS,
      {
        title: "Aviso de rota em andamento",
        message:
          "O GasFlow mostra uma notificacao fixa enquanto sua localizacao esta sendo enviada durante a rota.",
        buttonPositive: "Permitir",
        buttonNegative: "Agora nao",
      },
    );
    return granted === PermissionsAndroid.RESULTS.GRANTED;
  } catch {
    return false;
  }
}

/**
 * Verifica se a permissao de localizacao ja foi concedida.
 */
export async function checkLocationPermission(): Promise<boolean> {
  if (Platform.OS !== "android") return true;

  const apiLevel = Platform.Version;
  if (apiLevel < 23) return true;

  const result = await PermissionsAndroid.check(
    PermissionsAndroid.PERMISSIONS.ACCESS_FINE_LOCATION
  );

  return result;
}
