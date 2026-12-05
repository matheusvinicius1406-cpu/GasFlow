/**
 * connectionStore — estado reativo da conexão com o Home Server.
 *
 * Vive fora do container para que App, login e telas possam observar o mesmo
 * estado sem criar ciclos de import. `wired.tsx` reexporta este store para
 * manter a API antiga dos testes.
 */

import { create } from "zustand";

import type { ResolvedConnection } from "./connection";

export interface ConnectionStore {
  connection: ResolvedConnection;
  /** Token do relay (X-Relay-Token) quando o alvo é a nuvem. */
  relayToken: string;
  /** `true` até o primeiro probe terminar (evita mostrar "Offline" falso). */
  checking: boolean;
  /** `true` durante uma revalidação depois do primeiro probe. */
  reconnecting: boolean;
  /** Epoch ms da última resposta do probe (null = nunca). */
  lastCheckedAt: number | null;
  setConnection: (connection: ResolvedConnection, relayToken?: string) => void;
  beginCheck: () => void;
  markChecked: () => void;
}

export const useConnectionStore = create<ConnectionStore>((set, get) => ({
  connection: { mode: "offline", baseUrl: null },
  relayToken: "",
  checking: true,
  reconnecting: false,
  lastCheckedAt: null,
  setConnection: (connection, relayToken = "") =>
    set({
      connection,
      relayToken,
      checking: false,
      reconnecting: false,
      lastCheckedAt: Date.now(),
    }),
  beginCheck: () =>
    set({ checking: get().checking, reconnecting: !get().checking }),
  markChecked: () => set({ lastCheckedAt: Date.now() }),
}));
