/**
 * navigation — navegação externa do entregador (Fase 6).
 *
 * O app não implementa rota própria hoje: ele abre o app de navegação instalado
 * (Waze, Google Maps) e mantém o estado da entrega intacto — o retorno ao
 * GasFlow não recarrega nada destrutivo.
 *
 * Regras:
 * - Com coordenadas confiáveis, o destino vai por lat/lng (mais preciso).
 * - Sem coordenadas, vai só o endereço em texto — jamais uma coordenada
 *   "chutada".
 * - Sem endereço e sem coordenadas, NÃO há candidato: a UI informa que a
 *   navegação está indisponível em vez de inventar destino.
 * - Nenhuma distância/ETA é calculada aqui (isso exige OSRM/Valhalla).
 *
 * Módulo puro: `canOpenUrl` e `openUrl` são injetados → node --test.
 */

import { isValidCoordinates } from "./geo.ts";

export type NavigationProvider = "waze" | "google-maps" | "geo";

export interface NavigationTarget {
  /** Endereço textual do cliente (pode faltar). */
  address?: string | null;
  latitude?: number | null;
  longitude?: number | null;
}

export interface NavigationCandidate {
  provider: NavigationProvider;
  url: string;
}

export interface NavigationDeps {
  canOpenUrl?: (url: string) => Promise<boolean>;
  openUrl: (url: string) => Promise<unknown>;
}

export interface NavigationResult {
  opened: boolean;
  provider: NavigationProvider | null;
  url: string | null;
  /** Motivo legível quando nada abriu (nunca inclui dados sensíveis). */
  reason: string | null;
}

const WAZE_LABEL = "Waze";
const GOOGLE_LABEL = "Google Maps";

export const NAVIGATION_PROVIDER_LABEL: Record<NavigationProvider, string> = {
  waze: WAZE_LABEL,
  "google-maps": GOOGLE_LABEL,
  geo: "Mapa do aparelho",
};

function hasCoordinates(target: NavigationTarget): boolean {
  return isValidCoordinates({
    latitude: target.latitude ?? undefined,
    longitude: target.longitude ?? undefined,
  });
}

/**
 * Candidatos de navegação, na ordem de preferência do produto.
 *
 * - Waze: `https://waze.com/ul` (abre o app quando instalado; senão o site).
 * - Google Maps: universal link `https://www.google.com/maps/dir/`.
 * - `geo:`: esquema aberto do Android — último recurso.
 */
export function buildNavigationCandidates(target: NavigationTarget): NavigationCandidate[] {
  const address = (target.address ?? "").trim();
  const coords = hasCoordinates(target)
    ? { latitude: target.latitude as number, longitude: target.longitude as number }
    : null;

  if (!coords && !address) return [];

  const candidates: NavigationCandidate[] = [];
  const encodedAddress = encodeURIComponent(address);

  if (coords) {
    const ll = `${coords.latitude},${coords.longitude}`;
    candidates.push({
      provider: "waze",
      url: `https://waze.com/ul?ll=${encodeURIComponent(ll)}&navigate=yes`,
    });
    candidates.push({
      provider: "google-maps",
      url: `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(ll)}&travelmode=driving`,
    });
    candidates.push({
      provider: "geo",
      url: `geo:${ll}?q=${encodeURIComponent(ll)}${address ? `(${encodedAddress})` : ""}`,
    });
    return candidates;
  }

  candidates.push({ provider: "waze", url: `https://waze.com/ul?q=${encodedAddress}&navigate=yes` });
  candidates.push({
    provider: "google-maps",
    url: `https://www.google.com/maps/dir/?api=1&destination=${encodedAddress}&travelmode=driving`,
  });
  candidates.push({ provider: "geo", url: `geo:0,0?q=${encodedAddress}` });
  return candidates;
}

function orderCandidates(
  candidates: NavigationCandidate[],
  preferred?: NavigationProvider,
): NavigationCandidate[] {
  if (!preferred) return candidates;
  return [...candidates].sort((a, b) => {
    if (a.provider === preferred) return -1;
    if (b.provider === preferred) return 1;
    return 0;
  });
}

/**
 * Abre o primeiro candidato que o aparelho aceitar.
 *
 * `openUrl` pode lançar (app ausente, intent recusado): nesse caso tenta o
 * próximo. Devolve sempre um resultado — nunca lança para a tela.
 */
export async function openNavigation(
  target: NavigationTarget,
  deps: NavigationDeps,
  preferred?: NavigationProvider,
): Promise<NavigationResult> {
  const candidates = orderCandidates(buildNavigationCandidates(target), preferred);
  if (candidates.length === 0) {
    return { opened: false, provider: null, url: null, reason: "Entrega sem endereço para navegação." };
  }

  let lastError: string | null = null;
  for (const candidate of candidates) {
    try {
      if (deps.canOpenUrl) {
        const canOpen = await deps.canOpenUrl(candidate.url).catch(() => false);
        // canOpenUrl pode ser restritivo no Android 11+ (package visibility).
        // Para https preferimos tentar abrir mesmo assim; para `geo:` exige sim.
        if (!canOpen && candidate.provider === "geo") continue;
      }
      await deps.openUrl(candidate.url);
      return { opened: true, provider: candidate.provider, url: candidate.url, reason: null };
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error);
    }
  }

  return {
    opened: false,
    provider: null,
    url: null,
    reason: lastError ? "Nenhum app de navegação conseguiu abrir o destino." : "Nenhum app de navegação disponível.",
  };
}
