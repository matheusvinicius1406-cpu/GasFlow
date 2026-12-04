/**
 * profileStore — perfil do entregador resolvido pelo `/driver/me`.
 *
 * Por que um store: o dashboard e o perfil precisam do MESMO dado (nome,
 * telefone, base, janela LGPD, intervalo de rastreio, km do dia). Antes ele
 * vivia em `useState` dentro de uma tela só, então a nova tela de perfil
 * precisaria de um segundo fetch — e poderia mostrar valor diferente do
 * dashboard.
 *
 * Nada é inventado: os campos são exatamente os do DTO do backend e `null`
 * significa "ainda não resolvido / não informado".
 */

import { create } from "zustand";

import type { DriverMeDTO } from "./api.ts";
import { normalizeAvailability, type DriverAvailability } from "./availability.ts";

export interface DriverProfileState {
  name: string | null;
  driverId: string | null;
  phone: string | null;
  tenantId: string | null;
  workHours: string | null;
  trackingIntervalSeconds: number | null;
  todayDistanceKm: number | null;
  availability: DriverAvailability;
  /** true depois do primeiro /driver/me bem-sucedido. */
  loaded: boolean;

  setFromMe: (me: DriverMeDTO) => void;
  setAvailability: (availability: DriverAvailability) => void;
  reset: () => void;
}

const EMPTY = {
  name: null,
  driverId: null,
  phone: null,
  tenantId: null,
  workHours: null,
  trackingIntervalSeconds: null,
  todayDistanceKm: null,
  availability: "AVAILABLE" as DriverAvailability,
  loaded: false,
};

export const useDriverProfileStore = create<DriverProfileState>((set) => ({
  ...EMPTY,

  setFromMe: (me) =>
    set({
      name: me.name ?? null,
      driverId: me.driver_id ?? null,
      phone: me.phone ?? null,
      tenantId: me.tenant_id ?? null,
      workHours: me.work_hours ?? null,
      trackingIntervalSeconds: me.tracking_interval_seconds ?? null,
      todayDistanceKm: typeof me.today_distance_km === "number" ? me.today_distance_km : null,
      availability: normalizeAvailability(me.status),
      loaded: true,
    }),

  setAvailability: (availability) => set({ availability }),

  reset: () => set({ ...EMPTY }),
}));
