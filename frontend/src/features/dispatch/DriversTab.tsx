import { useState } from 'react'
import { Fuel, MapPin, Route, Truck, UserCog } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Select } from '@/components/ui/Select'
import { EmptyState } from '@/components/ui/EmptyState'
import { useToast } from '@/components/ui/Toast'
import { useAssignDelivery } from '@/lib/api/hooks'
import {
  ageLabel,
  demandLabel,
  driverStatusLabel,
  errorMessage,
  formatTime,
  statusLabel,
} from './format'
import type { DispatchBoard, DispatchDelivery, DispatchDriver } from './types'

interface DriversTabProps {
  board: DispatchBoard
  onFocusDriver: (driverId: string) => void
}

const DRIVER_STATUS_BADGE: Record<string, 'success' | 'warning' | 'secondary' | 'destructive' | 'default'> = {
  AVAILABLE: 'success',
  BUSY: 'warning',
  PAUSED: 'secondary',
  OFFLINE: 'secondary',
  DISABLED: 'destructive',
  INACTIVE: 'secondary',
}

function ReassignRow({
  delivery,
  currentDriver,
  drivers,
}: {
  delivery: DispatchDelivery
  currentDriver: DispatchDriver
  drivers: DispatchDriver[]
}) {
  const assignDelivery = useAssignDelivery()
  const toast = useToast()
  const [targetId, setTargetId] = useState('')
  const [error, setError] = useState<string | null>(null)

  const others = drivers.filter((d) => d.driver_id !== currentDriver.driver_id)
  const target = others.find((d) => d.driver_id === targetId) ?? null

  const reassign = async () => {
    if (!targetId || assignDelivery.isPending) return
    setError(null)
    try {
      const result = await assignDelivery.mutateAsync({
        id: delivery.id,
        driver_id: targetId,
        expected_version: delivery.version,
      })
      toast.success(
        result.action === 'reassigned' ? 'Entrega reatribuída' : 'Entrega atribuída',
        `${delivery.customer_name || delivery.order_id} → ${target?.name ?? targetId}`
      )
      setTargetId('')
    } catch (err) {
      const message = errorMessage(err, 'Não foi possível reatribuir a entrega.')
      setError(message)
      toast.error('Falha na reatribuição', message)
    }
  }

  return (
    <li className="rounded-md border border-border bg-background p-2.5">
      <div className="flex flex-wrap items-start justify-between gap-2 text-xs">
        <div className="min-w-0">
          <p className="truncate font-medium text-foreground">{delivery.customer_name || delivery.order_id}</p>
          <p className="mt-0.5 text-muted-foreground">
            {statusLabel(delivery.status)} · {formatTime(delivery.scheduled_at)} · {demandLabel(delivery)}
          </p>
        </div>
        <Badge variant="outline">Parada {delivery.sequence ?? '—'}</Badge>
      </div>
      {others.length > 0 ? (
        <div className="mt-2 space-y-2">
          <Select
            aria-label={`Entregador de destino para ${delivery.customer_name || delivery.order_id}`}
            className="h-11 min-h-11 text-xs"
            value={targetId}
            onChange={(event) => {
              setTargetId(event.target.value)
              setError(null)
            }}
          >
            <option value="">Reatribuir para…</option>
            {others.map((driver) => (
              <option
                key={driver.driver_id}
                value={driver.driver_id}
                disabled={driver.status === 'OFFLINE' || driver.status === 'PAUSED' || driver.status === 'DISABLED' || driver.status === 'INACTIVE' || !driver.active}
              >
                {driver.name} · {driverStatusLabel(driver.status)}
                {driver.active_deliveries ? ` · ${driver.active_deliveries} ativa(s)` : ''}
              </option>
            ))}
          </Select>
          {target ? (
            <p className="text-[11px] text-muted-foreground">
              {target.stock.length > 0
                ? `Carga livre: ${target.stock.map((s) => `${s.product_codigo} ${target.available_to_promise[s.product_codigo] ?? 0}/${s.full_tanks_loaded}`).join(', ')}`
                : 'Sem controle de carga cadastrado para o destino.'}
              {target.vehicle
                ? target.vehicle.capacities.length > 0
                  ? ` · Veículo ${target.vehicle.plate}: ${target.vehicle.capacities.map((c) => `${c.product_codigo} ${c.available}/${c.max_capacity}`).join(', ')}`
                  : ` · Veículo ${target.vehicle.plate} sem capacidade por produto`
                : ' · Sem veículo vinculado'}
            </p>
          ) : null}
          {error ? (
            <p role="alert" className="text-xs font-medium text-destructive">
              {error}
            </p>
          ) : null}
          <Button
            type="button"
            variant="outline"
            className="h-11 min-h-11 w-full"
            disabled={!targetId || assignDelivery.isPending}
            onClick={reassign}
          >
            {assignDelivery.isPending ? 'Reatribuindo…' : 'Reatribuir entrega'}
          </Button>
        </div>
      ) : (
        <p className="mt-2 text-[11px] text-muted-foreground">Nenhum outro entregador cadastrado para reatribuir.</p>
      )}
    </li>
  )
}

function DriverCard({
  driver,
  board,
  onFocusDriver,
}: {
  driver: DispatchDriver
  board: DispatchBoard
  onFocusDriver: (driverId: string) => void
}) {
  const activeDeliveries = board.active
    .filter((item) => item.driver_id === driver.driver_id)
    .sort((a, b) => (a.sequence ?? 999) - (b.sequence ?? 999))
  const suppressions = Object.entries(driver.available_to_promise)
  const location = driver.location

  return (
    <Card className="min-w-0">
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <CardTitle className="flex items-center gap-2 text-base">
              <span className="truncate">{driver.name}</span>
            </CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              {driver.active_deliveries} entrega(s) ativa(s) ·{' '}
              {location
                ? `GPS ${location.is_stale ? 'desatualizado' : 'recente'} (${ageLabel(location.timestamp)})`
                : 'sem posição GPS'}
            </p>
          </div>
          <Badge variant={DRIVER_STATUS_BADGE[driver.status] ?? 'secondary'}>
            {driverStatusLabel(driver.status)}
          </Badge>
        </div>
        <div className="flex flex-wrap gap-2 pt-1">
          <Button type="button" variant="outline" className="h-11 min-h-11" onClick={() => onFocusDriver(driver.driver_id)}>
            <MapPin className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Abrir no mapa
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {driver.stock_blocked ? (
          <div className="rounded-md border border-destructive/50 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            Carga bloqueada: {driver.stock_blocked_reason || 'reconciliação pendente'}
          </div>
        ) : null}

        <section aria-label={`Carga do entregador ${driver.name}`}>
          <h4 className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            <Fuel className="h-3.5 w-3.5" aria-hidden="true" />
            Carga do entregador
          </h4>
          {driver.stock_tracked && driver.stock.length > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[280px] text-left text-xs">
                <thead className="text-muted-foreground">
                  <tr>
                    <th className="py-1 pr-2 font-medium">Produto</th>
                    <th className="py-1 pr-2 font-medium">Carregado</th>
                    <th className="py-1 pr-2 font-medium">Comprometido</th>
                    <th className="py-1 pr-2 font-medium">Livre</th>
                    <th className="py-1 font-medium">Vazios</th>
                  </tr>
                </thead>
                <tbody>
                  {driver.stock.map((row) => (
                    <tr key={row.product_codigo} className="border-t border-border">
                      <td className="py-1 pr-2 text-foreground">{row.product_name || row.product_codigo}</td>
                      <td className="py-1 pr-2 tabular-nums text-foreground">{row.full_tanks_loaded}</td>
                      <td className="py-1 pr-2 tabular-nums text-foreground">{row.committed}</td>
                      <td className="py-1 pr-2 tabular-nums text-foreground">
                        {driver.available_to_promise[row.product_codigo] ?? 0}
                      </td>
                      <td className="py-1 tabular-nums text-foreground">{row.empty_tanks_returned}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Sem controle de carga cadastrado para este entregador.</p>
          )}
          {suppressions.length > 0 ? (
            <p className="mt-1 text-[11px] text-muted-foreground">
              Disponível para prometer: {suppressions.map(([code, qty]) => `${code} ${qty}`).join(' · ')}
            </p>
          ) : null}
        </section>

        <section aria-label={`Veículo do entregador ${driver.name}`}>
          <h4 className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            <Truck className="h-3.5 w-3.5" aria-hidden="true" />
            Veículo e capacidade
          </h4>
          {driver.vehicle ? (
            <div className="space-y-1.5">
              <p className="text-xs text-foreground">
                {driver.vehicle.plate} · {driver.vehicle.vehicle_type}
                {driver.vehicle.model ? ` · ${driver.vehicle.model}` : ''} · {driver.vehicle.status}
              </p>
              {driver.vehicle.capacities.length > 0 ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[300px] text-left text-xs">
                    <thead className="text-muted-foreground">
                      <tr>
                        <th className="py-1 pr-2 font-medium">Produto</th>
                        <th className="py-1 pr-2 font-medium">Capacidade</th>
                        <th className="py-1 pr-2 font-medium">Carregado</th>
                        <th className="py-1 pr-2 font-medium">Reservado</th>
                        <th className="py-1 pr-2 font-medium">Comprometido</th>
                        <th className="py-1 font-medium">Livre</th>
                      </tr>
                    </thead>
                    <tbody>
                      {driver.vehicle.capacities.map((cap) => (
                        <tr key={cap.product_codigo} className="border-t border-border">
                          <td className="py-1 pr-2 text-foreground">{cap.product_name || cap.product_codigo}</td>
                          <td className="py-1 pr-2 tabular-nums text-foreground">{cap.max_capacity}</td>
                          <td className="py-1 pr-2 tabular-nums text-foreground">{cap.loaded}</td>
                          <td className="py-1 pr-2 tabular-nums text-foreground">{cap.reserved}</td>
                          <td className="py-1 pr-2 tabular-nums text-foreground">{cap.committed}</td>
                          <td className="py-1 tabular-nums text-foreground">{cap.available}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">Veículo sem capacidade por produto cadastrada.</p>
              )}
            </div>
          ) : (
            <p className="text-xs text-muted-foreground">Sem veículo vinculado.</p>
          )}
          <p className="mt-1 text-[11px] text-muted-foreground">
            Unidades por produto. O sistema não registra peso (kg) na capacidade.
          </p>
        </section>

        <section aria-label={`Entregas ativas de ${driver.name}`}>
          <h4 className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            <Route className="h-3.5 w-3.5" aria-hidden="true" />
            Entregas ativas e reatribuição
          </h4>
          {activeDeliveries.length === 0 ? (
            <p className="text-xs text-muted-foreground">Nenhuma entrega ativa no momento.</p>
          ) : (
            <ul className="space-y-2">
              {activeDeliveries.map((delivery) => (
                <ReassignRow key={delivery.id} delivery={delivery} currentDriver={driver} drivers={board.drivers} />
              ))}
            </ul>
          )}
        </section>
      </CardContent>
    </Card>
  )
}

export function DriversTab({ board, onFocusDriver }: DriversTabProps) {
  if (board.drivers.length === 0) {
    return (
      <EmptyState
        icon={UserCog}
        title="Nenhum entregador ativo"
        description="Cadastre ou ative um entregador para acompanhar capacidade, carga e reatribuições."
      />
    )
  }

  return (
    <div className="space-y-3">
      <p className="text-xs text-muted-foreground">
        Capacidade exibida apenas em unidades reais por produto. Cargas e capacidades comprometidas consideram as entregas ativas de cada entregador. Nenhum peso é estimado.
      </p>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {board.drivers.map((driver) => (
          <DriverCard key={driver.driver_id} driver={driver} board={board} onFocusDriver={onFocusDriver} />
        ))}
      </div>
    </div>
  )
}
