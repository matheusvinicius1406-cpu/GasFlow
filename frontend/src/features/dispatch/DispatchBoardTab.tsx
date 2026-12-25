import { useMemo, useState } from 'react'
import {
  AlertTriangle,
  Bell,
  Crosshair,
  LocateFixed,
  MapPin,
  Navigation,
  RefreshCw,
  Route,
  UserPlus,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Select'
import { EmptyState } from '@/components/ui/EmptyState'
import { DriverMap, type DriverMapPoint, type MapStopMarker } from '@/components/map/DriverMap'
import { useAssignDelivery, useDispatchRoutingStatus } from '@/lib/api/hooks'
import { useToast } from '@/components/ui/Toast'
import { cn } from '@/lib/utils'
import {
  ageLabel,
  demandLabel,
  driverStatusLabel,
  errorMessage,
  formatDateTime,
  formatTime,
  priorityLabel,
  statusLabel,
} from './format'
import type { DispatchBoard, DispatchDelivery, DispatchDriver } from './types'

interface LivePoint {
  driver_id: string
  latitude: number
  longitude: number
  recorded_at: string
}

interface DispatchBoardTabProps {
  board: DispatchBoard
  liveByDriver: Record<string, LivePoint>
  isRealtimeConnected: boolean
  selectedDriverId: string
  onSelectDriver: (driverId: string) => void
  onOpenTrip: (driverId: string) => void
}

const PRIORITY_BADGE: Record<string, string> = {
  URGENT: 'border-[#ff6b00]/50 bg-[#ff6b00]/15 text-[#ffb37a]',
  HIGH: 'border-[#f5b52e]/40 bg-[#f5b52e]/10 text-[#f5d27a]',
  NORMAL: 'border-border bg-secondary text-secondary-foreground',
  LOW: 'border-border bg-transparent text-muted-foreground',
}

function PriorityBadge({ priority }: { priority: string }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide',
        PRIORITY_BADGE[priority] ?? PRIORITY_BADGE.NORMAL
      )}
    >
      {priorityLabel(priority)}
    </span>
  )
}

const STATUS_BADGE: Record<string, 'default' | 'secondary' | 'success' | 'warning' | 'destructive' | 'outline'> = {
  PENDING: 'secondary',
  ASSIGNED: 'default',
  DISPATCHED: 'default',
  EN_ROUTE: 'warning',
  ARRIVED: 'warning',
  DELIVERED: 'success',
  FAILED: 'destructive',
  CANCELLED: 'secondary',
}

function capacityHint(driver: DispatchDriver): string {
  const parts: string[] = []
  for (const row of driver.stock) {
    const free = driver.available_to_promise[row.product_codigo] ?? 0
    parts.push(`${row.product_codigo}: ${free}/${row.full_tanks_loaded}`)
  }
  if (parts.length > 0) return ` · carga ${parts.join(', ')}`
  const vehicleCaps = driver.vehicle?.capacities ?? []
  if (vehicleCaps.length > 0) {
    return ` · veículo ${vehicleCaps.map((c) => `${c.product_codigo}: ${c.available}/${c.max_capacity}`).join(', ')}`
  }
  return ''
}

function driverOptionLabel(driver: DispatchDriver): string {
  return `${driver.name} · ${driverStatusLabel(driver.status)}${driver.active_deliveries ? ` · ${driver.active_deliveries} ativa(s)` : ''}${capacityHint(driver)}`
}

function DriverCapacityPreview({ driver }: { driver: DispatchDriver }) {
  const hasStock = driver.stock.length > 0
  const caps = driver.vehicle?.capacities ?? []
  return (
    <div className="mt-2 rounded-md border border-border bg-background px-3 py-2 text-xs text-muted-foreground">
      {driver.stock_blocked ? (
        <p className="font-medium text-destructive">
          Carga bloqueada: {driver.stock_blocked_reason || 'reconciliação pendente'}
        </p>
      ) : null}
      {hasStock ? (
        <div className="space-y-0.5">
          {driver.stock.map((row) => (
            <p key={row.product_codigo}>
              <span className="text-foreground">{row.product_name || row.product_codigo}</span>: carregado{' '}
              {row.full_tanks_loaded}, comprometido {row.committed}, livre{' '}
              {driver.available_to_promise[row.product_codigo] ?? 0}
            </p>
          ))}
        </div>
      ) : (
        <p>Sem controle de carga cadastrado para este entregador.</p>
      )}
      {driver.vehicle ? (
        <div className="mt-1 space-y-0.5">
          <p className="text-foreground">
            Veículo {driver.vehicle.plate} · {driver.vehicle.vehicle_type}
          </p>
          {caps.length > 0 ? (
            caps.map((cap) => (
              <p key={cap.product_codigo}>
                {cap.product_name || cap.product_codigo}: livre {cap.available} de {cap.max_capacity}{' '}
                (carregado {cap.loaded}, reservado {cap.reserved}, comprometido {cap.committed})
              </p>
            ))
          ) : (
            <p>Veículo sem capacidade por produto cadastrada.</p>
          )}
        </div>
      ) : (
        <p className="mt-1">Sem veículo vinculado.</p>
      )}
    </div>
  )
}

interface DeliveryRowProps {
  delivery: DispatchDelivery
  drivers: DispatchDriver[]
  active?: boolean
  onOpenTrip?: (driverId: string) => void
}

function DispatchDeliveryRow({ delivery, drivers, active = false, onOpenTrip }: DeliveryRowProps) {
  const assignDelivery = useAssignDelivery()
  const toast = useToast()
  const [targetDriver, setTargetDriver] = useState('')
  const [error, setError] = useState<string | null>(null)

  const target = drivers.find((d) => d.driver_id === targetDriver) ?? null
  const isSameDriver = active && targetDriver === delivery.driver_id
  const canSubmit = Boolean(targetDriver) && !assignDelivery.isPending && !isSameDriver

  const submit = async () => {
    if (!canSubmit) return
    setError(null)
    try {
      const result = await assignDelivery.mutateAsync({
        id: delivery.id,
        driver_id: targetDriver,
        expected_version: delivery.version,
      })
      toast.success(result.action === 'reassigned' ? 'Entrega reatribuída' : 'Entrega atribuída', `${delivery.customer_name || delivery.order_id}`)
      setTargetDriver('')
    } catch (err) {
      const message = errorMessage(err, 'Não foi possível atribuir a entrega.')
      setError(message)
      toast.error('Falha na atribuição', message)
    }
  }

  return (
    <li className="rounded-lg border border-border bg-card p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <p className="truncate font-medium text-foreground">{delivery.customer_name || delivery.order_id}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {delivery.address_label || 'Endereço não informado'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <PriorityBadge priority={delivery.priority} />
          <Badge variant={STATUS_BADGE[delivery.status] ?? 'secondary'}>{statusLabel(delivery.status)}</Badge>
        </div>
      </div>

      <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
        <div className="min-w-0">
          <dt className="text-muted-foreground">Produtos</dt>
          <dd className="break-words text-foreground">{demandLabel(delivery)}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">Previsão</dt>
          <dd className={cn('text-foreground', delivery.late && 'text-[#ffb37a]')}>
            {delivery.scheduled_at ? formatDateTime(delivery.scheduled_at) : 'Sem horário previsto'}
            {delivery.late && delivery.delay_minutes !== null ? ` · ${delivery.delay_minutes} min de atraso` : ''}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">Parada</dt>
          <dd className="text-foreground">
            {delivery.sequence ? `#${delivery.sequence} · ` : ''}
            {delivery.has_coordinates ? (
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3 w-3" aria-hidden="true" />
                {delivery.latitude?.toFixed(5)}, {delivery.longitude?.toFixed(5)}
              </span>
            ) : (
              'Sem coordenadas'
            )}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">{active ? 'Entregador atual' : 'Pedido'}</dt>
          <dd className="truncate text-foreground">
            {active ? delivery.driver_name || delivery.driver_id || '—' : delivery.order_id}
          </dd>
        </div>
      </dl>

      {delivery.notes ? (
        <p className="mt-2 rounded-md bg-secondary/60 px-2 py-1 text-xs text-secondary-foreground">
          Obs.: {delivery.notes}
        </p>
      ) : null}

      <div className="mt-3 space-y-2">
        <label className="block text-xs font-medium text-muted-foreground" htmlFor={`assign-${delivery.id}`}>
          {active ? 'Reatribuir para' : 'Atribuir a'}
        </label>
        <Select
          id={`assign-${delivery.id}`}
          className="h-11 min-h-11"
          value={targetDriver}
          onChange={(event) => {
            setTargetDriver(event.target.value)
            setError(null)
          }}
        >
          <option value="">Escolher entregador</option>
          {drivers.map((driver) => (
            <option
              key={driver.driver_id}
              value={driver.driver_id}
              disabled={driver.status === 'OFFLINE' || driver.status === 'PAUSED' || driver.status === 'DISABLED' || driver.status === 'INACTIVE' || !driver.active}
            >
              {driverOptionLabel(driver)}
            </option>
          ))}
        </Select>
        {target ? <DriverCapacityPreview driver={target} /> : null}
        {error ? (
          <p role="alert" className="text-xs font-medium text-destructive">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            className="h-11 min-h-11"
            onClick={submit}
            disabled={!canSubmit}
          >
            {assignDelivery.isPending ? (
              'Salvando…'
            ) : (
              <>
                {active ? <RefreshCw className="mr-1.5 h-4 w-4" aria-hidden="true" /> : <UserPlus className="mr-1.5 h-4 w-4" aria-hidden="true" />}
                {active ? 'Reatribuir' : 'Atribuir'}
              </>
            )}
          </Button>
          {active && delivery.driver_id && onOpenTrip ? (
            <Button
              type="button"
              variant="outline"
              className="h-11 min-h-11"
              onClick={() => onOpenTrip(delivery.driver_id as string)}
            >
              Abrir viagem
            </Button>
          ) : null}
        </div>
      </div>
    </li>
  )
}

export function DispatchBoardTab({
  board,
  liveByDriver,
  isRealtimeConnected,
  selectedDriverId,
  onSelectDriver,
  onOpenTrip,
}: DispatchBoardTabProps) {
  const [priorityFilter, setPriorityFilter] = useState('')
  const [listFilter, setListFilter] = useState<'ALL' | 'UNASSIGNED' | 'ACTIVE'>('ALL')
  const [followDriver, setFollowDriver] = useState(false)
  const [centerTarget, setCenterTarget] = useState<{ latitude: number; longitude: number; zoom?: number } | null>(null)
  const [showDrivers, setShowDrivers] = useState(true)
  const [showStops, setShowStops] = useState(true)
  const [showDepot, setShowDepot] = useState(true)
  const { data: geo } = useDispatchRoutingStatus()

  const { summary } = board
  const drivers = board.drivers

  const filteredActive = useMemo(
    () =>
      board.active.filter((item) => {
        if (selectedDriverId && item.driver_id !== selectedDriverId) return false
        if (priorityFilter && item.priority !== priorityFilter) return false
        return true
      }),
    [board.active, selectedDriverId, priorityFilter]
  )

  const filteredUnassigned = useMemo(
    () =>
      board.unassigned.filter((item) => {
        if (priorityFilter && item.priority !== priorityFilter) return false
        return true
      }),
    [board.unassigned, priorityFilter]
  )

  const mapStops: MapStopMarker[] = useMemo(
    () =>
      showStops
        ? filteredActive
            .filter((item) => item.has_coordinates && item.latitude !== null && item.longitude !== null)
            .map((item, idx) => ({
              delivery_id: item.id,
              latitude: item.latitude as number,
              longitude: item.longitude as number,
              sequence: item.sequence ?? idx + 1,
              label: `${item.customer_name || item.order_id} · ${item.driver_name || item.driver_id || ''}`,
              status: item.status,
            }))
        : [],
    [filteredActive, showStops]
  )

  const mapPoints: DriverMapPoint[] = useMemo(() => {
    if (!showDrivers) return []
    const points: DriverMapPoint[] = []
    for (const driver of drivers) {
      if (selectedDriverId && driver.driver_id !== selectedDriverId) continue
      const live = liveByDriver[driver.driver_id]
      if (live) {
        points.push({
          driver_id: driver.driver_id,
          name: driver.name,
          latitude: live.latitude,
          longitude: live.longitude,
          timestamp: live.recorded_at,
          is_stale: false,
          age_seconds: Math.max(0, Math.floor((Date.now() - new Date(live.recorded_at).getTime()) / 1000)),
        })
        continue
      }
      const loc = driver.location
      if (loc) {
        points.push({
          driver_id: driver.driver_id,
          name: driver.name,
          latitude: loc.latitude,
          longitude: loc.longitude,
          accuracy: loc.accuracy,
          speed: loc.speed,
          timestamp: loc.timestamp ?? '',
          is_stale: loc.is_stale,
          age_seconds: loc.age_seconds ?? undefined,
        })
      }
    }
    return points
  }, [drivers, liveByDriver, selectedDriverId, showDrivers])

  const selectedDriver = selectedDriverId ? drivers.find((d) => d.driver_id === selectedDriverId) ?? null : null

  const followPoint =
    followDriver && selectedDriverId
      ? mapPoints.find((p) => p.driver_id === selectedDriverId) ?? null
      : null

  const focus = centerTarget
    ? centerTarget
    : followPoint
      ? { latitude: followPoint.latitude, longitude: followPoint.longitude, zoom: 15 }
      : null

  const nextStop = useMemo(() => {
    if (!selectedDriverId) return null
    return (
      filteredActive
        .filter((item) => item.driver_id === selectedDriverId && item.has_coordinates && item.latitude !== null && item.longitude !== null)
        .sort((a, b) => (a.sequence ?? 999) - (b.sequence ?? 999))[0] ?? null
    )
  }, [filteredActive, selectedDriverId])

  const centerNextStop = () => {
    if (!nextStop || nextStop.latitude === null || nextStop.longitude === null) return
    setFollowDriver(false)
    setCenterTarget({ latitude: nextStop.latitude, longitude: nextStop.longitude, zoom: 15 })
  }

  const driversWithLive = drivers

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-4">
        <div className="rounded-lg border border-border bg-card p-3">
          <p className="text-xs text-muted-foreground">Aguardando despacho</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">{summary.deliveries.pending}</p>
        </div>
        <div className="rounded-lg border border-border bg-card p-3">
          <p className="text-xs text-muted-foreground">Em rota</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">{summary.deliveries.active}</p>
          {summary.deliveries.late > 0 ? (
            <p className="mt-0.5 text-xs text-[#ffb37a]">{summary.deliveries.late} em atraso</p>
          ) : null}
        </div>
        <div className="rounded-lg border border-border bg-card p-3">
          <p className="text-xs text-muted-foreground">Entregues hoje</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">{summary.deliveries.delivered_today}</p>
          {summary.deliveries.failed_today > 0 ? (
            <p className="mt-0.5 text-xs text-destructive">{summary.deliveries.failed_today} falha(s)</p>
          ) : null}
        </div>
        <div className="rounded-lg border border-border bg-card p-3">
          <p className="text-xs text-muted-foreground">Equipe disponível</p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">
            {summary.drivers.available}
            <span className="ml-1 text-sm font-normal text-muted-foreground">/ {summary.drivers.total}</span>
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {summary.drivers.with_gps} com GPS{summary.drivers.stale_gps > 0 ? ` · ${summary.drivers.stale_gps} desatualizado(s)` : ''}
          </p>
        </div>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="text-base">Mapa e filtros</CardTitle>
              <span className="text-xs text-muted-foreground">
                {isRealtimeConnected ? 'Posições ao vivo via tempo real' : 'Tempo real reconectando · consulta periódica ativa'}
              </span>
            </div>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
              <div>
                <label className="mb-1 block text-xs text-muted-foreground" htmlFor="dispatch-driver-filter">
                  Entregador
                </label>
                <Select
                  id="dispatch-driver-filter"
                  className="h-11 min-h-11"
                  value={selectedDriverId}
                  onChange={(event) => {
                    onSelectDriver(event.target.value)
                    setCenterTarget(null)
                    if (!event.target.value) setFollowDriver(false)
                  }}
                >
                  <option value="">Todos os entregadores</option>
                  {driversWithLive.map((driver) => (
                    <option key={driver.driver_id} value={driver.driver_id}>
                      {driver.name} · {driverStatusLabel(driver.status)}
                    </option>
                  ))}
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-muted-foreground" htmlFor="dispatch-priority-filter">
                  Prioridade
                </label>
                <Select
                  id="dispatch-priority-filter"
                  className="h-11 min-h-11"
                  value={priorityFilter}
                  onChange={(event) => setPriorityFilter(event.target.value)}
                >
                  <option value="">Todas as prioridades</option>
                  <option value="URGENT">Urgente</option>
                  <option value="HIGH">Alta</option>
                  <option value="NORMAL">Normal</option>
                  <option value="LOW">Baixa</option>
                </Select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-muted-foreground" htmlFor="dispatch-list-filter">
                  Lista
                </label>
                <Select
                  id="dispatch-list-filter"
                  className="h-11 min-h-11"
                  value={listFilter}
                  onChange={(event) => setListFilter(event.target.value as 'ALL' | 'UNASSIGNED' | 'ACTIVE')}
                >
                  <option value="ALL">Aguardando e em rota</option>
                  <option value="UNASSIGNED">Somente aguardando</option>
                  <option value="ACTIVE">Somente em rota</option>
                </Select>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant={followDriver ? 'default' : 'outline'}
                className="h-11 min-h-11"
                aria-pressed={followDriver}
                disabled={!selectedDriverId || (!followPoint && !mapPoints.some((p) => p.driver_id === selectedDriverId))}
                onClick={() => {
                  setCenterTarget(null)
                  setFollowDriver((prev) => !prev)
                }}
              >
                <LocateFixed className="mr-1.5 h-4 w-4" aria-hidden="true" />
                {followDriver ? 'Seguindo entregador' : 'Seguir entregador'}
              </Button>
              <Button
                type="button"
                variant="outline"
                className="h-11 min-h-11"
                disabled={!nextStop}
                onClick={centerNextStop}
              >
                <Crosshair className="mr-1.5 h-4 w-4" aria-hidden="true" />
                Centralizar próxima parada
              </Button>
            </div>
            {selectedDriver ? (
              <div className="text-xs text-muted-foreground">
                <span className="font-medium text-foreground">{selectedDriver.name}</span> ·{' '}
                {driverStatusLabel(selectedDriver.status)} ·{' '}
                {selectedDriver.location
                  ? `GPS ${selectedDriver.location.is_stale ? 'desatualizado' : 'recente'} (${ageLabel(selectedDriver.location.timestamp)})`
                  : 'sem posição GPS'}
                {nextStop ? ` · próxima parada: ${nextStop.customer_name || nextStop.order_id} (${formatTime(nextStop.scheduled_at)})` : ' · sem próxima parada com coordenadas'}
              </div>
            ) : null}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-lg border border-border bg-background p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
                <Route className="h-4 w-4 text-primary" aria-hidden="true" />
                {geo
                  ? geo.routing.label
                  : 'Carregando estado do roteamento…'}
              </span>
              {geo ? (
                <Badge variant={geo.routing.real_routing ? 'success' : 'warning'}>
                  {geo.routing.real_routing ? 'Rota viária real' : 'Sem rota viária real'}
                </Badge>
              ) : null}
            </div>
            {geo && !geo.routing.real_routing ? (
              <p className="mt-1 text-muted-foreground">
                {geo.routing.reason || 'Roteamento viário real não está configurado.'} As distâncias
                exibidas são estimativas em linha reta, não rotas de rua.
              </p>
            ) : null}
            {geo?.depot_configured && geo.depot ? (
              <p className="mt-1 text-muted-foreground">
                Depósito oficial:{' '}
                <span className="text-foreground">
                  {geo.depot.label || 'coordenada configurada'}
                </span>
                {geo.depot.address ? ` · ${geo.depot.address}` : ''} · origem{' '}
                {geo.depot.source === 'env' ? 'variável de ambiente' : 'configurações comerciais'}
              </p>
            ) : geo && !geo.depot_configured ? (
              <p className="mt-1 text-muted-foreground">
                Coordenada oficial do depósito não configurada — o mapa não exibe marcador de
                depósito.{' '}
                <Link
                  className="text-primary underline-offset-4 hover:underline"
                  to="/app/settings/commercial"
                >
                  Configurar nas configurações comerciais
                </Link>
              </p>
            ) : null}
          </div>

          <div className="flex flex-wrap gap-2" role="group" aria-label="Camadas do mapa">
            <Button
              type="button"
              size="sm"
              variant={showDrivers ? 'default' : 'outline'}
              aria-pressed={showDrivers}
              onClick={() => setShowDrivers((prev) => !prev)}
            >
              Entregadores
            </Button>
            <Button
              type="button"
              size="sm"
              variant={showStops ? 'default' : 'outline'}
              aria-pressed={showStops}
              onClick={() => setShowStops((prev) => !prev)}
            >
              Paradas
            </Button>
            <Button
              type="button"
              size="sm"
              variant={showDepot ? 'default' : 'outline'}
              aria-pressed={showDepot}
              disabled={!geo?.depot_configured}
              onClick={() => setShowDepot((prev) => !prev)}
            >
              Depósito
            </Button>
          </div>

          <DriverMap
            points={mapPoints}
            stopMarkers={mapStops}
            depot={showDepot && geo?.depot ? geo.depot : null}
            viewport={geo?.map.viewport ?? null}
            focus={focus}
            className="h-[320px] sm:h-[420px]"
          />
          {mapPoints.length === 0 && mapStops.length === 0 && !(showDepot && geo?.depot) ? (
            <p className="text-xs text-muted-foreground">
              O mapa aparece quando houver posição de entregador, parada com coordenadas reais ou
              coordenada oficial do depósito configurada. Coordenadas nunca são inventadas.
            </p>
          ) : null}
          <p className="text-[11px] text-muted-foreground">
            Mapa © OpenStreetMap contributors. Coordenadas das paradas são as mesmas exibidas na
            lista.
          </p>

          {board.alerts.length > 0 ? (
            <div className="rounded-lg border border-border bg-background p-3">
              <div className="mb-2 flex items-center gap-2 text-sm font-medium text-foreground">
                <Bell className="h-4 w-4 text-[#f5b52e]" aria-hidden="true" />
                Alertas operacionais
                <span className="rounded-md bg-secondary px-1.5 py-0.5 text-xs tabular-nums text-secondary-foreground">
                  {board.alerts.length}
                </span>
              </div>
              <ul className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                {board.alerts.map((alert) => (
                  <li
                    key={alert.id}
                    className={cn(
                      'rounded-md border-l-2 bg-card px-3 py-2 text-xs',
                      alert.severity === 'critical'
                        ? 'border-l-destructive'
                        : alert.severity === 'warning'
                          ? 'border-l-[#f5b52e]'
                          : 'border-l-border'
                    )}
                  >
                    <button
                      type="button"
                      className="w-full text-left"
                      onClick={() => {
                        if (alert.driver_id) {
                          onSelectDriver(alert.driver_id)
                          setCenterTarget(null)
                        }
                      }}
                      disabled={!alert.driver_id}
                    >
                      <span className="flex items-center gap-1.5 font-medium text-foreground">
                        {alert.severity === 'critical' ? <AlertTriangle className="h-3.5 w-3.5 text-destructive" aria-hidden="true" /> : null}
                        {alert.title}
                      </span>
                      <span className="mt-0.5 block text-muted-foreground">{alert.message}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardContent>
      </Card>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {listFilter !== 'ACTIVE' && !selectedDriverId ? (
          <Card className="min-w-0">
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center justify-between gap-2 text-base">
                <span className="flex items-center gap-2">
                  <Navigation className="h-4 w-4 text-primary" aria-hidden="true" />
                  Aguardando despacho
                </span>
                <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium tabular-nums text-secondary-foreground">
                  {filteredUnassigned.length}
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="min-w-0">
              {filteredUnassigned.length === 0 ? (
                <EmptyState
                  icon={Navigation}
                  title="Nenhuma entrega aguardando"
                  description="Não há entregas pendentes para os filtros selecionados."
                  className="py-8"
                />
              ) : (
                <ul className="space-y-3">
                  {filteredUnassigned.map((delivery) => (
                    <DispatchDeliveryRow key={delivery.id} delivery={delivery} drivers={drivers} />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        ) : null}

        {listFilter !== 'UNASSIGNED' ? (
          <Card className={cn('min-w-0', selectedDriverId && 'xl:col-span-2')}>
            <CardHeader className="pb-3">
              <CardTitle className="flex items-center justify-between gap-2 text-base">
                <span className="flex items-center gap-2">
                  <LocateFixed className="h-4 w-4 text-primary" aria-hidden="true" />
                  Entregas em rota
                </span>
                <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium tabular-nums text-secondary-foreground">
                  {filteredActive.length}
                </span>
              </CardTitle>
            </CardHeader>
            <CardContent className="min-w-0">
              {filteredActive.length === 0 ? (
                <EmptyState
                  icon={LocateFixed}
                  title="Nenhuma entrega em rota"
                  description="Atribua uma entrega para iniciar o acompanhamento no mapa."
                  className="py-8"
                />
              ) : (
                <ul className="space-y-3">
                  {filteredActive.map((delivery) => (
                    <DispatchDeliveryRow
                      key={delivery.id}
                      delivery={delivery}
                      drivers={drivers}
                      active
                      onOpenTrip={onOpenTrip}
                    />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        ) : null}
      </div>
    </div>
  )
}
