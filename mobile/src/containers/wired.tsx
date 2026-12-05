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
import { Platform, View } from "react-native";
import type { NativeStackScreenProps } from "@react-navigation/native-stack";
import type { RootStackParamList } from "../navigation/RootNavigator";
import LoginScreen from "../screens/LoginScreen";
import { consumeQrChallenge } from "../logic/qrPairing";
import { getInstallationId } from "../logic/installationId";
import ChangePasswordScreen from "../screens/ChangePasswordScreen";
import RouteTodayScreen, { type RouteDelivery } from "../screens/RouteTodayScreen";
import AssistantScreen from "../screens/AssistantScreen";
import DeliveryDetailScreen, {
  DeliveryLoading,
  type DeliveryDetail,
} from "../screens/DeliveryDetailScreen";
import Banner from "../components/ui/Banner";
import { useSessionStore } from "../logic/session";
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
  askAssistant,
  type DeliveryDTO,
} from "../logic/api";
import { attachDriverSocket, reconnectDelay } from "../logic/realtime";
import { OfflineQueue, type QueueItem, type QueueStorage } from "../logic/offlineQueue";
import {
  PersistentQueueStorage,
  createAsyncStorageKV,
  createMemoryAsyncKV,
  type AsyncKV,
  type AsyncStorageLike,
} from "../logic/queuePersistence";
import type { QueueOwner } from "../logic/offlineQueue";
import { refreshConnection, connectionDisplay } from "../logic/connectionManager";
import { useConnectionStore } from "../logic/connectionStore";
import { nextStatusAfter, type DeliveryFlowAction } from "../logic/deliveryFlow";
import {
  type DriverAvailability,
  nextAvailability,
  normalizeAvailability,
} from "../logic/availability";
import { TrackingController, type TrackingDeps, type GpsPosition } from "../logic/tracking";
import { createBackgroundTracking } from "../logic/backgroundTracking";

export type RouteTodayScreenWiredProps = NativeStackScreenProps<RootStackParamList, "RouteToday">;
export type DeliveryDetailScreenWiredProps = NativeStackScreenProps<RootStackParamList, "DeliveryDetail">;

// ── Conexão (store) ──────────────────────────────────────────
// O store vive em `logic/connectionStore.ts` (para evitar ciclos com App).
// Reexport mantém a API antiga usada por telas e testes.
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
 * Logout explícito: a sessão sai, **a fila fica** — ações não sincronizadas
 * são preservadas para a próxima sessão do mesmo motorista e deixam de ser
 * reproduzidas por qualquer outra identidade (filtro por owner no flush).
 */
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
  // TODO(Fase 5 — background real): passa `tracelet: Tracelet` quando a lib
  // estiver utilizável. Hoje ela está BLOQUEADA (ver mobile/README.md):
  // `@ikolvi/tracelet@0.1.0-alpha.1` é publicada sem o submódulo `core`
  // (`Unresolved reference: core` no :ikolvi_tracelet:compileReleaseKotlin) e
  // com um `<service>` fora do `<application>` no manifest (AAPT rejeita).
  // Com `null`, o adaptador usa o foregroundWatch abaixo — mesmo rastreio de
  // antes, agora atrás da costura que liga o background quando ele voltar.
  tracelet: null,
  fallback: foregroundWatch,
  log: (level, message) => {
    if (level === "warn") console.warn(`[tracking] ${message}`);
    else console.log(`[tracking] ${message}`);
  },
});

let trackingController: TrackingController | null = null;

/** Controller singleton do rastreamento (gate B2 + cadência + roteamento). */
export function getTrackingController(): TrackingController {
  if (trackingController) return trackingController;
  const deps: TrackingDeps = {
    fetchFn: fetch,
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
  const { connection, relayToken } = useConnectionStore();
  const statusesKey = useMemo(() => deliveries.map((d) => d.status).join(","), [deliveries]);

  // Perfil do entregador: intervalo configurável + janela LGPD do servidor.
  useEffect(() => {
    if (!token || connection.mode === "offline" || !connection.baseUrl) return;
    let alive = true;
    void fetchDriverMe(fetch, connection.baseUrl, token)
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

  // Sessão controla o ciclo de vida: sem login ⇒ rastreamento parado.
  useEffect(() => {
    const controller = getTrackingController();
    if (token) controller.start();
    else controller.stop();
  }, [token]);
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
  return { delivery_id: d.delivery_id, customer_name: d.customer_name, address: d.address, status: d.status };
}

function toDetail(d: DeliveryDTO): DeliveryDetail {
  return { delivery_id: d.delivery_id, customer_name: d.customer_name, address: d.address, phone: d.phone ?? "", status: d.status };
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
    const { accessToken, driverId } = useSessionStore.getState();
    const token = accessToken ?? "";

    if (item.kind === "location") {
      if (connection.mode === "lan" && connection.baseUrl && token) {
        await postDriverLocation(fetch, connection.baseUrl, token, {
          latitude: Number(item.payload.latitude),
          longitude: Number(item.payload.longitude),
          accuracy: item.payload.accuracy as number | undefined,
          speed: item.payload.speed as number | undefined,
          bearing: item.payload.bearing as number | undefined,
        });
        return;
      }
      if (connection.mode === "cloud" && connection.baseUrl && relayToken && driverId) {
        await postDriverLocationRelay(fetch, connection.baseUrl, relayToken, {
          driverId,
          tenantId: "default",
          positions: [
            {
              lat: Number(item.payload.latitude),
              lng: Number(item.payload.longitude),
              speed: (item.payload.speed as number) ?? null,
              heading: (item.payload.bearing as number) ?? null,
              accuracy: (item.payload.accuracy as number) ?? null,
              recorded_at: (item.payload.recorded_at as string) ?? null,
            },
          ],
        });
        return;
      }
      throw new Error("offline — posição aguarda canal");
    }

    if (!item.deliveryId) throw new Error("ação sem deliveryId");
    await postDeliveryAction(fetch, connection.baseUrl ?? "", token, {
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
    return refreshConnection();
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
        result = await operatorLogin(fetch, active.baseUrl, username, password);
      } catch (err) {
        const msg = err instanceof Error ? err.message : "";
        if (err instanceof Error && err.name === "PasswordChangeRequiredError") throw err;

        // Uma revalidação antes de culpar credenciais: o canal pode ter caído
        // entre o boot e o toque em Entrar.
        if (/Network request failed|timed? ?out|Failed to fetch/i.test(msg)) {
          const retry = await refreshConnection();
          if (!retry.baseUrl) {
            throw new Error(
              "Não foi possível falar com o Home Server. Verifique a rede e tente novamente.",
            );
          }
          result = await operatorLogin(fetch, retry.baseUrl, username, password);
        } else if (/HTTP 40[01]/i.test(msg) || /credenciais|password|username/i.test(msg)) {
          throw new Error("Usuário ou senha inválidos.");
        } else {
          throw err instanceof Error ? err : new Error("Falha no login.");
        }
      }

      const access = result.access_token || result.token || "";
      // driver_id é resolvido pelo /driver/me; aqui só a sessão.
      setSession({ access_token: access, refresh_token: result.refresh_token, driver_id: "" });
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
        fetch,
        active.baseUrl,
        payload,
        deviceName,
        installationId,
      );

      const access = session.access_token || session.token || "";
      const driverId = session.user?.driver_id ?? "";
      setSession({ access_token: access, refresh_token: session.refresh_token, driver_id: driverId });
      useSessionStore.setState({
        username: session.user?.username ?? null,
        mustChangePassword: Boolean(session.user?.must_change_password),
      });
    },
    [ensureConnection, setSession]
  );

  return (
    <LoginScreen
      doLogin={doLogin}
      doPairQr={doPairQr}
      connectionMode={checking ? "checking" : connection.mode}
      checking={checking}
      reconnecting={reconnecting}
      baseUrl={connection.baseUrl}
      onRetryConnection={() => void refreshConnection()}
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
      await changePassword(fetch, connection.baseUrl, accessToken, currentPassword, newPassword);
      // Backend limpou a flag; o gate libera as telas do entregador.
      setMustChangePassword(false);
    },
    [accessToken, setMustChangePassword]
  );

  // Logout descarta a sessão mas NÃO a fila: ações não sincronizadas ficam
  // guardadas para o próximo login do mesmo motorista (onSessionClosed).
  const onLogout = useCallback(() => {
    onSessionClosed();
    clearSession();
  }, [clearSession]);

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
  const checking = useConnectionStore((s) => s.checking);
  const reconnecting = useConnectionStore((s) => s.reconnecting);
  const [deliveries, setDeliveries] = useState<RouteDelivery[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  // Fase 7.5: km do dia (calculado do histórico no backend).
  const [todayDistanceKm, setTodayDistanceKm] = useState<number | null>(null);
  // Estado confirmado pelo servidor — não é inferido da conexão.
  const [availability, setAvailability] = useState<DriverAvailability>("AVAILABLE");
  const [availabilityBusy, setAvailabilityBusy] = useState(false);

  const reload = useCallback(async () => {
    if (!token || !connection.baseUrl) {
      // Offline: mostra o último snapshot em memória (a fila reenvia as ações).
      return;
    }
    try {
      const list = await fetchMyDeliveries(fetch, connection.baseUrl, token);
      setDeliveries(list.map(toRoute));
      setError(null);
    } catch {
      setError("Não foi possível atualizar a rota — confira a conexão.");
    }
  }, [token, connection.baseUrl]);

  const reloadDistance = useCallback(async () => {
    if (!token || !connection.baseUrl) return;
    try {
      const me = await fetchDriverMe(fetch, connection.baseUrl, token);
      setTodayDistanceKm(me.today_distance_km ?? 0);
      setAvailability(normalizeAvailability(me.status));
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
      const res = await setDriverAvailability(fetch, connection.baseUrl, token, next);
      setAvailability(normalizeAvailability(res.status));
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

  // Ao recuperar o canal, atualiza rota, km e disponibilidade sem o
  // entregador precisar puxar a tela.
  useEffect(() => {
    if (connection.mode !== "offline" && connection.baseUrl) {
      void reload();
      void reloadDistance();
    }
  }, [connection.mode, connection.baseUrl, reload, reloadDistance]);

  const onRefresh = useCallback(async () => {
    setRefreshing(true);
    try {
      await refreshConnection();
      await Promise.all([reload(), reloadDistance()]);
    } finally {
      setRefreshing(false);
    }
  }, [reload, reloadDistance]);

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

  const connectionInfo = connectionDisplay(
    connection.mode,
    checking,
    reconnecting,
    connection.baseUrl,
  );

  return (
    <View style={{ flex: 1 }}>
      {error ? <Banner tone="danger">{error}</Banner> : null}
      <RouteTodayScreen
        deliveries={deliveries}
        todayDistanceKm={todayDistanceKm ?? undefined}
        availability={availability}
        availabilityBusy={availabilityBusy}
        connection={connectionInfo}
        onRetryConnection={() => void refreshConnection()}
        refreshing={refreshing}
        onRefresh={() => void onRefresh()}
        onToggleAvailability={() => void toggleAvailability()}
        onStartRoute={() => {
          // F2.5: rastreio já liga sozinho com entrega atribuída (gate B2);
          // o botão antecipa/força a vontade do entregador.
          getTrackingController().setOverride(true);
        }}
        onOpenDelivery={(deliveryId) => navigation.navigate("DeliveryDetail", { deliveryId })}
        onOpenAssistant={() => navigation.navigate("Assistant")}
      />
    </View>
  );
}

// ── Assistente de IA (wired) ────────────────────────────────

export function AssistantScreenWired({ navigation }: NativeStackScreenProps<RootStackParamList, "Assistant">) {
  const token = useSessionStore((s) => s.accessToken);
  const { connection } = useConnectionStore();

  const send = useCallback(
    async (message: string, conversationId: string | null) => {
      // Sem token/baseUrl: o backend responderia 401 e não há fallback local.
      if (!token || !connection.baseUrl) {
        return {
          message: "",
          error: "Assistente indisponível sem conexão. Tente novamente quando estiver online.",
          conversation_id: conversationId,
        };
      }
      try {
        return await askAssistant(
          fetch,
          connection.baseUrl,
          token,
          message,
          conversationId,
        );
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

// ── Detalhe da entrega (wired) ──────────────────────────────

export function DeliveryDetailScreenWired({ route }: NativeStackScreenProps<RootStackParamList, "DeliveryDetail">) {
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

  useEffect(() => {
    let alive = true;
    if (!token || !connection.baseUrl) return;
    void fetchMyDeliveries(fetch, connection.baseUrl, token).then((list) => {
      if (!alive) return;
      const found = list.find((d) => d.delivery_id === deliveryId);
      if (found) setDelivery(toDetail(found));
    });
    return () => {
      alive = false;
    };
  }, [deliveryId, token, connection.baseUrl]);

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
      deliveryQueue.enqueue(kind, deliveryId, payload, owner ?? undefined);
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
          .then(showOptimistic)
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
    [deliveryId, token, connection.baseUrl, connection.mode, pendingAction]
  );

  if (!delivery) {
    return <DeliveryLoading />;
  }

  return (
    <DeliveryDetailScreen
      delivery={delivery}
      pendingAction={pendingAction}
      notice={persistError}
      onStart={() => enqueueAction("start")}
      onArrive={() => enqueueAction("arrive")}
      onComplete={() => enqueueAction("complete", { proof_type: "MANUAL_CONFIRMATION" })}
      onFail={(reason) => enqueueAction("fail", { failure_reason: reason })}
    />
  );
}
