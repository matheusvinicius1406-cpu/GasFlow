/**
 * GasFlow App do Entregador — entry RN.
 *
 * Responsabilidades do container:
 * 1. Splash animada curta.
 * 2. Hidratar consentimento, sessão e fila offline COM TIMEOUT: nenhuma etapa
 *    pode segurar a UI para sempre (causa do travamento na splash no release).
 * 3. Resolver o Home Server automaticamente (público → LAN homologada).
 * 4. Monitorar a conexão e sincronizar a fila quando o canal voltar.
 *
 * A lógica de negócio continua em src/logic/*, testada via node --test.
 */

import React, { useEffect, useState } from "react";
import { AppState, StatusBar, Text } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import * as Keychain from "react-native-keychain";
import AsyncStorage from "@react-native-async-storage/async-storage";

import AnimatedSplash from "./src/screens/AnimatedSplash";
import RootNavigator from "./src/navigation/RootNavigator";
import {
  loadPersistedConsent,
  restorePersistedSession,
  setConsentStorage,
  createMemoryConsentStorage,
  createAsyncStorageConsentStorage,
  type AsyncStorageLike,
} from "./src/logic/session";
import { setTokenStorage, createKeychainTokenStorage, type KeychainLike } from "./src/logic/tokenStorage";
import { setRefreshTokenStorage, createKeychainRefreshStorage, createMemoryRefreshStorage } from "./src/logic/refreshStorage";
import { setRelayTokenStorage, createKeychainRelayStorage, createMemoryRelayStorage } from "./src/logic/relayCredential";
import {
  createAsyncStorageInstallationStorage,
  createMemoryInstallationStorage,
  setInstallationStorage,
} from "./src/logic/installationId";
import { setServerUrlStorage, createKeychainServerUrlStorage } from "./src/logic/serverConfig";
import { useConnectionStore } from "./src/logic/connectionStore";
import { useSessionStore } from "./src/logic/session";
import { refreshConnection } from "./src/logic/connectionManager";
import {
  setServerPinStorage,
  createKeychainServerPinStorage,
  createMemoryServerPinStorage,
} from "./src/logic/serverDiscovery";
import { withTimeout, safeStep } from "./src/logic/async";
import { hydrateOfflineQueue, flushPendingQueue } from "./src/containers/wired";
import { requestLocationPermission } from "./src/logic/permissions";
import { colors, fonts } from "./src/theme";
import UpdateScreen from "./src/screens/UpdateScreen";

/**
 * Storage do consentimento no RN: AsyncStorage (persiste entre reinícios).
 * Se o módulo nativo falhar no boot, cai no storage em memória — o app continua
 * operando e apenas volta a pedir o aceite ao reabrir (nunca presume aceite).
 */
try {
  setConsentStorage(
    createAsyncStorageConsentStorage(AsyncStorage as unknown as AsyncStorageLike),
  );
} catch {
  setConsentStorage(createMemoryConsentStorage());
}

/**
 * Identidade da instalação (app_installation_id) usada na vinculação por QR.
 * Não é segredo: serve para o backend distinguir reinstalações do aparelho.
 */
try {
  setInstallationStorage(
    createAsyncStorageInstallationStorage(AsyncStorage as unknown as AsyncStorageLike),
  );
} catch {
  setInstallationStorage(createMemoryInstallationStorage());
}

/**
 * Sessão: o token vive no Keystore do Android (EncryptedSharedPreferences) via
 * react-native-keychain — nunca em AsyncStorage em texto puro.
 */
setTokenStorage(createKeychainTokenStorage(Keychain as unknown as KeychainLike));

/**
 * Refresh token no MESMO Keystore, em serviço próprio. Sem ele a sessão ainda
 * funciona até o access vencer; com ele o app renova sozinho (Fase 2).
 * Falha do módulo nativo cai em memória — nunca em AsyncStorage.
 */
try {
  setRefreshTokenStorage(createKeychainRefreshStorage(Keychain as unknown as KeychainLike));
} catch {
  setRefreshTokenStorage(createMemoryRefreshStorage());
}

/**
 * Credencial assinada do relay (Onda 2) no Keystore, serviço próprio.
 * Sem ela o rastreio segue no legado/direto — nunca em AsyncStorage.
 */
try {
  setRelayTokenStorage(createKeychainRelayStorage(Keychain as unknown as KeychainLike));
} catch {
  setRelayTokenStorage(createMemoryRelayStorage());
}

/**
 * Compatibilidade: o endereço do servidor deixou de ser digitado pelo
 * entregador, mas o storage permanece registrado para builds antigos não
 * quebrarem ao ler a custódia. Nenhum valor localhost é usado como endpoint.
 */
setServerUrlStorage(createKeychainServerUrlStorage(Keychain as unknown as KeychainLike));

/**
 * Pino de identidade do servidor (server_id) no Keystore. No primeiro contato o
 * app fixa o servidor autorizado; depois recusa um servidor diferente que
 * apareça na rede. Módulo nativo indisponível → memória (TOFU por sessão).
 */
try {
  setServerPinStorage(createKeychainServerPinStorage(Keychain as unknown as KeychainLike));
} catch {
  setServerPinStorage(createMemoryServerPinStorage());
}

/**
 * Tipografia base: Inter no corpo do texto, uma vez só. Títulos que pedem
 * Sora declaram `fontFamily: fonts.display` no próprio estilo (a folha de
 * estilo da tela vence este padrão). Sem os arquivos no build, o Android cai
 * na fonte do sistema — nenhuma tela deixa de renderizar.
 */
const textWithDefaults = Text as unknown as { defaultProps?: { style?: unknown; [key: string]: unknown } };
textWithDefaults.defaultProps = {
  ...(textWithDefaults.defaultProps ?? {}),
  style: [{ fontFamily: fonts.text }, textWithDefaults.defaultProps?.style],
};

/** Tempo máximo de hidratação antes de abrir a UI em modo degradado. */
const BOOT_BUDGET_MS = 4_000;
const CHECK_INTERVAL_MS = 20_000;

export default function App() {
  const [booted, setBooted] = useState(false);
  const [splashVisible, setSplashVisible] = useState(true);

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      // Hidratações independentes em paralelo: uma etapa lenta (Keychain,
      // storage, rede) não bloqueia as outras nem a abertura do app.
      await withTimeout(
        Promise.all([
          safeStep(() => loadPersistedConsent(), 1_500),
          safeStep(() => restorePersistedSession(), 1_500),
          safeStep(() => hydrateOfflineQueue(AsyncStorage), 2_000),
          safeStep(() => refreshConnection(), 3_500),
        ]),
        BOOT_BUDGET_MS,
        undefined,
      );

      if (cancelled) return;

      // Garantia de boot: se o storage de consentimento não responder dentro
      // do orçamento, seguimos sem consentimento registrado (a navegação pede
      // o aceite). Sem isso, `consentLoaded=false` prenderia a splash.
      if (!useSessionStore.getState().consentLoaded) {
        useSessionStore.getState().setConsentLoaded();
      }

      setBooted(true);

      // Splash curta depois do boot para a animação completar.
      setTimeout(() => {
        if (!cancelled) setSplashVisible(false);
      }, 450);

      // Permissão de GPS DEPOIS da UI: o diálogo do Android não pode segurar
      // o boot (era o segundo suspeito do travamento na splash).
      void requestLocationPermission();
    })();

    return () => {
      cancelled = true;
    };
  }, []);

  // Monitor de conexão: revalida periodicamente e ao voltar para o app.
  useEffect(() => {
    let cancelled = false;

    const tick = async () => {
      const before = useConnectionStore.getState().connection.mode;
      const resolved = await refreshConnection();
      if (cancelled) return;
      const hasSession = Boolean(useSessionStore.getState().accessToken);
      if (before === "offline" && resolved.mode !== "offline" && hasSession) {
        void flushPendingQueue();
      }
    };

    const timer = setInterval(() => void tick(), CHECK_INTERVAL_MS);
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") void tick();
    });

    return () => {
      cancelled = true;
      clearInterval(timer);
      subscription.remove();
    };
  }, []);

  return (
    <>
      <StatusBar barStyle="light-content" backgroundColor={colors.background} />
      <AnimatedSplash visible={splashVisible} />
      {booted && (
        <SafeAreaProvider>
          {/* O atualizador checa sozinho, em segundo plano, e devolve null
              quando não há nada a mostrar — nunca cobre o boot/login. */}
          <RootNavigator />
          <UpdateScreen />
        </SafeAreaProvider>
      )}
    </>
  );
}
