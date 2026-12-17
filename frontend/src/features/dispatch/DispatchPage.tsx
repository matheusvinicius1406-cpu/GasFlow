import { useEffect, useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { BarChart3, Map as MapIcon, RefreshCw, Route, Users } from 'lucide-react'
import { Page, PageActions, PageHeader, PageTitle } from '@/components/layout/Page'
import { Button } from '@/components/ui/Button'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { PermissionDenied } from '@/components/ui/PermissionDenied'
import { useDispatchCenter } from '@/lib/api/hooks'
import { useTrackingSocket } from '@/lib/hooks/useTrackingSocket'
import { cn } from '@/lib/utils'
import { ageLabel, isForbidden } from './format'
import { DispatchBoardTab } from './DispatchBoardTab'
import { TripsTab } from './TripsTab'
import { DriversTab } from './DriversTab'
import { PerformanceTab } from './PerformanceTab'

type TabId = 'despacho' | 'viagens' | 'entregadores' | 'desempenho'

const TABS: Array<{ id: TabId; label: string; icon: typeof MapIcon }> = [
  { id: 'despacho', label: 'Despacho', icon: MapIcon },
  { id: 'viagens', label: 'Viagens', icon: Route },
  { id: 'entregadores', label: 'Entregadores', icon: Users },
  { id: 'desempenho', label: 'Desempenho', icon: BarChart3 },
]

function useOnlineStatus(): boolean {
  const [online, setOnline] = useState(() =>
    typeof navigator === 'undefined' ? true : navigator.onLine !== false
  )
  useEffect(() => {
    const onOnline = () => setOnline(true)
    const onOffline = () => setOnline(false)
    window.addEventListener('online', onOnline)
    window.addEventListener('offline', onOffline)
    return () => {
      window.removeEventListener('online', onOnline)
      window.removeEventListener('offline', onOffline)
    }
  }, [])
  return online
}

export function DispatchPage() {
  const [tab, setTab] = useState<TabId>('despacho')
  const [selectedDriverId, setSelectedDriverId] = useState('')
  const queryClient = useQueryClient()
  const online = useOnlineStatus()
  const {
    data: board,
    isLoading,
    error,
    refetch,
    isFetching,
  } = useDispatchCenter()

  const { lastByDriver, isConnected } = useTrackingSocket({ enabled: tab === 'despacho' })

  const liveByDriver = useMemo(() => {
    const out: Record<string, { driver_id: string; latitude: number; longitude: number; recorded_at: string }> = {}
    for (const [driverId, point] of Object.entries(lastByDriver)) {
      out[driverId] = {
        driver_id: point.driver_id,
        latitude: point.latitude,
        longitude: point.longitude,
        recorded_at: point.recorded_at,
      }
    }
    return out
  }, [lastByDriver])

  const refreshAll = () => {
    queryClient.invalidateQueries({ queryKey: ['dispatch-center'] })
    queryClient.invalidateQueries({ queryKey: ['dispatch-trips'] })
    queryClient.invalidateQueries({ queryKey: ['dispatch-performance'] })
    void refetch()
  }

  const renderBody = () => {
    if (isLoading && !board) {
      return (
        <div className="flex items-center justify-center py-16">
          <LoadingSpinner size="lg" />
        </div>
      )
    }
    if (error && !board) {
      if (isForbidden(error)) {
        return <PermissionDenied description="Seu usuário não tem acesso à Central de Despacho." />
      }
      return (
        <ErrorState
          error={error}
          message="Não foi possível carregar a Central de Despacho."
          onRetry={() => void refetch()}
        />
      )
    }
    if (!board) {
      return (
        <ErrorState
          message="Não foi possível carregar a Central de Despacho."
          onRetry={() => void refetch()}
        />
      )
    }

    if (tab === 'despacho') {
      return (
        <DispatchBoardTab
          board={board}
          liveByDriver={liveByDriver}
          isRealtimeConnected={isConnected}
          selectedDriverId={selectedDriverId}
          onSelectDriver={setSelectedDriverId}
          onOpenTrip={(driverId) => {
            setSelectedDriverId(driverId)
            setTab('viagens')
          }}
        />
      )
    }
    if (tab === 'viagens') {
      return <TripsTab selectedDriverId={selectedDriverId} onSelectDriver={setSelectedDriverId} />
    }
    if (tab === 'entregadores') {
      return (
        <DriversTab
          board={board}
          onFocusDriver={(driverId) => {
            setSelectedDriverId(driverId)
            setTab('despacho')
          }}
        />
      )
    }
    return <PerformanceTab />
  }

  const stale =
    board?.generated_at ? Date.now() - new Date(board.generated_at).getTime() > 120_000 : false

  return (
    <Page className="min-w-0 max-w-full space-y-5">
      <PageHeader>
        <PageTitle
          subtitle="Atribuição, viagens, capacidade da equipe e desempenho em um só lugar."
        >
          Central de Despacho
        </PageTitle>
        <PageActions>
          <div className="flex flex-wrap items-center gap-2">
            {board?.generated_at ? (
              <span className="text-xs text-muted-foreground">
                Atualizado {ageLabel(board.generated_at)}
              </span>
            ) : null}
            <Button
              type="button"
              variant="outline"
              className="h-11 min-h-11"
              onClick={refreshAll}
              disabled={isFetching}
            >
              <RefreshCw
                className={cn('mr-1.5 h-4 w-4', isFetching && 'motion-safe:animate-spin')}
                aria-hidden="true"
              />
              Atualizar
            </Button>
          </div>
        </PageActions>
      </PageHeader>

      {!online ? (
        <div role="status" className="rounded-lg border border-destructive/50 bg-destructive/10 px-3 py-2 text-sm text-destructive">
          Sem conexão com a internet. Os dados exibidos podem estar desatualizados; as ações serão recusadas até a rede voltar.
        </div>
      ) : stale ? (
        <div role="status" className="rounded-lg border border-[#f5b52e]/40 bg-[#f5b52e]/10 px-3 py-2 text-sm text-[#f5d27a]">
          Dados com mais de 2 minutos. A atualização periódica continua tentando reconectar.
        </div>
      ) : null}

      <div
        role="tablist"
        aria-label="Seções da Central de Despacho"
        className="flex gap-1 overflow-x-auto rounded-lg border border-border bg-card p-1"
        onKeyDown={(event) => {
          const currentIndex = TABS.findIndex((item) => item.id === tab)
          let nextIndex: number | null = null
          if (event.key === 'ArrowRight') nextIndex = (currentIndex + 1) % TABS.length
          else if (event.key === 'ArrowLeft') nextIndex = (currentIndex - 1 + TABS.length) % TABS.length
          else if (event.key === 'Home') nextIndex = 0
          else if (event.key === 'End') nextIndex = TABS.length - 1
          if (nextIndex === null) return
          event.preventDefault()
          const nextTab = TABS[nextIndex]
          if (!nextTab) return
          setTab(nextTab.id)
          document.getElementById(`dispatch-tab-${nextTab.id}`)?.focus()
        }}
      >
        {TABS.map((item) => {
          const Icon = item.icon
          const active = tab === item.id
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`dispatch-tab-${item.id}`}
              aria-selected={active}
              aria-controls={active ? `dispatch-panel-${item.id}` : undefined}
              tabIndex={active ? 0 : -1}
              onClick={() => setTab(item.id)}
              className={cn(
                'inline-flex min-h-11 shrink-0 items-center justify-center gap-2 rounded-md px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:px-4',
                active
                  ? 'bg-primary text-primary-foreground'
                  : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
              )}
            >
              <Icon className="h-4 w-4" aria-hidden="true" />
              {item.label}
            </button>
          )
        })}
      </div>

      <div
        role="tabpanel"
        id={`dispatch-panel-${tab}`}
        aria-labelledby={`dispatch-tab-${tab}`}
        className="min-w-0"
      >
        {renderBody()}
      </div>
    </Page>
  )
}
