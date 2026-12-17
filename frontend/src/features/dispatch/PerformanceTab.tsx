import { useMemo, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { BarChart3, Clock, Users } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Badge } from '@/components/ui/Badge'
import { EmptyState } from '@/components/ui/EmptyState'
import { ErrorState } from '@/components/ui/ErrorState'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { PermissionDenied } from '@/components/ui/PermissionDenied'
import { useDispatchPerformance } from '@/lib/api/hooks'
import { cn } from '@/lib/utils'
import {
  driverStatusLabel,
  formatDelta,
  formatMinutes,
  formatNumber,
  formatPercent,
  formatShortDate,
  isForbidden,
} from './format'
import type { PerformanceDay } from './types'

const AXIS_COLOR = '#9ca3af'
const GRID_COLOR = '#2b2d33'

function MetricCard({
  label,
  value,
  hint,
}: {
  label: string
  value: string
  hint?: string
}) {
  return (
    <div className="rounded-lg border border-border bg-card p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-foreground">{value}</p>
      {hint ? <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  )
}

function CompareRow({
  label,
  current,
  previous,
}: {
  label: string
  current: string
  previous: string
}) {
  return (
    <div className="grid grid-cols-[1fr_auto_auto] items-center gap-3 border-t border-border py-2 text-sm first:border-t-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium tabular-nums text-foreground">{current}</span>
      <span className="w-20 text-right text-xs tabular-nums text-muted-foreground">{previous}</span>
    </div>
  )
}

export function PerformanceTab() {
  const { data, isLoading, error, refetch } = useDispatchPerformance(14)
  const [selectedDate, setSelectedDate] = useState('')

  const chartData = useMemo(
    () =>
      (data?.daily ?? []).map((day) => ({
        date: day.date,
        label: `${day.weekday_label} ${formatShortDate(day.date)}`,
        delivered: day.delivered,
        previous: day.previous_week_delivered,
        failed: day.failed,
        late: day.late_delivered,
        partial: day.is_partial,
      })),
    [data]
  )

  const selectedDay: PerformanceDay | null = useMemo(() => {
    const daily = data?.daily ?? []
    if (daily.length === 0) return null
    return daily.find((d) => d.date === selectedDate) ?? daily[daily.length - 1] ?? null
  }, [data, selectedDate])

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error) {
    if (isForbidden(error)) {
      return <PermissionDenied description="Seu usuário não tem acesso ao desempenho da operação." />
    }
    return (
      <ErrorState
        error={error}
        message="Não foi possível carregar o desempenho das entregas."
        onRetry={() => void refetch()}
      />
    )
  }

  if (!data) {
    return (
      <EmptyState
        icon={BarChart3}
        title="Sem dados de desempenho"
        description="Assim que houver entregas concluídas, o comparativo de duas semanas aparece aqui."
      />
    )
  }

  const { totals, team_availability: team } = data
  const hasAnyActivity = chartData.some((d) => d.delivered > 0 || d.previous > 0 || d.failed > 0)

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-4">
        <MetricCard
          label="Entregas em 14 dias"
          value={formatNumber(totals.delivered)}
          hint={`Semana anterior: ${formatNumber(totals.previous_week_delivered)} · ${formatDelta(totals.delta_pct)}`}
        />
        <MetricCard
          label="Taxa de sucesso"
          value={formatPercent(totals.success_rate)}
          hint={`Semana anterior: ${formatPercent(totals.previous_week_success_rate)}`}
        />
        <MetricCard
          label="Entregas no prazo"
          value={formatPercent(totals.on_time_rate)}
          hint={`Semana anterior: ${formatPercent(totals.previous_week_on_time_rate)}`}
        />
        <MetricCard
          label="Atraso médio"
          value={formatMinutes(totals.avg_delay_minutes)}
          hint={`${formatNumber(totals.late_delivered)} entrega(s) atrasada(s) no período`}
        />
      </div>

      <Card className="min-w-0">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <BarChart3 className="h-4 w-4 text-primary" aria-hidden="true" />
              Volume diário · últimos 14 dias
            </CardTitle>
            <span className="text-xs text-muted-foreground">
              {formatShortDate(data.period.from)} a {formatShortDate(data.period.to)}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">
            A barra clara repete o mesmo dia da semana da semana anterior. Selecione um dia abaixo para comparar.
          </p>
        </CardHeader>
        <CardContent className="min-w-0 space-y-4">
          {!hasAnyActivity ? (
            <EmptyState
              icon={BarChart3}
              title="Sem entregas registradas no período"
              description="O gráfico será preenchido quando houver entregas concluídas ou falhas registradas."
              className="py-8"
            />
          ) : (
            <div className="h-64 w-full min-w-0" role="img" aria-label="Gráfico de barras comparando entregas diárias com o mesmo dia da semana anterior">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={GRID_COLOR} vertical={false} />
                  <XAxis dataKey="label" tick={{ fill: AXIS_COLOR, fontSize: 11 }} stroke={GRID_COLOR} interval="preserveStartEnd" />
                  <YAxis allowDecimals={false} tick={{ fill: AXIS_COLOR, fontSize: 11 }} stroke={GRID_COLOR} />
                  <Tooltip
                    contentStyle={{ backgroundColor: '#101114', border: '1px solid #24262b', borderRadius: 8, color: '#f4f4f4' }}
                    labelStyle={{ color: '#f4f4f4' }}
                    formatter={(value, name) => [
                      formatNumber(Number(value)),
                      name === 'delivered' ? 'Entregues' : 'Mesmo dia · semana anterior',
                    ]}
                  />
                  <Legend
                    formatter={(value) => (value === 'delivered' ? 'Entregues' : 'Semana anterior')}
                    wrapperStyle={{ fontSize: 12, color: AXIS_COLOR }}
                  />
                  <Bar dataKey="previous" fill="#4b5563" radius={[3, 3, 0, 0]} maxBarSize={18} />
                  <Bar dataKey="delivered" fill="#ff6b00" radius={[3, 3, 0, 0]} maxBarSize={18} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          <div>
            <p className="mb-1.5 text-xs font-medium text-muted-foreground">Escolher dia para comparar com a semana anterior</p>
            <div className="flex gap-2 overflow-x-auto pb-1" role="group" aria-label="Dias do período">
              {(data.daily ?? []).map((day) => {
                const active = selectedDay?.date === day.date
                return (
                  <button
                    key={day.date}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setSelectedDate(day.date)}
                    className={cn(
                      'flex min-h-11 min-w-[74px] shrink-0 flex-col items-center justify-center rounded-md border px-2 py-1.5 text-xs transition-colors',
                      active ? 'border-primary bg-primary/10 text-foreground' : 'border-border bg-card text-muted-foreground hover:bg-accent'
                    )}
                  >
                    <span className="font-medium">{day.weekday_label} {formatShortDate(day.date)}</span>
                    <span className="tabular-nums">{day.delivered} entregue(s){day.is_partial ? ' · hoje' : ''}</span>
                  </button>
                )
              })}
            </div>
          </div>
        </CardContent>
      </Card>

      {selectedDay ? (
        <Card className="min-w-0">
          <CardHeader className="pb-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <CardTitle className="text-base">
                  {selectedDay.weekday_label}, {formatShortDate(selectedDay.date)}
                  {selectedDay.is_partial ? ' · hoje (parcial)' : ''}
                </CardTitle>
                <p className="mt-1 text-xs text-muted-foreground">
                  Comparado com {selectedDay.previous_week.weekday_label}, {formatShortDate(selectedDay.previous_week.date)} (mesmo dia da semana anterior)
                </p>
              </div>
              <Badge variant={selectedDay.delta_delivered >= 0 ? 'success' : 'warning'}>
                {selectedDay.delta_delivered >= 0 ? '+' : ''}
                {selectedDay.delta_delivered} entrega(s) · {formatDelta(selectedDay.delta_pct)}
              </Badge>
            </div>
          </CardHeader>
          <CardContent>
            <div className="mb-1 grid grid-cols-[1fr_auto_auto] gap-3 text-[11px] uppercase tracking-wide text-muted-foreground">
              <span>Indicador</span>
              <span className="text-right">Dia selecionado</span>
              <span className="w-20 text-right">Semana ant.</span>
            </div>
            <CompareRow label="Entregues" current={formatNumber(selectedDay.delivered)} previous={formatNumber(selectedDay.previous_week.delivered)} />
            <CompareRow label="Falhas" current={formatNumber(selectedDay.failed)} previous={formatNumber(selectedDay.previous_week.failed)} />
            <CompareRow label="Entregues com atraso" current={formatNumber(selectedDay.late_delivered)} previous={formatNumber(selectedDay.previous_week.late_delivered)} />
            <CompareRow label="Taxa de sucesso" current={formatPercent(selectedDay.success_rate)} previous={formatPercent(selectedDay.previous_week.success_rate)} />
            <CompareRow label="No prazo" current={formatPercent(selectedDay.on_time_rate)} previous={formatPercent(selectedDay.previous_week.on_time_rate)} />
            <CompareRow label="Atraso médio" current={formatMinutes(selectedDay.avg_delay_minutes)} previous={formatMinutes(selectedDay.previous_week.avg_delay_minutes)} />
            <CompareRow label="Tempo médio de entrega" current={formatMinutes(selectedDay.avg_delivery_minutes)} previous={formatMinutes(selectedDay.previous_week.avg_delivery_minutes)} />
          </CardContent>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card className="min-w-0">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Clock className="h-4 w-4 text-primary" aria-hidden="true" />
              Hoje vs. mesma data da semana anterior
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <p className="text-xs text-muted-foreground">Hoje ({data.today_vs_last_week.is_partial ? 'parcial' : 'fechado'})</p>
                <p className="mt-0.5 text-2xl font-semibold tabular-nums text-foreground">
                  {formatNumber(data.today_vs_last_week.delivered)}
                </p>
                <p className="text-xs text-muted-foreground">
                  {formatNumber(data.today_vs_last_week.failed)} falha(s) · {formatPercent(data.today_vs_last_week.on_time_rate)} no prazo
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">
                  {formatShortDate(data.today_vs_last_week.previous_week_date)} (semana anterior)
                </p>
                <p className="mt-0.5 text-2xl font-semibold tabular-nums text-muted-foreground">
                  {formatNumber(data.today_vs_last_week.previous_week_delivered)}
                </p>
                <p className="text-xs text-muted-foreground">
                  {formatNumber(data.today_vs_last_week.previous_week.failed)} falha(s) · {formatPercent(data.today_vs_last_week.previous_week.on_time_rate)} no prazo
                </p>
              </div>
            </div>
            <p className="mt-3 text-xs text-muted-foreground">
              Diferença: {data.today_vs_last_week.delta_delivered >= 0 ? '+' : ''}
              {formatNumber(data.today_vs_last_week.delta_delivered)} entrega(s) ({formatDelta(data.today_vs_last_week.delta_pct)})
            </p>
          </CardContent>
        </Card>

        <Card className="min-w-0">
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-base">
              <Users className="h-4 w-4 text-primary" aria-hidden="true" />
              Disponibilidade da equipe
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
              {[
                { label: 'Ativos', value: team.active_drivers },
                { label: 'Disponíveis', value: team.available },
                { label: 'Em rota', value: team.busy },
                { label: 'Pausados', value: team.paused },
                { label: 'Offline', value: team.offline },
              ].map((item) => (
                <div key={item.label} className="rounded-md border border-border bg-background p-2">
                  <p className="text-[11px] text-muted-foreground">{item.label}</p>
                  <p className="mt-0.5 text-lg font-semibold tabular-nums text-foreground">{item.value}</p>
                </div>
              ))}
            </div>
            <p className="mt-2 text-xs text-muted-foreground">{team.note}</p>
          </CardContent>
        </Card>
      </div>

      <Card className="min-w-0">
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Desempenho por entregador · últimos 14 dias</CardTitle>
        </CardHeader>
        <CardContent className="min-w-0">
          {data.drivers.length === 0 ? (
            <EmptyState
              icon={Users}
              title="Sem desempenho por entregador"
              description="Não há entregadores com entregas registradas neste período."
              className="py-8"
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="text-xs uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Entregador</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 pr-3 text-right font-medium">Entregues</th>
                    <th className="py-2 pr-3 text-right font-medium">Falhas</th>
                    <th className="py-2 pr-3 text-right font-medium">No prazo</th>
                    <th className="py-2 pr-3 text-right font-medium">Atraso médio</th>
                    <th className="py-2 text-right font-medium">Tempo médio</th>
                  </tr>
                </thead>
                <tbody>
                  {data.drivers.map((row) => (
                    <tr key={row.driver_id} className="border-t border-border">
                      <td className="py-2 pr-3 font-medium text-foreground">
                        {row.driver_name}
                        {!row.active ? <span className="ml-1 text-xs text-muted-foreground">(inativo)</span> : null}
                      </td>
                      <td className="py-2 pr-3 text-muted-foreground">{driverStatusLabel(row.status)}</td>
                      <td className="py-2 pr-3 text-right tabular-nums text-foreground">{row.delivered}</td>
                      <td className="py-2 pr-3 text-right tabular-nums text-foreground">{row.failed}</td>
                      <td className="py-2 pr-3 text-right tabular-nums text-foreground">{formatPercent(row.on_time_rate)}</td>
                      <td className="py-2 pr-3 text-right tabular-nums text-foreground">{formatMinutes(row.avg_delay_minutes)}</td>
                      <td className="py-2 text-right tabular-nums text-foreground">{formatMinutes(row.avg_minutes)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
