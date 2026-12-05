import { useCallback, useEffect, useRef, useState } from 'react'
import { bridge, type ProbeResult } from './bridge'
import { parseDiagnostics, type DiagnosticsState } from './diagnostics'
import { classifyOverview } from './overviewResult'
import type { OverviewState } from './types'

const REFRESH_MS = 30_000
/** Quantas medições de latência a sessão mantém para o gráfico. */
export const LATENCY_WINDOW = 40

export interface LatencySample {
  /** Timestamp local da medição. */
  at: number
  /** Ida e volta da readiness, em ms. Sempre uma medição real. */
  ms: number
}

export interface ServerData {
  status: ProbeResult | null
  overview: OverviewState
  diagnostics: DiagnosticsState
  /** Latências reais medidas nesta sessão, mais antiga primeiro. */
  samples: LatencySample[]
  updatedAt: Date | null
  refreshing: boolean
  refresh: () => void
}

export function useServerData(): ServerData {
  const [status, setStatus] = useState<ProbeResult | null>(null)
  const [overview, setOverview] = useState<OverviewState>({ kind: 'loading' })
  const [diagnostics, setDiagnostics] = useState<DiagnosticsState>({ kind: 'loading' })
  const [samples, setSamples] = useState<LatencySample[]>([])
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const mounted = useRef(true)

  const refresh = useCallback(async () => {
    const api = bridge()
    if (!api) {
      setStatus({ ok: false, status: null, data: null, error: 'Ponte do Electron indisponível' })
      setOverview({ kind: 'error', reason: 'Ponte do Electron indisponível.' })
      setDiagnostics({
        kind: 'error',
        failure: { kind: 'internal', status: null, reason: 'Ponte do Electron indisponível.' },
      })
      return
    }
    setRefreshing(true)
    try {
      // A ponte pode ser de uma versão anterior (sem o canal de diagnóstico):
      // nesse caso a tela informa a indisponibilidade em vez de quebrar.
      const diagnosticsCall =
        typeof api.getDiagnostics === 'function'
          ? api.getDiagnostics().catch(() => null)
          : Promise.resolve(null)

      const [statusResult, overviewResult, diagnosticsResult] = await Promise.all([
        api.getStatus(),
        api.getOverview(),
        diagnosticsCall,
      ])
      if (!mounted.current) return
      setStatus(statusResult)
      setOverview(classifyOverview(overviewResult))
      const parsed = diagnosticsResult
        ? parseDiagnostics(diagnosticsResult)
        : ({
            kind: 'error',
            failure: {
              kind: 'internal',
              status: null,
              reason: 'Canal de diagnóstico indisponível nesta versão da ponte.',
            },
          } as const)
      setDiagnostics(parsed)
      setUpdatedAt(new Date())
      if (parsed.kind === 'ready' && parsed.data.latencyMs !== null) {
        const sample = { at: parsed.data.checkedAt.getTime(), ms: parsed.data.latencyMs }
        setSamples((current) => [...current, sample].slice(-LATENCY_WINDOW))
      }
    } catch {
      if (!mounted.current) return
      setStatus({ ok: false, status: null, data: null, error: 'Falha ao consultar o servidor' })
      setOverview({ kind: 'error', reason: 'Falha ao consultar o servidor.' })
      setDiagnostics({
        kind: 'error',
        failure: { kind: 'internal', status: null, reason: 'Falha ao consultar o servidor.' },
      })
    } finally {
      if (mounted.current) setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    mounted.current = true
    void refresh()
    const timer = window.setInterval(() => void refresh(), REFRESH_MS)
    return () => {
      mounted.current = false
      window.clearInterval(timer)
    }
  }, [refresh])

  return { status, overview, diagnostics, samples, updatedAt, refreshing, refresh }
}
