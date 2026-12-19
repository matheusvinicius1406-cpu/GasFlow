/**
 * session — estado global do app do entregador (zustand).
 *
 * F2 do spec: fonte de verdade compartilhada entre as telas.
 * - tokens/sessão após o login (tokens reais vão para storage seguro na F2.5;
 *   aqui ficam em memória e o App container persiste via storage injetável)
 * - consentimento LGPD de rastreamento: registra aceite OU recusa (data e
 *   versão do termo). Recusar não bloqueia o app; apenas desliga o GPS.
 *   O rastreamento só inicia com `hasValidConsent() === true`.
 *
 * Persistência do consentimento: storage injetável (async puro, interface
 * mínima) — no RN real será AsyncStorage/MMKV; nos testes, um Map em memória.
 * Módulo importável por telas RN E por node --test (zustand é isomórfico).
 */

import { create } from "zustand";

import { getTokenStorage } from "./tokenStorage.ts";
import { getRefreshTokenStorage } from "./refreshStorage.ts";
import { getRelayTokenStorage } from "./relayCredential.ts";

export const CONSENT_VERSION = "1.0"; // bump quando o termo mudar → pede de novo

export interface SessionState {
  accessToken: string | null;
  refreshToken: string | null;
  /** Credencial assinada do relay (Onda 2) — null no legado/sem segredo no backend. */
  relayDriverToken: string | null;
  driverId: string | null;
  /** Nome de login exibido no gate de senha. */
  username: string | null;
  /**
   * P0 (3.8): true pós-reset admin — o app fica bloqueado na tela de troca até
   * `POST /auth/change-password` limpar a flag no backend.
   */
  mustChangePassword: boolean;

  /** LGPD: consentimento de rastreamento aceito? (null = ainda não perguntado) */
  consentAcceptedAt: string | null;
  /** LGPD: recusa explícita de rastreamento (null = não recusou). */
  consentDeclinedAt: string | null;
  consentVersion: string | null;
  consentLoaded: boolean;

  setSession(tokens: {
    access_token: string;
    refresh_token: string;
    driver_id: string;
    relay_driver_token?: string | null;
  }): void;
  /** Restaura a sessão persistida (Keystore) no boot — não passa por login. */
  restoreToken(token: string): void;
  /**
   * Par renovado pelo `/auth/refresh`: atualiza o store e o Keystore
   * (access + refresh) sem passar pelo login.
   */
  applyRefreshedTokens(accessToken: string, refreshToken: string, relayDriverToken?: string | null): void;
  setMustChangePassword(value: boolean): void;
  clearSession(): void;
  acceptConsent(now?: Date): void;
  /** Recusa explícita: usa o app sem rastreamento, nada de GPS é coletado. */
  declineConsent(now?: Date): void;
  setConsentLoaded(): void;
  /** Termo vigente aceito? (false enquanto não carregar ou não responder) */
  hasValidConsent(): boolean;
  /** Já houve aceite OU recusa na versão vigente? (gate de navegação) */
  hasConsentDecision(): boolean;
}

interface ConsentPersisted {
  acceptedAt: string;
  version: string;
  /** true = recusa explícita; ausente/false = aceite (formato legado). */
  declined?: boolean;
}

export interface ConsentStorage {
  get(): Promise<ConsentPersisted | null>;
  set(value: ConsentPersisted): Promise<void>;
}

/** Storage em memória — default nos testes e fallback seguro no RN. */
export function createMemoryConsentStorage(): ConsentStorage {
  let value: ConsentPersisted | null = null;
  return {
    async get() {
      return value;
    },
    async set(next) {
      value = next;
    },
  };
}

/** Contrato mínimo do AsyncStorage (injetado — sem import de RN aqui). */
export interface AsyncStorageLike {
  getItem(key: string): Promise<string | null>;
  setItem(key: string, value: string): Promise<void>;
}

/** Chave do consentimento no AsyncStorage (versão no payload). */
export const CONSENT_STORAGE_KEY = "gasflow.driver.consent.v1";

/**
 * Consentimento LGPD sobrevivendo ao fechamento do app (P1-1).
 *
 * Antes o boot usava `createMemoryConsentStorage()`, então todo reinício pedia
 * o aceite de novo. JSON inválido/ilegível devolve `null` → a navegação pede o
 * consentimento outra vez (fail-closed, nunca presume aceite).
 */
export function createAsyncStorageConsentStorage(backend: AsyncStorageLike): ConsentStorage {
  if (!backend || typeof backend.getItem !== "function" || typeof backend.setItem !== "function") {
    throw new TypeError("AsyncStorageInválido");
  }
  return {
    async get() {
      const raw = await backend.getItem(CONSENT_STORAGE_KEY);
      if (!raw) return null;
      try {
        const parsed = JSON.parse(raw) as Partial<ConsentPersisted>;
        if (typeof parsed?.acceptedAt !== "string" || typeof parsed.version !== "string") return null;
        return {
          acceptedAt: parsed.acceptedAt,
          version: parsed.version,
          ...(parsed.declined === true ? { declined: true } : {}),
        };
      } catch {
        return null;
      }
    },
    async set(value) {
      await backend.setItem(
        CONSENT_STORAGE_KEY,
        JSON.stringify({
          acceptedAt: value.acceptedAt,
          version: value.version,
          ...(value.declined ? { declined: true } : {}),
        }),
      );
    },
  };
}

let consentStorage: ConsentStorage = createMemoryConsentStorage();

/** Injeta o storage persistente (AsyncStorage no RN). Chamar no boot do app. */
export function setConsentStorage(storage: ConsentStorage): void {
  consentStorage = storage;
}

export function getConsentStorage(): ConsentStorage {
  return consentStorage;
}

export const useSessionStore = create<SessionState>((set, get) => ({
  accessToken: null,
  refreshToken: null,
  relayDriverToken: null,
  driverId: null,
  username: null,
  mustChangePassword: false,
  consentAcceptedAt: null,
  consentDeclinedAt: null,
  consentVersion: null,
  consentLoaded: false,

  setSession: ({ access_token, refresh_token, driver_id, relay_driver_token }) => {
    set({
      accessToken: access_token,
      refreshToken: refresh_token,
      driverId: driver_id,
      relayDriverToken: relay_driver_token ?? null,
    });
    if (relay_driver_token) {
      void getRelayTokenStorage().set(relay_driver_token).catch(() => undefined);
    } else {
      // Login sem credencial (backend sem segredo): não manter token de
      // uma sessão/entregador anterior neste aparelho.
      void getRelayTokenStorage().clear().catch(() => undefined);
    }
    // Custódia dos tokens: Keystore (produção) — nunca AsyncStorage em texto puro.
    void getTokenStorage().set(access_token).catch(() => {
      /* falha de persistência não derruba a sessão em memória */
    });
    void getRefreshTokenStorage().set(refresh_token).catch(() => {
      /* sem refresh persistido a sessão ainda vale até o access vencer */
    });
  },

  restoreToken: (token) => set({ accessToken: token }),

  applyRefreshedTokens: (accessToken, refreshToken, relayDriverToken) => {
    set({
      accessToken,
      refreshToken,
      // Só troca a credencial do relay se o refresh trouxer uma nova;
      // ausência mantém a atual (expiração é tratada no envio).
      ...(relayDriverToken ? { relayDriverToken } : {}),
    });
    void getTokenStorage().set(accessToken).catch(() => undefined);
    void getRefreshTokenStorage().set(refreshToken).catch(() => undefined);
    if (relayDriverToken) {
      void getRelayTokenStorage().set(relayDriverToken).catch(() => undefined);
    }
  },

  setMustChangePassword: (value) => set({ mustChangePassword: value }),

  clearSession: () => {
    set({
      accessToken: null,
      refreshToken: null,
      relayDriverToken: null,
      driverId: null,
      mustChangePassword: false,
    });
    void getTokenStorage().clear().catch(() => undefined);
    void getRefreshTokenStorage().clear().catch(() => undefined);
    void getRelayTokenStorage().clear().catch(() => undefined);
  },

  acceptConsent: (now = new Date()) => {
    const acceptedAt = now.toISOString();
    set({ consentAcceptedAt: acceptedAt, consentDeclinedAt: null, consentVersion: CONSENT_VERSION });
    void consentStorage.set({ acceptedAt, version: CONSENT_VERSION }).catch(() => {
      /* persistência é best-effort — o estado em memória já vale para a sessão */
    });
  },

  declineConsent: (now = new Date()) => {
    const declinedAt = now.toISOString();
    set({ consentAcceptedAt: null, consentDeclinedAt: declinedAt, consentVersion: CONSENT_VERSION });
    void consentStorage.set({ acceptedAt: declinedAt, version: CONSENT_VERSION, declined: true }).catch(() => {
      /* persistência é best-effort — o estado em memória já vale para a sessão */
    });
  },

  setConsentLoaded: () => set({ consentLoaded: true }),

  hasValidConsent: () => {
    const s = get();
    return !!s.consentAcceptedAt && s.consentVersion === CONSENT_VERSION;
  },

  hasConsentDecision: () => {
    const s = get();
    if (s.consentVersion !== CONSENT_VERSION) return false;
    return !!s.consentAcceptedAt || !!s.consentDeclinedAt;
  },
}));

/**
 * Boot: carrega consentimento persistido. Chamar uma vez no App container;
 * a navegação só decide depois de `consentLoaded` (evita flash do consent).
 */
export async function loadPersistedConsent(): Promise<void> {
  try {
    const persisted = await consentStorage.get();
    if (persisted && persisted.version === CONSENT_VERSION) {
      useSessionStore.setState({
        consentAcceptedAt: persisted.declined ? null : persisted.acceptedAt,
        consentDeclinedAt: persisted.declined ? persisted.acceptedAt : null,
        consentVersion: persisted.version,
      });
    } else if (persisted) {
      // Termo antigo → pergunta novamente (LGPD: nova versão = nova decisão)
      useSessionStore.setState({ consentAcceptedAt: null, consentDeclinedAt: null, consentVersion: null });
    }
  } catch {
    /* storage indisponível → pede consentimento (fail-closed) */
  } finally {
    useSessionStore.getState().setConsentLoaded();
  }
}

/**
 * Boot: restaura o token do Keystore. É o que faz "fechar e reabrir o app →
 * sessão persiste" sem passar pelo login de novo. Devolve se havia sessão.
 */
export async function restorePersistedSession(): Promise<boolean> {
  try {
    const token = await getTokenStorage().get();
    if (token) {
      useSessionStore.getState().restoreToken(token);
      // O refresh permite renovar sem novo login; sem ele a sessão dura só
      // até o access expirar (comportamento antigo, nunca pior).
      const refreshToken = await getRefreshTokenStorage().get().catch(() => null);
      if (refreshToken) useSessionStore.setState({ refreshToken });
      const relayDriverToken = await getRelayTokenStorage().get().catch(() => null);
      if (relayDriverToken) useSessionStore.setState({ relayDriverToken });
      return true;
    }
  } catch {
    /* Keystore indisponível → cai no login */
  }
  return false;
}
