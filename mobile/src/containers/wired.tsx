/**
 * Contêineres "wired" das telas (F2 do spec).
 *
 * As telas em screens/* são de apresentação (callbacks). Aqui elas ganham
 * comportamento: store de sessão (zustand), API real (logic/api.ts), fila
 * offline (logic/offlineQueue.ts) e navegação (@react-navigation).
 *
 * A resolução de conexão (LAN→nuvem→offline, logic/connection.ts) acontece
 * no app container no boot; o baseUrl ativo fica no store de conexão e é
 * injetado aqui. Sem rede: ações passam pela fila e a rota mostra cache.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Alert, Linking, Platform, View } from "react-native";
import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import type { RootStackParamList } from "../navigation/RootNavigator";
import LoginScreen from "../screens/LoginScreen";
import { consumeQrChallenge } from "../logic/qrPairing";
import { getInstallationId } from "../logic/installationId";
import ChangePasswordScreen from "../screens/ChangePasswordScreen";
import RouteTodayScreen, { type RouteDelivery } from "../screens/RouteTodayScreen";
import DeliveriesScreen from "../screens/DeliveriesScreen";
import DeliveryDetailScreen, {
  DeliveryLoading,
  type DeliveryDetail,
} from "../screens/DeliveryDetailScreen";
import HistoryScreen from "../screens/HistoryScreen";
import ProfileScreen from "../screens/ProfileScreen";
import ProofScreen from "../screens/ProofScreen";
import AssistantScreen from "../screens/AssistantScreen";
import Banner from "../components/ui/Banner";
import { CONSENT_VERSION, useSessionStore } from "../logic/session";
import {
  operatorLogin,
  changePassword,
  fetchMyDeliveries,
  fetchDriverMe,
  setDriverAvailability,
  driverWsUrl,
  postDeliveryAction,
  postDriverLocation,
  postDriverLocationRelay,
  logoutSession,
  fetchDeliveryHistory,
  uploadDeliveryProof,
  ProofRejectedError,
  askAssistant,
  type DeliveryDTO,
  type ProofKind,
} from "../logic/api";
import { mergeHistoryPages, toHistoryItems, type HistoryItem } from "../logic/history";
import { useDriverProfileStore } from "../logic/profileStore";
import { serverHostname } from "../logic/loginValidation.ts";
import { APP_VERSION } from "../generated/version";
import { createSessionFetch } from "../logic/sessionRefresh";
import { attachDriverSocket, reconnectDelay } from "../logic/realtime";
import {
  OfflineQueue,
  ownerMatches,
  type QueueItem,
  type QueueStorage,
} from "../logic/offlineQueue";
import {
  PersistentQueueStorage,
  createAsyncStorageKV,
  createMemoryAsyncKV,
  type AsyncKV,
  type AsyncStorageLike,
} from "../logic/queuePersistence";
import type { QueueOwner } from "../logic/offlineQueue";
import { refreshConnection } from "../logic/connectionManager";
import { withFetchTimeout } from "../logic/async";
import { useConnectionStore } from "../logic/connectionStore";
import { chooseRelayCredential, getRelayTokenStorage } from "../logic/relayCredential";
import { nextStatusAfter, type DeliveryFlowAction } from "../logic/deliveryFlow";
import {
  type DriverAvailability,
  nextAvailability,
  normalizeAvailability,
} from "../logic/availability";
import { TrackingController, type TrackingDeps, type GpsPosition } from "../logic/tracking";
import { createBackgroundTracking } from "../logic/backgroundTracking";
import { resolveNativeBackgroundTracking } from "../logic/nativeTracelet";
import { openNavigation } from "../logic/location/navigation";
import { useLocationStatus } from "../hooks/useLocationStatus";
import { requestNotificationPermission } from "../logic/permissions";

export type RouteTodayScreenWiredProps = NativeStackScreenProps<RootStackParamList, "RouteToday">;
export type DeliveriesScreenWiredProps = NativeStackScreenProps<RootStackParamList, "Deliveries">;
export type DeliveryDetailScreenWiredProps = NativeStackScreenProps<RootStackParamList, "DeliveryDetail">;
export type HistoryScreenWiredProps = NativeStackScreenProps<RootStackParamList, "History">;
export type ProofScreenWiredProps = NativeStackScreenProps<RootStackParamList, "Proof">;
export type ProfileScreenWiredProps = NativeStackScreenProps<RootStackParamList, "Profile">;

/**
 * Conexão — o store vive em `logic/connectionStore.ts` (evita ciclos com App).
 * Reexport mantém a API antiga usada por telas e testes.
 */
export { useConnectionStore } from "../logic/connectionStore";

/**
 * Fila offline persistente (prompt 3.1). O snapshot vive no AsyncStorage e é
 * reidratado no boot por `hydrateOfflineQueue` (App.tsx). Sem AsyncStorage o
 * storage cai em memória — o app não deixa de operar, mas nesse modo a fila
 * NÃO sobrevive ao fechamento (limitação explícita, não presumida).
 */
const queuePersistence = new PersistentQueueStorage(createMemoryAsyncKV());
export const queueStorage: QueueStorage = queuePersistence;
export const deliveryQueue = new OfflineQueue(queueStorage);

/** Todo o tráfego do app passa por aqui: aborta requisições presas em 15s. */
const networkFetch = withFetchTimeout(fetch);

/**
 * fetch autenticado com renovação de sessão (Fase 2 — P0).
 *
 * Todas as chamadas ao backend passam por aqui: renova antes de vencer,
 * repete uma vez no 401 e, se o refresh for recusado, encerra a sessão
 * preservando a fila offline (onSessionClosed). Erro de rede não desloga.
 */
const sessionFetch = createSessionFetch({
  fetchFn: networkFetch,
  // Renovação e JWT só valem contra o Home Server ativo (LAN ou nuvem).
  getBaseUrl: () => useConnectionStore.getState().connection.baseUrl ?? null,
  shouldAttachAuth: (url) => {
    const server = useConnectionStore.getState().connection.baseUrl;
    if (!server) return false;
    return url.startsWith(server.replace(/\/+$/, ""));
  },
  getTokens: () => {
    const session = useSessionStore.getState();
    return { accessToken: session.accessToken, refreshToken: session.refreshToken };
  },
  saveTokens: ({ accessToken, refreshToken, relayDriverToken }) =>
    useSessionStore.getState().applyRefreshedTokens(accessToken, refreshToken, relayDriverToken),
  onExpired: () => {
    // Refresh inválido/expirado/reusado: o servidor já revogou a família.
    onSessionClosed();
    useSessionStore.getState().clearSession();
  },
});
const authorizedFetch = sessionFetch.fetchFn;

/** Aponta a fila para o KV persistente e reidrata o que sobrou do boot anterior. */
export async function attachQueueStorage(kv: AsyncKV): Promise<void> {
  await queuePersistence.attach(kv);
}

/** Liga a fila ao AsyncStorage real. Qualquer falha mantém o modo memória. */
export async function hydrateOfflineQueue(asyncStorage?: AsyncStorageLike | null): Promise<boolean> {
  if (!asyncStorage) return false;
  try {
    await attachQueueStorage(createAsyncStorageKV(asyncStorage));
    return queuePersistence.isHydrated;
  } catch {
    return false;
  }
}

/**
 * Mensagem do erro de gravação durável, sem vazar caminho/segredo.
 * Ex.: falha de disco cheio do AsyncStorage.
 */
function persistErrorMessage(error: unknown): string {
  const detail = error instanceof Error ? error.message : String(error);
  return `A ação NÃO foi gravada neste aparelho (${detail}). Ela pode ser perdida se o app fechar.`;
}

/**
 * Identidade autenticada para a fila (motorista + tenant). `null` enquanto não
 * resolvida: nesse caso nada é reproduzido (fail-closed) e a fila fica intacta.
 */
export function currentQueueOwner(): QueueOwner | null {
  const driverId = trackingRuntime.driverId || useSessionStore.getState().driverId;
  if (!driverId) return null;
  const tenantId = trackingRuntime.tenantId || undefined;
  return tenantId ? { driverId, tenantId } : { driverId };
}

/**
 * Marca a identidade da sessão na fila. Chamado no boot (sessão restaurada) e
 * quando `/driver/me` resolve o motorista. **Nunca apaga ação pendente.**
 */
export function syncQueueSessionOwner(): void {
  queuePersistence.setSessionOwner(currentQueueOwner());
}

/**
 * Persistência durável da fila. Resolve só quando o snapshot foi escrito — é
 * o que permite à UI afirmar “ação salva” com segurança (prompt 3.1).
 */
export function persistOfflineQueue(): Promise<void> {
  return queuePersistence.persist();
}

/**
 * IDs de entrega com ação pendente na fila offline.
 *
 * É o que permite à UI mostrar "Aguardando sincronização" sem adivinhar: o
 * status do servidor não sabe o que ainda não subiu. Ações `location` não
 * pertencem a uma entrega e ficam de fora. Itens de outro motorista também
 * ficam de fora — eles não são desta sessão e não devem virar selo na tela.
 */
export function pendingSyncDeliveryIds(owner: QueueOwner | null = currentQueueOwner()): string[] {
  const ids = new Set<string>();
  for (const item of deliveryQueue.storage.all()) {
    if (item.status !== "pending") continue;
    if (item.kind === "location") continue;
    if (!item.deliveryId) continue;
    if (owner && !ownerMatches(item.owner, owner)) continue;
    ids.add(item.deliveryId);
  }
  return [...ids];
}

/**
 * Replay da fila offline fora de uma tela (usado pelo monitor de conexão do
 * App): só roda com canal ativo e identidade conhecida; sem isso a fila fica
 * intacta para o próximo tick.
 */
export async function flushPendingQueue(): Promise<void> {
  if (useConnectionStore.getState().connection.mode === "offline") return;
  const owner = currentQueueOwner();
  if (!owner) return;
  queuePersistence.setSessionOwner(owner);
  queuePersistence.claimUnowned(owner);
  await deliveryQueue.flush(makeTransport(), { owner });
}

/**
 * Logout explícito: a sessão sai, **a fila fica** — ações não sincronizadas
 * são preservadas para a próxima sessão do mesmo motorista e deixam de ser
 * reproduzidas por qualquer outra identidade (filtro por owner no flush).
 */
export function onSessionClosed(): { held: number } {
  const held = queuePersistence.heldForOtherOwner(null).length;
  queuePersistence.setSessionOwner(null);
  return { held };
}

/** Descarte explícito e rastreável de uma ação (única forma de remover). */
export function discardQueueItem(clientActionId: string, reason: string): boolean {
  return queuePersistence.discard(clientActionId, reason);
}

/** Diagnóstico (tela de suporte/teste): estado real da persistência da fila. */
export function offlineQueuePersistenceState(): {
  hydrated: boolean;
  items: number;
  owner: QueueOwner | null;
  heldForOtherOwner: number;
  hydrateError: string | null;
  writeError: string | null;
} {
  return {
    hydrated: queuePersistence.isHydrated,
    items: queuePersistence.size(),
    owner: queuePersistence.getSessionOwner(),
    heldForOtherOwner: queuePersistence.heldForOtherOwner(currentQueueOwner()).length,
    hydrateError: queuePersistence.lastHydrateError,
    writeError: queuePersistence.lastWriteError,
  };
}

// ── Rastreamento (F2.5) ──────────────────────────────────────

/**
 * Estado de runtime do rastreamento — preenchido pelo /driver/me (intervalo
 * e janela LGPD do servidor) e pelas entregas visíveis (statuses p/ o gate).
 * workWindow null ⇒ fail-closed (nada coleta até o servidor informar).
 */
const trackingRuntime = {
  statuses: [] as string[],
  workWindow: null as string | null,
  intervalSeconds: 120,
  relayToken: "",
  driverId: "",
  tenantId: "default",
};

/** geolocation — import direto (lib nativa autolinkada no shell android/). */
import Geolocation from "@react-native-community/geolocation";

function getGeolocation(): {
  watchPosition: (ok: (p: { coords: { latitude: number; longitude: number; accuracy?: number | null; speed?: number | null; heading?: number | null }; timestamp: number }) => void, err: (e: { message?: string; code?: number }) => void, opts?: Record<string, unknown>) => number;
  clearWatch: (id: number) => void;
} {
  return Geolocation;
}

/**
 * Fase 5: captura em segundo plano.
 *
 * A lib nativa (@ikolvi/tracelet) entra atrás do adaptador; se ela não
 * estiver disponível (autolink pendente, iOS sem pod), o adaptador cai no
 * `foregroundWatch` abaixo — o rastreio continua funcionando em primeiro plano.
 */
const foregroundWatch = (onPosition: (pos: GpsPosition) => void, onError: (e: Error) => void) => {
  const geo = getGeolocation();
  const watchId = geo.watchPosition(
    (p) =>
      onPosition({
        latitude: p.coords.latitude,
        longitude: p.coords.longitude,
        accuracy: p.coords.accuracy ?? undefined,
        speed: p.coords.speed ?? undefined,
        bearing: p.coords.heading ?? undefined,
        timestamp: p.timestamp,
      }),
    (e) => onError(new Error(e.message ?? `GPS erro ${e.code ?? "?"}`)),
    { enableHighAccuracy: true, distanceFilter: 10, timeout: 15_000, maximumAge: 30_000 },
  );
  return () => geo.clearWatch(watchId);
};

const backgroundTracking = createBackgroundTracking({
  // Fase 4: foreground service próprio (Kotlin) exposto como `TraceletLike`.
  // `null` quando o módulo não está no build (iOS/teste) ⇒ cai no
  // foregroundWatch abaixo, exatamente como antes. A lib `@ikolvi/tracelet`
  // continua fora do build (publicada quebrada — ver mobile/README.md).
  tracelet: resolveNativeBackgroundTracking(),
  fallback: foregroundWatch,
  log: (level, message) => {
    if (level === "warn") console.warn(`[tracking] ${message}`);
    else console.log(`[tracking] ${message}`);
  },
});

/** Relay recusou a credencial assinada: limpa estado + Keystore. */
function clearSignedRelayCredential(): void {
  useSessionStore.setState({ relayDriverToken: null });
  void getRelayTokenStorage().clear().catch(() => undefined);
}

let trackingController: TrackingController | null = null;

/** Controller singleton do rastreamento (gate B2 + cadência + roteamento). */
export function getTrackingController(): TrackingController {
  if (trackingController) return trackingController;
  const deps: TrackingDeps = {
    fetchFn: authorizedFetch,
    now: () => Date.now(),
    log: (level, message) => {
      if (level === "warn") console.warn(`[tracking] ${message}`);
      else console.log(`[tracking] ${message}`);
    },
    getSnapshot: () => ({
      statuses: trackingRuntime.statuses,
      workWindow: trackingRuntime.workWindow,
      intervalSeconds: trackingRuntime.intervalSeconds,
      token: useSessionStore.getState().accessToken ?? "",
      relayToken: trackingRuntime.relayToken,
      relayDriverToken: useSessionStore.getState().relayDriverToken,
      onSignedRelayRejected: clearSignedRelayCredential,
      driverId: trackingRuntime.driverId || useSessionStore.getState().driverId || "",
      tenantId: trackingRuntime.tenantId,
      connection: useConnectionStore.getState().connection,
    }),
    // Fase 5: background real via @ikolvi/tracelet (com fallback de
    // primeiro plano). O gate/cadência/fila continuam no controller.
    watch: (onPosition, onError) => backgroundTracking.watch(onPosition, onError),
    queue: deliveryQueue,
  };
  trackingController = new TrackingController(deps);
  return trackingController;
}

/**
 * Liga o gate do rastreamento às entregas visíveis (mesma semântica B2 do
 * desktop) e ao /driver/me (intervalo + janela LGPD). Usar em UMA tela viva
 * (RouteToday) — o controller é singleton e sobrevive à navegação.
 */
export function useTrackingGate(deliveries: RouteDelivery[]): void {
  const token = useSessionStore((s) => s.accessToken);
  // LGPD: rastreamento só inicia com aceite vigente. Recusa (ou falta de
  // decisão) mantém o controller parado — o app continua utilizável.
  const consentAccepted = useSessionStore(
    (s) => !!s.consentAcceptedAt && s.consentVersion === CONSENT_VERSION,
  );
  const { connection, relayToken } = useConnectionStore();
  const statusesKey = useMemo(() => deliveries.map((d) => d.status).join(","), [deliveries]);

  // Perfil do entregador: intervalo configurável + janela LGPD do servidor.
  useEffect(() => {
    if (!token || connection.mode === "offline" || !connection.baseUrl) return;
    let alive = true;
    void fetchDriverMe(authorizedFetch, connection.baseUrl, token)
      .then((me) => {
        if (!alive) return;
        trackingRuntime.workWindow = me.work_hours ?? null;
        trackingRuntime.intervalSeconds = me.tracking_interval_seconds;
        trackingRuntime.driverId = me.driver_id;
        trackingRuntime.tenantId = me.tenant_id || "default";
        // Identidade resolvida: passa a ser o dono da fila e adota os itens
        // enfileirados antes do /driver/me (mesmo processo, mesmo motorista).
        syncQueueSessionOwner();
        const owner = currentQueueOwner();
        if (owner) queuePersistence.claimUnowned(owner);
      })
      .catch(() => undefined); // offline p/ /me: mantém fail-closed
    return () => {
      alive = false;
    };
  }, [token, connection.mode, connection.baseUrl]);

  useEffect(() => {
    trackingRuntime.statuses = statusesKey ? statusesKey.split(",") : [];
    trackingRuntime.relayToken = relayToken;
  }, [statusesKey, relayToken]);

  // Sessão + consentimento controlam o ciclo de vida: sem login ou sem aceite
  // ⇒ rastreamento parado.
  useEffect(() => {
    const controller = getTrackingController();
    if (token && consentAccepted) {
      // Android 13+: sem POST_NOTIFICATIONS o foreground service se recusa a
      // iniciar (rastreamento oculto não existe). Pede com o app visível.
      void requestNotificationPermission();
      controller.start();
    } else {
      controller.stop();
    }
  }, [token, consentAccepted]);
}

/**
 * Fase 5.3 — geofencing por entrega.
 *
 * Registra um fence (~150 m). No ENTER, a UI deve apenas SUGERIR "marcar como
 * chegou" — nunca concluir a entrega sozinho.
 *
 * TODO(geofence-enter): ligar o evento de entry do fence ao botão "cheguei"
 * na tela da rota. O DTO atual (`RouteDelivery`) não carrega lat/lng do
 * endereço, então quem chamar precisa passar as coordenadas da entrega.
 */
export function registerDeliveryGeofence(delivery: {
  delivery_id: string;
  latitude: number;
  longitude: number;
}): Promise<boolean> {
  return backgroundTracking.addDeliveryGeofence({
    id: delivery.delivery_id,
    latitude: delivery.latitude,
    longitude: delivery.longitude,
  });
}

function toRoute(d: DeliveryDTO): RouteDelivery {
  return {
    delivery_id: d.delivery_id,
    customer_name: d.customer_name,
    address: d.address,
    status: d.status,
    latitude: d.latitude,
    longitude: d.longitude,
  };
}

function toDetail(d: DeliveryDTO): DeliveryDetail {
  return {
    delivery_id: d.delivery_id,
    customer_name: d.customer_name,
    address: d.address,
    phone: d.phone ?? "",
    status: d.status,
    latitude: d.latitude,
    longitude: d.longitude,
  };
}

/**
 * Transporte da fila (F2.5: agora também roteia posições "location").
 * Lê os stores no momento do envio (a conexão pode ter mudado desde o
 * enqueue): lan → backend com JWT · cloud → relay com X-Relay-Token.
 * Lança em falha — o OfflineQueue aplica o backoff.
 */
export function makeTransport() {
  return async (item: QueueItem) => {
    const { connection, relayToken } = useConnectionStore.getState();
    const { accessToken, driverId, relayDriverToken } = useSessionStore.getState();
    const token = accessToken ?? "";

    if (item.kind === "location") {
      // driver_id da sessão só existe no QR; no login/boot quem resolve é
      // o /driver/me (trackingRuntime) — sem isto a fila nunca usava a
      // credencial assinada após login comum.
      const effectiveDriverId = trackingRuntime.driverId || driverId || "";
      // Relay: assinado do entregador preferido; legado só no dual-accept.
      const relayCredential = chooseRelayCredential({
        signedToken: relayDriverToken,
        legacyToken: relayToken,
        driverId: effectiveDriverId,
      });
      if (connection.mode === "cloud" && connection.baseUrl && relayCredential.token && effectiveDriverId) {
        const positions = [
          {
            lat: Number(item.payload.latitude),
            lng: Number(item.payload.longitude),
            speed: (item.payload.speed as number) ?? null,
            heading: (item.payload.bearing as number) ?? null,
            accuracy: (item.payload.accuracy as number) ?? null,
            recorded_at: (item.payload.recorded_at as string) ?? null,
          },
        ];
        try {
          await postDriverLocationRelay(authorizedFetch, connection.baseUrl, relayCredential.token, {
            driverId: effectiveDriverId,
            tenantId: "default",
            positions,
          });
          return;
        } catch (error) {
          const status = (error as { status?: number })?.status;
          if (relayCredential.kind !== "signed" || (status !== 401 && status !== 403)) throw error;
          // Revogação/rotação: limpa a credencial morta e tenta o legado;
          // sem legado, cai para o direto com JWT abaixo.
          clearSignedRelayCredential();
          if (relayToken && relayToken !== relayCredential.token) {
            await postDriverLocationRelay(authorizedFetch, connection.baseUrl, relayToken, {
              driverId: effectiveDriverId,
              tenantId: "default",
              positions,
            });
            return;
          }
        }
      }
      // Home Server direto: LAN ou endpoint público (JWT do entregador).
      if (connection.baseUrl && token) {
        await postDriverLocation(authorizedFetch, connection.baseUrl, token, {
          latitude: Number(item.payload.latitude),
          longitude: Number(item.payload.longitude),
          accuracy: item.payload.accuracy as number | undefined,
          speed: item.payload.speed as number | undefined,
          bearing: item.payload.bearing as number | undefined,
        });
        return;
      }
      throw new Error("offline — posição aguarda canal");
    }

    if (!item.deliveryId) throw new Error("ação sem deliveryId");
    await postDeliveryAction(authorizedFetch, connection.baseUrl ?? "", token, {
      deliveryId: item.deliveryId,
      action: item.kind,
      clientActionId: item.client_action_id,
      payload: item.payload,
    });
  };
}

// ── Login (wired) ────────────────────────────────────────────
//
// Autentica na auth PRINCIPAL (`/auth/login`): o entregador é um usuário com
// role DRIVER. O `must_change_password` resultante decide se o app vai para a
// tela de troca antes de qualquer tela do entregador (gate no RootNavigator).

export function LoginScreenWired() {
  const setSession = useSessionStore((s) => s.setSession);
  const connection = useConnectionStore((s) => s.connection);
  const checking = useConnectionStore((s) => s.checking);
  const reconnecting = useConnectionStore((s) => s.reconnecting);

  /**
   * Garante um canal ativo antes de autenticar. O entregador não configura
   * endereço: o app sonda o endpoint público e, se o build tiver fallback LAN
   * homologado, tenta a LAN. Sem resposta, o erro é explícito.
   */
  const ensureConnection = useCallback(async () => {
    const current = useConnectionStore.getState().connection;
    if (current.baseUrl) return current;
    return refreshConnection(networkFetch);
  }, []);

  const doLogin = useCallback(
    async (username: string, password: string) => {
      let active = await ensureConnection();
      if (!active.baseUrl) {
        throw new Error(
          "Home Server inacessível — verifique o Wi-Fi do depósito ou tente novamente.",
        );
      }

      let result;
      try {
        result = await operatorLogin(networkFetch, active.baseUrl, username, password);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "";
        if (err instanceof Error && err.name === "PasswordChangeRequiredError") throw err;

        // Uma revalidação antes de culpar credenciais: o canal pode ter caído
        // entre o boot e o toque em Entrar.
        if (/Network request failed|timed? ?out|Failed to fetch/i.test(msg)) {
          const retry = await refreshConnection(networkFetch);
          if (!retry.baseUrl) {
            throw new Error(
              "Não foi possível falar com o Home Server. Verifique a rede e tente novamente.",
            );
          }
          result = await operatorLogin(networkFetch, retry.baseUrl, username, password);
        } else if (/HTTP 40[01]/i.test(msg) || /credenciais|password|username/i.test(msg)) {
          throw new Error("Usuário ou senha inválidos.");
        } else {
          throw err instanceof Error ? err : new Error("Falha no login.");
        }
      }

      const access = result.access_token || result.token || "";
      // driver_id é resolvido pelo /driver/me; aqui só a sessão.
      setSession({
        access_token: access,
        refresh_token: result.refresh_token,
        driver_id: "",
        relay_driver_token: result.relay_driver_token ?? null,
      });
      useSessionStore.setState({
        username,
        mustChangePassword: Boolean(result.user?.must_change_password),
      });
      return { access_token: access, refresh_token: result.refresh_token, driver_id: "" };
    },
    [ensureConnection, setSession]
  );

  /**
   * Vinculação por QR Code (D2). O payload já chega validado pelo
   * `PairingScreen`; aqui garantimos o canal, trocamos o QR pela sessão DRIVER
   * e publicamos no store — o mesmo caminho do login, sem senha.
   */
  const doPairQr = useCallback(
    async (payload: string) => {
      const active = await ensureConnection();
      if (!active.baseUrl) {
        throw new Error(
          "Home Server inacessível — não foi possível vincular o aparelho agora.",
        );
      }

      const installationId = await getInstallationId();
      const deviceName = Platform.OS === "android" ? "Android" : Platform.OS === "ios" ? "iOS" : "Device";
      const session = await consumeQrChallenge(
        networkFetch,
        active.baseUrl,
        payload,
        deviceName,
        installationId,
      );

      const access = session.access_token || session.token || "";
      const driverId = session.user?.driver_id ?? "";
      setSession({
        access_token: access,
        refresh_token: session.refresh_token,
        driver_id: driverId,
        relay_driver_token: session.relay_driver_token ?? null,
      });
      useSessionStore.setState({
        username: session.user?.username ?? null,
        mustChangePassword: Boolean(session.user?.must_change_password),
      });
    },
    [ensureConnection, setSession]
  );

  return (
    <LoginScreen
      onLogin={() => undefined}
      doLogin={doLogin}
      doPairQr={doPairQr}
      connectionMode={checking ? "checking" : connection.mode}
      checking={checking}
      reconnecting={reconnecting}
      baseUrl={connection.baseUrl}
      onRetryConnection={() => void refreshConnection(networkFetch)}
    />
  );
}

// ── Troca de senha obrigatória (wired) ───────────────────────

export function ChangePasswordScreenWired() {
  const accessToken = useSessionStore((s) => s.accessToken);
  const username = useSessionStore((s) => s.username);
  const clearSession = useSessionStore((s) => s.clearSession);
  const setMustChangePassword = useSessionStore((s) => s.setMustChangePassword);

  const onSubmit = useCallback(
    async (currentPassword: string, newPassword: string) => {
      const { connection } = useConnectionStore.getState();
      if (!connection.baseUrl || !accessToken) throw new Error("Sem conexão com o depósito.");
      await changePassword(authorizedFetch, connection.baseUrl, accessToken, currentPassword, newPassword);
      // Backend limpou a flag; o gate libera as telas do entregador.
      setMustChangePassword(false);
    },
    [accessToken, setMustChangePassword]
  );

  // Logout descarta a sessão mas NÃO a fila: ações não sincronizadas ficam
  // guardadas para o próximo login do mesmo motorista (onSessionClosed).
  const onLogout = useCallback(() => {
    // Revogação no servidor é best-effort: sem rede o logout local acontece
    // do mesmo jeito e a fila offline é preservada.
    const { connection } = useConnectionStore.getState();
    if (connection.baseUrl && accessToken) {
      void logoutSession(authorizedFetch, connection.baseUrl, accessToken);
    }
    onSessionClosed();
    clearSession();
  }, [clearSession, accessToken]);

  return <ChangePasswordScreen username={username} onSubmit={onSubmit} onLogout={onLogout} />;
}

// ── Realtime (wired) ─────────────────────────────────────────
//
// Conecta no canal `driver:{driver_id}` do backend. Um fechamento 4003
// ("Password change required") é estado de app → levanta o gate, sem
// reconectar em loop.

export function useDriverRealtime(opts?: { onRouteOptimized?: (orderedIds: string[]) => void }): void {
  const token = useSessionStore((s) => s.accessToken);
  const connection = useConnectionStore((s) => s.connection);
  const setMustChangePassword = useSessionStore((s) => s.setMustChangePassword);
  const socketRef = useRef<{ close: () => void } | null>(null);

  useEffect(() => {
    if (!token || connection.mode === "offline" || !connection.baseUrl) return;

    let closed = false;
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (closed) return;
      const socket = new WebSocket(driverWsUrl(connection.baseUrl as string, token));
      socketRef.current = socket;
      attachDriverSocket({
        socket,
        onEvent: (data: unknown) => {
          // Fase 8: reordenação da rota por evento (decisão 13).
          const msg = data as Record<string, unknown> | null;
          if (msg && msg.type === "route.optimized" && msg.data) {
            const d = msg.data as Record<string, unknown>;
            const ids = d.ordered_delivery_ids;
            if (Array.isArray(ids) && ids.length > 0) {
              opts?.onRouteOptimized?.(ids as string[]);
            }
          }
        },
        onOpen: () => {
          attempt = 0;
        },
        onPasswordChangeRequired: () => setMustChangePassword(true),
        onClose: () => {
          if (closed) return;
          attempt += 1;
          timer = setTimeout(connect, reconnectDelay(attempt));
        },
        log: (message) => console.log(`[ws] ${message}`),
      });
    };
    connect();

    return () => {
      closed = true;
      if (timer) clearTimeout(timer);
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [token, connection.mode, connection.baseUrl, setMustChangePassword]);
}

// ── Rota do dia (wired) ─────────────────────────────────────

export function RouteTodayScreenWired({ navigation }: NativeStackScreenProps<RootStackParamList, "RouteToday">) {
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();
  const [deliveries, setDeliveries] = useState<RouteDelivery[]>([]);
  const [error, setError] = useState<string | null>(null);
  // Estado de dados do dashboard (briefing §5.2): primeira carga, falha e hora
  // da última resposta boa. A tela decide o que mostrar a partir disso.
  const [loading, setLoading] = useState(true);
  const [dataError, setDataError] = useState(false);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<number | null>(null);
  // Fase 7.5: km do dia (calculado do histórico no backend).
  const [todayDistanceKm, setTodayDistanceKm] = useState<number | null>(null);
  // Estado confirmado pelo servidor — não é inferido da conexão.
  const [availability, setAvailability] = useState<DriverAvailability>("AVAILABLE");
  const [availabilityBusy, setAvailabilityBusy] = useState(false);
  // Nome exibido no cabeçalho (vem do /driver/me; null até resolver).
  const [driverName, setDriverName] = useState<string | null>(null);
  // Fase 4: estado real do GPS (valid/imprecisa/desatualizada/negada).
  const { state: locationState } = useLocationStatus();

  const reload = useCallback(async () => {
    if (!token || !connection.baseUrl) {
      // Offline: mostra o último snapshot em memória (a fila reenvia as ações).
      // Sem snapshot não há contador verdadeiro — a tela vai para o estado
      // próprio em vez de exibir "0 de 0".
      setLoading(false);
      setDataError(true);
      return;
    }
    try {
      const list = await fetchMyDeliveries(authorizedFetch, connection.baseUrl, token);
      setDeliveries(list.map(toRoute));
      setError(null);
      setDataError(false);
      setLastUpdatedAt(Date.now());
    } catch {
      setError("Não foi possível atualizar a rota — confira a conexão.");
      setDataError(true);
    } finally {
      setLoading(false);
    }
  }, [token, connection.baseUrl]);

  const reloadDistance = useCallback(async () => {
    if (!token || !connection.baseUrl) return;
    try {
      const me = await fetchDriverMe(authorizedFetch, connection.baseUrl, token);
      setTodayDistanceKm(me.today_distance_km ?? 0);
      setDriverName(me.name ?? null);
      setAvailability(normalizeAvailability(me.status));
      // Fonte compartilhada com a tela de perfil (mesmo dado, mesmo momento).
      useDriverProfileStore.getState().setFromMe(me);
      // Motorista resolvido: identidade da fila + adoção de itens órfãos.
      syncQueueSessionOwner();
      const owner = currentQueueOwner();
      if (owner) queuePersistence.claimUnowned(owner);
    } catch {
      // offline: mantém o último valor conhecido na tela
    }
  }, [token, connection.baseUrl]);

  const toggleAvailability = useCallback(async () => {
    if (!token || !connection.baseUrl) {
      setError("Sem conexão — não foi possível alterar sua disponibilidade.");
      return;
    }
    const next = nextAvailability(availability);
    setAvailabilityBusy(true);
    try {
      const res = await setDriverAvailability(authorizedFetch, connection.baseUrl, token, next);
      const confirmed = normalizeAvailability(res.status);
      setAvailability(confirmed);
      useDriverProfileStore.getState().setAvailability(confirmed);
      setError(null);
    } catch {
      setError("Não foi possível atualizar sua disponibilidade — confira a conexão.");
    } finally {
      setAvailabilityBusy(false);
    }
  }, [token, connection.baseUrl, availability]);

  useEffect(() => {
    void reload();
  }, [reload]);

  useEffect(() => {
    void reloadDistance();
    const timer = setInterval(() => void reloadDistance(), 60_000);
    return () => clearInterval(timer);
  }, [reloadDistance]);

  // Replay da fila ao ficar online (C4.3: confirmação offline → sync depois).
  const flushQueue = useCallback(async () => {
    if (useConnectionStore.getState().connection.mode === "offline") return;
    // Identidade ainda desconhecida (boot antes do /driver/me): nada é
    // reproduzido — a fila fica intacta e o próximo tick reenvia.
    const owner = currentQueueOwner();
    if (!owner) return;
    queuePersistence.setSessionOwner(owner);
    queuePersistence.claimUnowned(owner);
    await deliveryQueue.flush(makeTransport(), { owner });
    await reload();
  }, [reload]);

  useEffect(() => {
    if (connection.mode !== "offline") void flushQueue();
  }, [connection.mode, flushQueue]);

  // F2.5: gate de rastreamento acompanha as entregas desta tela (auto on/off).
  useTrackingGate(deliveries);
  // Realtime: eventos do canal driver:{driver_id} + gate de senha (4003).
  // Fase 8: ao receber route.optimized, reordena os ids conhecidos e dispara
  // refetch para completar (decisão 13).
  useDriverRealtime({
    onRouteOptimized: useCallback(
      (orderedIds: string[]) => {
        setDeliveries((prev) => {
          const byId = new Map(prev.map((d) => [d.delivery_id, d]));
          const reordered: RouteDelivery[] = [];
          for (const id of orderedIds) {
            const d = byId.get(id);
            if (d) {
              reordered.push(d);
              byId.delete(id);
            }
          }
          // Desconhecidos ficam no fim (nunca perde entrega da tela).
          for (const d of byId.values()) {
            reordered.push(d);
          }
          return reordered;
        });
        // Refetch para pegar entregas que o evento não conhecia.
        void reload();
      },
      [reload],
    ),
  });

  return (
    <View style={{ flex: 1 }}>
      {connection.mode === "offline" ? (
        <Banner tone="warning">Sem conexão — as ações ficam salvas e sincronizam depois</Banner>
      ) : null}
      {error ? <Banner tone="danger">{error}</Banner> : null}
      <RouteTodayScreen
        deliveries={deliveries}
        loading={loading}
        dataError={dataError}
        lastUpdatedAt={lastUpdatedAt}
        onRetry={() => void reload()}
        todayDistanceKm={todayDistanceKm ?? undefined}
        availability={availability}
        availabilityBusy={availabilityBusy}
        driverName={driverName}
        connectionMode={connection.mode}
        locationState={locationState}
        onNavigateDelivery={(delivery) => {
          void openNavigation(
            { address: delivery.address, latitude: delivery.latitude, longitude: delivery.longitude },
            { canOpenUrl: (url) => Linking.canOpenURL(url), openUrl: (url) => Linking.openURL(url) },
          ).then((result) => {
            if (!result.opened) setError(result.reason ?? "Não foi possível abrir a navegação.");
          });
        }}
        onToggleAvailability={() => void toggleAvailability()}
        onStartRoute={() => {
          // F2.5: rastreio já liga sozinho com entrega atribuída (gate B2);
          // o botão antecipa/força a vontade do entregador.
          getTrackingController().setOverride(true);
        }}
        onOpenDelivery={(deliveryId) => navigation.navigate("DeliveryDetail", { deliveryId })}
        onOpenDeliveries={() => navigation.navigate("Deliveries")}
        onOpenHistory={() => navigation.navigate("History")}
        onOpenProfile={() => navigation.navigate("Profile")}
        onOpenAssistant={() => navigation.navigate("Assistant")}
      />
    </View>
  );
}

// ── Entregas (wired) ────────────────────────────────────────

/**
 * Aba "Entregas": a lista operacional com filtros por situação.
 *
 * Compartilha a MESMA fonte de dados e a MESMA fila offline da tela Início.
 * Não chama `useTrackingGate` de propósito: o gate é singleton e pertence à
 * tela viva da rota — duas telas disputando o gate mudaria a cadência de
 * rastreio do entregador.
 */
export function DeliveriesScreenWired({ navigation }: DeliveriesScreenWiredProps) {
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();
  const [deliveries, setDeliveries] = useState<RouteDelivery[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [pendingSyncIds, setPendingSyncIds] = useState<string[]>([]);

  const syncPendingIds = useCallback(() => {
    setPendingSyncIds(pendingSyncDeliveryIds());
  }, []);

  const load = useCallback(
    async (mode: "initial" | "refresh") => {
      if (mode === "refresh") setRefreshing(true);
      try {
        if (!token || !connection.baseUrl) {
          // Offline: mantém o último snapshot em memória; a fila reenvia depois.
          setError(
            connection.mode === "offline"
              ? "Sem conexão — exibindo a última rota sincronizada neste aparelho."
              : null,
          );
          return;
        }
        const list = await fetchMyDeliveries(authorizedFetch, connection.baseUrl, token);
        setDeliveries(list.map(toRoute));
        setError(null);
      } catch {
        setError("Não foi possível atualizar a rota — confira a conexão.");
      } finally {
        setLoading(false);
        setRefreshing(false);
        syncPendingIds();
      }
    },
    [token, connection.baseUrl, connection.mode, syncPendingIds],
  );

  useEffect(() => {
    void load("initial");
  }, [load]);

  // O selo de sincronização acompanha a fila: reavalia ao voltar para a aba e
  // a cada 15 s (barato: lê o snapshot em memória, sem rede).
  useEffect(() => {
    syncPendingIds();
    const timer = setInterval(syncPendingIds, 15_000);
    const unsubscribe = navigation.addListener("focus", syncPendingIds);
    return () => {
      clearInterval(timer);
      unsubscribe();
    };
  }, [navigation, syncPendingIds]);

  const openNavigationTo = useCallback((delivery: RouteDelivery) => {
    void openNavigation(
      { address: delivery.address, latitude: delivery.latitude, longitude: delivery.longitude },
      { canOpenUrl: (url) => Linking.canOpenURL(url), openUrl: (url) => Linking.openURL(url) },
    ).then((result) => {
      if (!result.opened) setError(result.reason ?? "Não foi possível abrir a navegação.");
    });
  }, []);

  return (
    <View style={{ flex: 1 }}>
      {connection.mode === "offline" ? (
        <Banner tone="warning">Sem conexão — as ações ficam salvas e sincronizam depois</Banner>
      ) : null}
      <DeliveriesScreen
        deliveries={deliveries}
        loading={loading}
        refreshing={refreshing}
        error={error}
        pendingSyncIds={pendingSyncIds}
        connectionMode={connection.mode}
        onRefresh={() => void load("refresh")}
        onNavigateDelivery={openNavigationTo}
        onOpenDelivery={(deliveryId) => navigation.navigate("DeliveryDetail", { deliveryId })}
        onOpenToday={() => navigation.navigate("RouteToday")}
        onOpenHistory={() => navigation.navigate("History")}
        onOpenProfile={() => navigation.navigate("Profile")}
      />
    </View>
  );
}

// ── Histórico de entregas (wired) ───────────────────────────

export function HistoryScreenWired({ navigation }: HistoryScreenWiredProps) {
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (mode: "initial" | "more" | "refresh") => {
      if (!token || !connection.baseUrl) {
        setError("Sem conexão — o histórico precisa do servidor.");
        return;
      }
      if (mode === "more" && (loading || !hasMore)) return;
      if (mode === "refresh") setRefreshing(true);
      else setLoading(true);
      try {
        const offset = mode === "more" ? items.length : 0;
        const page = await fetchDeliveryHistory(authorizedFetch, connection.baseUrl, token, {
          limit: 20,
          offset,
        });
        const incoming = toHistoryItems(page);
        setItems((prev) => (mode === "more" ? mergeHistoryPages(prev, incoming) : incoming));
        setHasMore(page.hasMore);
        setError(null);
      } catch {
        setError("Não foi possível carregar o histórico — confira a conexão.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [token, connection.baseUrl, loading, hasMore, items.length],
  );

  useEffect(() => {
    void load("initial");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, connection.baseUrl]);

  return (
    <HistoryScreen
      items={items}
      loading={loading}
      refreshing={refreshing}
      error={error}
      hasMore={hasMore}
      onRefresh={() => void load("refresh")}
      onLoadMore={() => void load("more")}
      onOpenToday={() => navigation.navigate("RouteToday")}
      onOpenDeliveries={() => navigation.navigate("Deliveries")}
      onOpenProfile={() => navigation.navigate("Profile")}
    />
  );
}

// ── Perfil do entregador (wired) ────────────────────────────

/**
 * Encerra a sessão preservando a fila offline (mesma política do gate de
 * senha): revogação no servidor é best-effort; logout local acontece sempre.
 */
function endSession(): void {
  const { connection } = useConnectionStore.getState();
  const token = useSessionStore.getState().accessToken;
  if (connection.baseUrl && token) {
    void logoutSession(authorizedFetch, connection.baseUrl, token);
  }
  onSessionClosed();
  useSessionStore.getState().clearSession();
  useDriverProfileStore.getState().reset();
}

export function ProfileScreenWired({ navigation }: ProfileScreenWiredProps) {
  const { connection } = useConnectionStore();
  const profile = useDriverProfileStore();
  const accessToken = useSessionStore((s) => s.accessToken);
  const consentVersion = useSessionStore((s) => s.consentVersion);
  const consentAcceptedAt = useSessionStore((s) => s.consentAcceptedAt);
  const consentDeclinedAt = useSessionStore((s) => s.consentDeclinedAt);
  const { state: locationState } = useLocationStatus();
  const [pendingQueue, setPendingQueue] = useState(() =>
    deliveryQueue.storage.all().filter((item) => item.status === "pending").length,
  );
  const [availabilityBusy, setAvailabilityBusy] = useState(false);

  // A fila muda por fora (flush em background). Recalcula ao montar e a cada
  // 15 s enquanto o perfil estiver visível — barato e sem timer eterno.
  useEffect(() => {
    const update = () =>
      setPendingQueue(deliveryQueue.storage.all().filter((i) => i.status === "pending").length);
    update();
    const timer = setInterval(update, 15_000);
    return () => clearInterval(timer);
  }, []);

  const toggleAvailability = useCallback(async () => {
    if (!accessToken || !connection.baseUrl) {
      Alert.alert("Sem conexão", "Não foi possível alterar sua disponibilidade agora.");
      return;
    }
    const next = nextAvailability(profile.availability);
    setAvailabilityBusy(true);
    try {
      const res = await setDriverAvailability(
        authorizedFetch,
        connection.baseUrl,
        accessToken,
        next,
      );
      useDriverProfileStore.getState().setAvailability(normalizeAvailability(res.status));
    } catch {
      Alert.alert("Disponibilidade", "Não foi possível atualizar sua disponibilidade.");
    } finally {
      setAvailabilityBusy(false);
    }
  }, [accessToken, connection.baseUrl, profile.availability]);

  const confirmLogout = useCallback(() => {
    Alert.alert(
      "Sair da conta",
      "As ações ainda não sincronizadas ficam guardadas neste aparelho para o próximo login.",
      [
        { text: "Cancelar", style: "cancel" },
        {
          text: "Sair",
          style: "destructive",
          onPress: () => {
            endSession();
          },
        },
      ],
    );
  }, []);

  return (
    <ProfileScreen
      driverName={profile.name}
      driverId={profile.driverId}
      phone={profile.phone}
      tenantId={profile.tenantId}
      workHours={profile.workHours}
      trackingIntervalSeconds={profile.trackingIntervalSeconds}
      todayDistanceKm={profile.todayDistanceKm}
      availability={profile.availability}
      availabilityBusy={availabilityBusy}
      onToggleAvailability={() => void toggleAvailability()}
      connectionMode={connection.mode}
      locationState={locationState}
      serverHost={connection.baseUrl ? serverHostname(connection.baseUrl) : null}
      pendingQueue={pendingQueue}
      appVersion={APP_VERSION.versionName}
      versionCode={APP_VERSION.versionCode}
      consentVersion={consentVersion}
      consentAcceptedAt={consentAcceptedAt}
      consentDeclinedAt={consentDeclinedAt}
      onOpenToday={() => navigation.navigate("RouteToday")}
      onOpenDeliveries={() => navigation.navigate("Deliveries")}
      onOpenHistory={() => navigation.navigate("History")}
      onLogout={confirmLogout}
    />
  );
}

// ── Detalhe da entrega (wired) ──────────────────────────────

export function DeliveryDetailScreenWired({
  route,
  navigation,
}: NativeStackScreenProps<RootStackParamList, "DeliveryDetail">) {
  const { deliveryId } = route.params;
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();
  const [delivery, setDelivery] = useState<DeliveryDetail | null>(null);
  // Evita toque duplicado: só uma ação em voo/na fila por vez (o backend
  // recusaria um replay sem client_action_id com INVALID_STATE 400).
  const [pendingAction, setPendingAction] = useState<DeliveryFlowAction | null>(null);
  // Falha de gravação durável da fila — precisa ficar visível (prompt 3.1):
  // não se pode anunciar "salvo" com o snapshot desatualizado.
  const [persistError, setPersistError] = useState<string | null>(null);
  // Fase 2: o comprovante só leva coordenada quando há leitura VÁLIDA
  // (≤100 m e ≤2 min). Imprecisa/velha não vira prova de local.
  const location = useLocationStatus();

  const proofCoordinates = useCallback((): Record<string, unknown> => {
    if (location.state.kind !== "valid") return {};
    const fix = location.state.fix;
    return {
      latitude: fix.latitude,
      longitude: fix.longitude,
      ...(typeof fix.accuracy === "number" ? { accuracy_m: fix.accuracy } : {}),
      client_timestamp: new Date(fix.timestamp).toISOString(),
    };
  }, [location.state]);

  const refreshDelivery = useCallback(async () => {
    if (!token || !connection.baseUrl) return;
    try {
      const list = await fetchMyDeliveries(authorizedFetch, connection.baseUrl, token);
      const found = list.find((d) => d.delivery_id === deliveryId);
      if (found) setDelivery(toDetail(found));
    } catch {
      // Sem canal ou erro de leitura: mantém o último estado conhecido. A tela
      // já mostra o aviso da ação; não inventamos um status novo.
    }
  }, [deliveryId, token, connection.baseUrl]);

  useEffect(() => {
    void refreshDelivery();
  }, [refreshDelivery]);


  const enqueueAction = useCallback(
    (kind: DeliveryFlowAction, payload: Record<string, unknown> = {}) => {
      // Deduplicação: uma mesma ação não entra duas vezes na fila (toque
      // repetido offline criaria itens que o backend recusaria depois).
      const alreadyQueued = deliveryQueue.storage
        .all()
        .some((i) => i.kind === kind && i.deliveryId === deliveryId && i.status === "pending");
      if (alreadyQueued || pendingAction !== null) return;

      setPendingAction(kind);
      setPersistError(null);
      const owner = currentQueueOwner();
      // Sempre enfileira: quando online, o flush dispara imediatamente;
      // quando offline, fica pending e vai no próximo flush (C4.3).
      const queued = deliveryQueue.enqueue(kind, deliveryId, payload, owner ?? undefined);
      const optimisticStatus = (prev: DeliveryDetail) => ({ ...prev, status: nextStatusAfter(prev.status, kind) });
      const showOptimistic = () => setDelivery((prev) => (prev ? optimisticStatus(prev) : prev));

      if (connection.mode !== "offline") {
        if (!owner) {
          // Identidade ainda desconhecida: não envia, só persiste e espera o
          // próximo tick do flushQueue (fail-closed de replay).
          void queuePersistence
            .persist()
            .then(showOptimistic)
            .catch((e: unknown) => setPersistError(persistErrorMessage(e)))
            .finally(() => setPendingAction(null));
          return;
        }
        void deliveryQueue
          .flush(makeTransport(), { owner })
          .then(() => {
            // `flush` NÃO rejeita quando o backend recusa: devolve
            // {sent, failed}. Até aqui a tela marcava a etapa como concluída
            // mesmo com failed=1 — falso sucesso que deixava o app em ARRIVED
            // local e o servidor em EN_ROUTE (complete → 400 INVALID_STATE).
            const stored = deliveryQueue.storage
              .all()
              .find((i) => i.client_action_id === queued.client_action_id);
            if (stored?.status === "synced") {
              showOptimistic();
              void refreshDelivery();
              return;
            }
            setPersistError(
              "O servidor não aceitou a ação. O estado da entrega foi atualizado; confira a lista antes de tentar de novo.",
            );
            void refreshDelivery();
          })
          .catch((e: unknown) => setPersistError(persistErrorMessage(e)))
          .finally(() => setPendingAction(null));
      } else {
        // Offline: a UI só confirma depois da gravação durável concluir.
        // Falha ⇒ aviso explícito; a ação permanece em memória (e o operador
        // sabe que ela pode não sobreviver a um fechamento imediato).
        void queuePersistence
          .persist()
          .then(showOptimistic)
          .catch((e: unknown) => setPersistError(persistErrorMessage(e)))
          .finally(() => setPendingAction(null));
      }
    },
    [deliveryId, token, connection.baseUrl, connection.mode, pendingAction, refreshDelivery]
  );

  if (!delivery) {
    return <DeliveryLoading />;
  }

  return (
    <DeliveryDetailScreen
      delivery={delivery}
      pendingAction={pendingAction}
      notice={persistError}
      pendingSync={pendingSyncDeliveryIds().includes(deliveryId)}
      onStart={() => enqueueAction("start")}
      onArrive={() => enqueueAction("arrive")}
      onComplete={() =>
        enqueueAction("complete", { proof_type: "MANUAL_CONFIRMATION", ...proofCoordinates() })
      }
      onFail={(reason) => enqueueAction("fail", { failure_reason: reason })}
      onOpenProof={() =>
        navigation.navigate("Proof", { deliveryId, status: delivery.status })
      }
    />
  );
}

// ── Comprovante (wired) ──────────────────────────────────────

/**
 * Envio de foto/assinatura.
 *
 * Sem canal (offline) nada é enfileirado aqui: o arquivo continua no cache do
 * aparelho e a tela permite tentar de novo. Isso é deliberado — comprovante é
 * prova, então o app nunca diz "enviado" sem resposta 2xx do servidor.
 */
export function ProofScreenWired({ route, navigation }: ProofScreenWiredProps) {
  const { deliveryId, status } = route.params;
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  // O backend é a autoridade dos limites; aqui os contadores servem só para
  // aplicar o mesmo teto na UI desta sessão (3 fotos / 1 assinatura).
  const [photoCount, setPhotoCount] = useState(0);
  const [signatureCount, setSignatureCount] = useState(0);

  const upload = useCallback(
    async (kind: ProofKind, pick: { uri: string; name: string; type: string }) => {
      if (!token || !connection.baseUrl || connection.mode === "offline") {
        setError("Sem conexão com o servidor — o comprovante não pode ser enviado agora.");
        throw new Error("sem conexão");
      }
      setUploading(true);
      setError(null);
      setSuccess(null);
      try {
        const proof = await uploadDeliveryProof(
          authorizedFetch,
          connection.baseUrl,
          token,
          deliveryId,
          kind,
          pick,
        );
        if (kind === "PHOTO") setPhotoCount((count) => count + 1);
        else setSignatureCount((count) => count + 1);
        setSuccess(
          `${kind === "PHOTO" ? "Foto" : "Assinatura"} recebida pelo servidor ` +
            `(${Math.round(proof.size_bytes / 1024)} KB, SHA-256 ${proof.sha256.slice(0, 12)}…).`,
        );
      } catch (e) {
        if (e instanceof ProofRejectedError) {
          setError(`O servidor recusou o comprovante: ${e.message}`);
        } else {
          setError(
            "Falha de rede ao enviar. A captura continua no aparelho — toque em Enviar novamente.",
          );
        }
        throw e;
      } finally {
        setUploading(false);
      }
    },
    [token, connection.baseUrl, connection.mode, deliveryId],
  );

  return (
    <ProofScreen
      deliveryId={deliveryId}
      deliveryStatus={status}
      photoCount={photoCount}
      signatureCount={signatureCount}
      uploading={uploading}
      error={error}
      success={success}
      onUpload={upload}
      onClose={() => navigation.goBack()}
    />
  );
}

// ── Assistente de IA (wired) ────────────────────────────────

/**
 * Rota "Assistente": conversa com o backend central via `/ai/chat`.
 *
 * Sem token ou sem `baseUrl` a chamada nem sai — o assistente usa a MESMA
 * sessão do app e não tem fallback local (responder sem dados reais seria
 * pior que informar indisponibilidade).
 */
export function AssistantScreenWired() {
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();

  const send = useCallback(
    async (message: string, conversationId: string | null) => {
      if (!token || !connection.baseUrl) {
        return {
          message: "",
          error: "Assistente indisponível sem conexão. Tente novamente quando estiver online.",
          conversation_id: conversationId,
        };
      }
      try {
        return await askAssistant(fetch, connection.baseUrl, token, message, conversationId);
      } catch {
        return {
          message: "",
          error: "Não foi possível falar com o assistente agora.",
          conversation_id: conversationId,
        };
      }
    },
    [token, connection.baseUrl],
  );

  return (
    <View style={{ flex: 1 }}>
      <AssistantScreen onSend={send} offline={connection.mode === "offline"} />
    </View>
  );
}
