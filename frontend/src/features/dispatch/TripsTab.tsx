import { useMemo, useState } from 'react'
import { CheckCircle2, Clock, MapPin, Package, Pencil, Route, X } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Select } from '@/components/ui/Select'
import { EmptyState } from '@/components/ui/EmptyState'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { ErrorState } from '@/components/ui/ErrorState'
import { PermissionDenied } from '@/components/ui/PermissionDenied'
import { useToast } from '@/components/ui/Toast'
import { useDispatchTrips, useUpdateDeliveryStatus, useUpdateDeliveryTrip } from '@/lib/api/hooks'
import { cn } from '@/lib/utils'
import {
  PRIORITY_OPTIONS,
  demandLabel,
  errorMessage,
  formatDateTime,
  formatDelaySafe,
  fromLocalInputValue,
  isForbidden,
  priorityLabel,
  statusLabel,
  toLocalInputValue,
} from './format'
import type { DispatchDelivery, DispatchTrip } from './types'

interface TripsTabProps {
  selectedDriverId: string
  onSelectDriver: (driverId: string) => void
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

function StopEditor({ stop, onClose }: { stop: DispatchDelivery; onClose: () => void }) {
  const updateTrip = useUpdateDeliveryTrip()
  const toast = useToast()
  const [scheduledInput, setScheduledInput] = useState(toLocalInputValue(stop.scheduled_at))
  const [priority, setPriority] = useState(stop.priority || 'NORMAL')
  const [notes, setNotes] = useState(stop.notes || '')
  const [error, setError] = useState<string | null>(null)

  const initialScheduled = toLocalInputValue(stop.scheduled_at)
  const initialPriority = stop.priority || 'NORMAL'
  const initialNotes = stop.notes || ''
  const dirty =
    scheduledInput !== initialScheduled || priority !== initialPriority || notes !== initialNotes

  const bumpDelay = (minutes: number) => {
    const base = scheduledInput ? new Date(scheduledInput) : new Date()
    const next = new Date(base.getTime() + minutes * 60_000)
    const pad = (n: number) => String(n).padStart(2, '0')
    setScheduledInput(
      `${next.getFullYear()}-${pad(next.getMonth() + 1)}-${pad(next.getDate())}T${pad(next.getHours())}:${pad(next.getMinutes())}`
    )
  }

  const save = async () => {
    if (!dirty || updateTrip.isPending) return
    setError(null)
    // Envia só os campos alterados: evita transformar o horário existente
    // (ex.: segundos/precisão perdidos no input) e evita bump de versão sem
    // mudança real no backend.
    const payload: {
      id: string
      expected_version: number
      priority?: 'LOW' | 'NORMAL' | 'HIGH' | 'URGENT'
      notes?: string
      scheduled_at?: string | null
    } = { id: stop.id, expected_version: stop.version }
    if (priority !== initialPriority) {
      payload.priority = priority as 'LOW' | 'NORMAL' | 'HIGH' | 'URGENT'
    }
    if (notes !== initialNotes) payload.notes = notes
    if (scheduledInput !== initialScheduled) {
      payload.scheduled_at = scheduledInput ? fromLocalInputValue(scheduledInput) : null
    }
    try {
      await updateTrip.mutateAsync(payload)
      toast.success('Viagem atualizada', stop.customer_name || stop.order_id)
      onClose()
    } catch (err) {
      const message = errorMessage(err, 'Não foi possível salvar a viagem.')
      setError(message)
      toast.error('Falha ao salvar', message)
    }
  }

  return (
    <div className="mt-3 space-y-3 rounded-lg border border-border bg-background p-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-xs font-medium text-muted-foreground" htmlFor={`sched-${stop.id}`}>
            Previsão de entrega (atraso)
          </label>
          <Input
            id={`sched-${stop.id}`}
            type="datetime-local"
            className="h-11 min-h-11"
            value={scheduledInput}
            onChange={(event) => setScheduledInput(event.target.value)}
          />
        </div>
        <div>
          <label className="mb-1 block text-xs font-medium text-muted-foreground" htmlFor={`prio-${stop.id}`}>
            Prioridade
          </label>
          <Select
            id={`prio-${stop.id}`}
            className="h-11 min-h-11"
            value={priority}
            onChange={(event) => setPriority(event.target.value)}
          >
            {PRIORITY_OPTIONS.map((option) => (
              <option key={option} value={option}>
                {priorityLabel(option)}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <div>
        <span className="mb-1 block text-xs font-medium text-muted-foreground">Adiar a partir da previsão</span>
        <div className="grid grid-cols-3 gap-2">
          {[15, 30, 60].map((minutes) => (
            <Button
              key={minutes}
              type="button"
              variant="outline"
              className="h-11 min-h-11"
              onClick={() => bumpDelay(minutes)}
            >
              +{minutes} min
            </Button>
          ))}
        </div>
      </div>
      <div>
        <label className="mb-1 block text-xs font-medium text-muted-foreground" htmlFor={`notes-${stop.id}`}>
          Observação
        </label>
        <textarea
          id={`notes-${stop.id}`}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          rows={3}
          className="flex w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          placeholder="Ex.: cliente pediu para entregar após as 18h"
        />
      </div>
      {error ? (
        <p role="alert" className="text-xs font-medium text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button type="button" className="h-11 min-h-11" disabled={!dirty || updateTrip.isPending} onClick={save}>
          {updateTrip.isPending ? 'Salvando…' : 'Salvar alterações'}
        </Button>
        <Button type="button" variant="outline" className="h-11 min-h-11" onClick={onClose}>
          Fechar
        </Button>
      </div>
    </div>
  )
}

function StopCard({ stop }: { stop: DispatchDelivery }) {
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const updateStatus = useUpdateDeliveryStatus()
  const toast = useToast()
  const isTerminal = ['DELIVERED', 'FAILED', 'CANCELLED'].includes(stop.status)

  const advance = async (status: string) => {
    if (status === 'CANCELLED' && !window.confirm('Cancelar esta parada?')) return
    setError(null)
    try {
      await updateStatus.mutateAsync({ id: stop.id, status })
      toast.success('Status atualizado', `${stop.customer_name || stop.order_id} · ${statusLabel(status)}`)
    } catch (err) {
      const message = errorMessage(err, 'Não foi possível atualizar o status.')
      setError(message)
      toast.error('Falha ao atualizar status', message)
    }
  }

  return (
    <li className="rounded-lg border border-border bg-card p-3">
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 items-start gap-3">
          <span
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary text-xs font-bold text-primary-foreground"
            aria-label={`Parada ${stop.sequence}`}
          >
            {stop.sequence}
          </span>
          <div className="min-w-0">
            <p className="truncate font-medium text-foreground">{stop.customer_name || stop.order_id}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">{stop.address_label || 'Endereço não informado'}</p>
          </div>
        </div>
        <Badge variant={STATUS_BADGE[stop.status] ?? 'secondary'}>{statusLabel(stop.status)}</Badge>
      </div>

      <dl className="mt-2 grid grid-cols-1 gap-x-3 gap-y-1 text-xs sm:grid-cols-2">
        <div className="min-w-0">
          <dt className="text-muted-foreground">Produtos</dt>
          <dd className="break-words text-foreground">{demandLabel(stop)}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">Previsão</dt>
          <dd className={cn('text-foreground', stop.late && 'text-[#ffb37a]')}>
            {stop.scheduled_at ? formatDateTime(stop.scheduled_at) : 'Sem horário previsto'}
            {stop.late ? ` · ${formatDelaySafe(stop.delay_minutes)}` : ''}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">Prioridade</dt>
          <dd className="text-foreground">{priorityLabel(stop.priority || 'NORMAL')}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">Coordenadas</dt>
          <dd className="text-foreground">
            {stop.has_coordinates ? (
              <span className="inline-flex items-center gap-1">
                <MapPin className="h-3 w-3" aria-hidden="true" />
                {stop.latitude?.toFixed(5)}, {stop.longitude?.toFixed(5)}
              </span>
            ) : (
              'Sem coordenadas'
            )}
          </dd>
        </div>
      </dl>

      {stop.notes ? (
        <p className="mt-2 rounded-md bg-secondary/60 px-2 py-1 text-xs text-secondary-foreground">
          Obs.: {stop.notes}
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="mt-2 text-xs font-medium text-destructive">
          {error}
        </p>
      ) : null}

      <div className="mt-3 flex flex-wrap gap-2">
        {!isTerminal ? (
          <Button
            type="button"
            variant="outline"
            className="h-11 min-h-11"
            onClick={() => setEditing((prev) => !prev)}
            aria-expanded={editing}
          >
            <Pencil className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {editing ? 'Fechando edição' : 'Editar viagem'}
          </Button>
        ) : null}
        {['ASSIGNED', 'DISPATCHED', 'RESCHEDULED'].includes(stop.status) ? (
          <Button
            type="button"
            className="h-11 min-h-11"
            disabled={updateStatus.isPending}
            onClick={() => advance('EN_ROUTE')}
          >
            <Route className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Iniciar rota
          </Button>
        ) : null}
        {stop.status === 'EN_ROUTE' ? (
          <Button
            type="button"
            className="h-11 min-h-11"
            disabled={updateStatus.isPending}
            onClick={() => advance('ARRIVED')}
          >
            <MapPin className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Chegou ao cliente
          </Button>
        ) : null}
        {stop.status === 'ARRIVED' ? (
          <Button
            type="button"
            className="h-11 min-h-11"
            disabled={updateStatus.isPending}
            onClick={() => advance('DELIVERED')}
          >
            <CheckCircle2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Confirmar entrega
          </Button>
        ) : null}
        {!isTerminal ? (
          <Button
            type="button"
            variant="outline"
            className="h-11 min-h-11"
            disabled={updateStatus.isPending}
            onClick={() => advance('CANCELLED')}
          >
            <X className="mr-1.5 h-4 w-4" aria-hidden="true" />
            Cancelar
          </Button>
        ) : null}
      </div>

      {editing && !isTerminal ? <StopEditor stop={stop} onClose={() => setEditing(false)} /> : null}
    </li>
  )
}

function TripDetail({ trip }: { trip: DispatchTrip }) {
  return (
    <Card className="min-w-0">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <CardTitle className="text-base">{trip.driver_name}</CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              {trip.status === 'EM_ROTA' ? 'Viagem em rota' : 'Viagem encerrada hoje'} · {trip.stop_count} parada(s) ·{' '}
              {trip.completed_stops} entregue(s) · {trip.failed_stops} falha(s)
              {trip.late_stops > 0 ? ` · ${trip.late_stops} em atraso` : ''}
            </p>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Início: {trip.started_at ? formatDateTime(trip.started_at) : '—'} · Última atualização:{' '}
              {trip.last_updated_at ? formatDateTime(trip.last_updated_at) : '—'}
            </p>
          </div>
          <Badge variant={trip.state === 'ACTIVE' ? 'warning' : 'secondary'}>
            {trip.state === 'ACTIVE' ? 'Ativa' : 'Encerrada'}
          </Badge>
        </div>
      </CardHeader>
      <CardContent>
        {trip.stops.length === 0 ? (
          <EmptyState icon={Package} title="Viagem sem paradas" description="Nenhuma parada registrada para esta viagem." className="py-8" />
        ) : (
          <ol className="space-y-3">
            {trip.stops.map((stop) => (
              <StopCard key={`${stop.id}-${stop.version}`} stop={stop} />
            ))}
          </ol>
        )}
      </CardContent>
    </Card>
  )
}

export function TripsTab({ selectedDriverId, onSelectDriver }: TripsTabProps) {
  const { data, isLoading, error, refetch } = useDispatchTrips()
  const [selectedTripId, setSelectedTripId] = useState('')

  const trips = useMemo(() => {
    const all = data?.trips ?? []
    return selectedDriverId ? all.filter((t) => t.driver_id === selectedDriverId) : all
  }, [data, selectedDriverId])

  const selectedTrip = trips.find((t) => t.id === selectedTripId) ?? trips[0] ?? null

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error) {
    if (isForbidden(error)) {
      return (
        <PermissionDenied description="Seu usuário não tem acesso às viagens do dia." />
      )
    }
    return (
      <ErrorState
        error={error}
        message="Não foi possível carregar as viagens do dia."
        onRetry={() => void refetch()}
      />
    )
  }

  return (
    <div className="space-y-4">
      {selectedDriverId ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 py-2 text-sm">
          <span className="text-muted-foreground">Mostrando viagens do entregador selecionado no mapa.</span>
          <Button type="button" variant="outline" className="h-11 min-h-11" onClick={() => onSelectDriver('')}>
            Ver todos os entregadores
          </Button>
        </div>
      ) : null}

      {trips.length === 0 ? (
        <EmptyState
          icon={Clock}
          title="Nenhuma viagem hoje"
          description="Assim que uma entrega for atribuída a um entregador, a viagem aparece aqui com as paradas em ordem."
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
          <div className="min-w-0 space-y-2">
            <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Viagens do dia · {new Date(`${data?.date ?? ''}T12:00:00`).toLocaleDateString('pt-BR')}
            </p>
            <ul className="space-y-2" role="listbox" aria-label="Viagens do dia">
              {trips.map((trip) => {
                const active = selectedTrip?.id === trip.id
                return (
                  <li key={trip.id}>
                    <button
                      type="button"
                      role="option"
                      aria-selected={active}
                      onClick={() => setSelectedTripId(trip.id)}
                      className={cn(
                        'w-full rounded-lg border px-3 py-3 text-left transition-colors min-h-11',
                        active ? 'border-primary bg-primary/10' : 'border-border bg-card hover:bg-accent'
                      )}
                    >
                      <p className="flex items-center justify-between gap-2 text-sm font-medium text-foreground">
                        <span className="truncate">{trip.driver_name}</span>
                        <span className="shrink-0 text-xs font-normal text-muted-foreground">
                          {trip.completed_stops}/{trip.stop_count}
                        </span>
                      </p>
                      <p className="mt-1 text-xs text-muted-foreground">
                        {trip.status === 'EM_ROTA' ? 'Em rota' : 'Encerrada hoje'}
                        {trip.late_stops > 0 ? ` · ${trip.late_stops} em atraso` : ''}
                      </p>
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
          <div className="min-w-0">
            {selectedTrip ? (
              <TripDetail key={selectedTrip.id} trip={selectedTrip} />
            ) : (
              <EmptyState icon={Route} title="Selecione uma viagem" description="Escolha uma viagem na lista para ver as paradas." />
            )}
          </div>
        </div>
      )}
    </div>
  )
}
