/**
 * useLocationStatus — estado de localização para a UI (Fase 4).
 *
 * Faz UMA leitura pontual ao montar e a cada 60 s (não é rastreamento: o GPS
 * contínuo é do TrackingController, com gate LGPD). Se a permissão estiver
 * negada, não insiste: mostra o estado e permite tentar de novo.
 *
 * O hook nunca mantém posição antiga como atual — `resolveLocationState`
 * devolve `stale` e a tela mostra a idade.
 */

import { useEffect, useState } from "react";

import { createNativeLocationProvider } from "../logic/location/nativeProvider";
import { resolveLocationState, type LocationState } from "../logic/location/provider";

const DEFAULT_REFRESH_MS = 60_000;

export interface LocationStatusHandle {
  state: LocationState;
  /** Nova leitura imediata (depois do aceite de permissão, por exemplo). */
  refresh: () => void;
}

export function useLocationStatus(refreshMs: number = DEFAULT_REFRESH_MS): LocationStatusHandle {
  const [state, setState] = useState<LocationState>({ kind: "unavailable", reason: null });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let alive = true;
    const provider = createNativeLocationProvider();

    void (async () => {
      try {
        const permission = await provider.checkPermission();
        const gpsEnabled = await provider.isGpsEnabled();

        let fix = null;
        if (permission === "granted") {
          fix = await provider.getCurrent({ timeoutMs: 12_000 }).catch(() => null);
        }

        if (!alive) return;
        setState(resolveLocationState({ fix, permission, gpsEnabled, now: Date.now() }));
      } catch {
        if (alive) setState({ kind: "unavailable", reason: null });
      }
    })();

    return () => {
      alive = false;
    };
  }, [tick]);

  useEffect(() => {
    const timer = setInterval(() => setTick((value) => value + 1), refreshMs);
    return () => clearInterval(timer);
  }, [refreshMs]);

  return { state, refresh: () => setTick((value) => value + 1) };
}
