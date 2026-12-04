/**
 * GasFlow App do Entregador — entry RN (F2 do spec).
 *
 * Responsabilidades do container:
 * 1. Animacao de splash no boot (AnimatedSplash com fade/scale/pulse).
 * 2. Carregar o consentimento LGPD persistido ANTES de decidir a rota inicial.
 * 3. Resolver a conexao ativa (LAN → nuvem → offline) e publicar no connection store.
 * 4. Montar o RootNavigator (gates de login/consentimento nas telas).
 *
 * Compila com o toolchain RN (React Native 0.76). A logica de negocio continua
 * em src/logic/*, testada em CI via node --test (sem toolchain RN).
 */

import React, { useEffect, useState } from "react";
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
import {
  createAsyncStorageInstallationStorage,
  createMemoryInstallationStorage,
  setInstallationStorage,
} from "./src/logic/installationId";
import { setServerUrlStorage, createKeychainServerUrlStorage, getServerUrlStorage, normalizeServerUrl } from "./src/logic/serverConfig";
import { resolveConnection } from "./src/logic/connection";
import { getConnectionTargets, setConnectionConfig } from "./src/logic/config";
import { useConnectionStore, hydrateOfflineQueue } from "./src/containers/wired";
import { requestLocationPermission } from "./src/logic/permissions";
import UpdateScreen from "./src/screens/UpdateScreen";

/**
 * Storage do consentimento no RN: AsyncStorage (persiste entre reinicios).
 * Se o modulo nativo falhar no boot, cai no storage em memoria — o app continua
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
 * Identidade da instalacao (app_installation_id) usada na vinculacao por QR.
 * Nao e segredo: serve para o backend distinguir reinstalacoes do aparelho.
 */
try {
  setInstallationStorage(
    createAsyncStorageInstallationStorage(AsyncStorage as unknown as AsyncStorageLike),
  );
} catch {
  setInstallationStorage(createMemoryInstallationStorage());
}

/**
 * Sessao: o token vive no Keystore do Android (EncryptedSharedPreferences) via
 * react-native-keychain — NUNCA em AsyncStorage em texto puro. E o que faz a
 * sessao persistir ao fechar/reabrir o app.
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
 * URL do servidor: mesma custódia Keystore do token — o que o entregador
 * digitou na tela de login vale no boot seguinte (sem ele o app nasce em
 * offline e o login não tem baseUrl).
 */
setServerUrlStorage(createKeychainServerUrlStorage(Keychain as unknown as KeychainLike));

export default function App() {
  const [booted, setBooted] = useState(false);
  const [splashVisible, setSplashVisible] = useState(true);
  const setConnection = useConnectionStore((s) => s.setConnection);

  useEffect(() => {
    void (async () => {
      // 1. Solicitar permissao de GPS antes de qualquer coisa
      await requestLocationPermission();

      // 2. Carregar consentimento persistido
      await loadPersistedConsent();

      // 3. Restaurar sessao persistida (Keystore)
      await restorePersistedSession();

      // 3.5. Servidor salvo pelo entregador vira o alvo do probe de conexao
      const storedServer = await getServerUrlStorage().get();
      const storedUrl = normalizeServerUrl(storedServer ?? "");
      if (storedUrl) {
        setConnectionConfig({ lanBaseUrl: storedUrl });
      }

      // 3.6. Filtrar a fila offline persistida ANTES de qualquer replay: sem
      // isso, ações enfileiradas na sessão anterior morrem com o processo.
      await hydrateOfflineQueue(AsyncStorage);

      // 4. Resolver conexao ativa (LAN → relay → cloud)
      const targets = getConnectionTargets();
      const resolved = await resolveConnection(targets, fetch);
      setConnection(resolved, targets.cloud?.relayToken ?? "");

      // 5. Boot concluido — marcar para splash sair
      setBooted(true);

      // Splash fica visivel por mais 600ms apos o boot para a animacao completar
      setTimeout(() => setSplashVisible(false), 600);
    })();
  }, [setConnection]);

  return (
    <>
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
