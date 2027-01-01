import { useEffect, useState } from 'react'

/**
 * Ponte de auto-update exposta pelo preload do Electron
 * (`desktop/src/preload/index.ts` → canais `updater:*`).
 *
 * Fora do Electron (`window.gasflowUpdater` ausente — dev no navegador, web
 * hospedada), o estado fica permanentemente `idle` e nenhuma tela de
 * atualização aparece. É a única fonte de verdade do estado de update: tanto
 * o banner/overlay (`UpdateScreen`) quanto o aviso de canto
 * (`UpdateNotifier`) leem daqui.
 */
export type UpdateStatus =
  | 'idle'
  | 'checking'
  | 'available'
  | 'downloading'
  | 'verifying'
  | 'preparing'
  | 'ready'
  | 'installing'
  | 'installed'
  | 'incompatible'
  | 'error'
  | 'up-to-date'

export interface UpdateState {
  status: UpdateStatus
  /** Versão que está sendo oferecida/baixada (`null` enquanto não se sabe). */
  version: string | null
  /** Percentual do download (0–100). */
  progress: number
  error: string | null
  /** Código técnico para diagnóstico; nunca exibido cru ao usuário. */
  errorCode?: string | null
  /** Versão instalada nesta máquina (identificação do cliente). */
  currentVersion?: string | null
  /** Canal de atualização em uso (`stable`, `beta`). */
  channel?: string | null
  /** Atualização obrigatória (não impede o app de funcionar localmente). */
  mandatory?: boolean
  /** Notas de release amigáveis. */
  notes?: string[]
  /** Última consulta veio do cache (servidor indisponível). */
  fromCache?: boolean
  checkedAt?: string | null
}

/** Identidade da instalação, disponível mesmo sem haver atualização. */
export interface UpdateInfo {
  currentVersion: string | null
  channel: string | null
}

export interface GasflowUpdaterApi {
  check: () => Promise<{ ok: boolean; state?: UpdateState; error?: string }>
  install: () => Promise<{ ok: boolean; error?: string }>
  /** Volta para o release estável publicado no servidor (rollback). */
  rollback?: () => Promise<{ ok: boolean; state?: UpdateState; error?: string }>
  getState: () => Promise<UpdateState>
  /** Versão instalada + canal (canais `update:info`). */
  info?: () => Promise<UpdateInfo>
  onStateChange: (cb: (state: UpdateState) => void) => () => void
}

declare global {
  interface Window {
    gasflowUpdater?: GasflowUpdaterApi
  }
}

export const INITIAL_UPDATE_STATE: UpdateState = {
  status: 'idle',
  version: null,
  progress: 0,
  error: null,
}

/**
 * Assina o estado do auto-update do processo main. Sem a ponte (fora do
 * Electron) devolve sempre `idle`.
 */
export function useUpdaterState(): UpdateState {
  const [state, setState] = useState<UpdateState>(INITIAL_UPDATE_STATE)

  useEffect(() => {
    const api = window.gasflowUpdater
    if (!api) return

    let mounted = true
    api
      .getState()
      .then((s) => {
        if (mounted) setState(s)
      })
      .catch(() => {
        /* main ainda não registrou o handler — fica em idle */
      })

    const unsubscribe = api.onStateChange((s) => setState(s))
    return () => {
      mounted = false
      unsubscribe()
    }
  }, [])

  return state
}

/**
 * Identidade do cliente (versão instalada + canal). Devolve `null` fora do
 * Electron ou quando o main ainda não registrou o canal — nunca inventa
 * versão.
 */
export function useUpdateInfo(): UpdateInfo | null {
  const [info, setInfo] = useState<UpdateInfo | null>(null)

  useEffect(() => {
    const api = window.gasflowUpdater
    if (!api?.info) return

    let mounted = true
    api
      .info()
      .then((value) => {
        if (mounted && value) setInfo(value)
      })
      .catch(() => {
        /* sem canal ainda — segue sem identificação em vez de errar */
      })

    return () => {
      mounted = false
    }
  }, [])

  return info
}
