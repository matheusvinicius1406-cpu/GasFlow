import { useId } from 'react'
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from 'react'
import { AlertTriangle, EyeOff, Inbox, Info, Search } from 'lucide-react'
import type { HealthState } from '../lib/types'

/* ------------------------------------------------------------------ Base */

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ')
}

export const HEALTH_LABEL: Record<HealthState, string> = {
  healthy: 'Operacional',
  degraded: 'Degradado',
  down: 'Fora do ar',
  unknown: 'Desconhecido',
}

const HEALTH_TONE: Record<HealthState, string> = {
  healthy: 'badge--healthy',
  degraded: 'badge--warning',
  down: 'badge--error',
  unknown: 'badge--unknown',
}

/* -------------------------------------------------------------- Superfícies */

export interface CardProps {
  title?: ReactNode
  subtitle?: ReactNode
  icon?: ReactNode
  actions?: ReactNode
  footer?: ReactNode
  children: ReactNode
  /** Remove o padding do corpo (uso com tabelas). */
  flush?: boolean
  glass?: boolean
  className?: string
}

export function Card({
  title,
  subtitle,
  icon,
  actions,
  footer,
  children,
  flush = false,
  glass = false,
  className,
}: CardProps) {
  const hasHead = title !== undefined || actions !== undefined
  return (
    <section className={cx('card', glass && 'card--glass', className)}>
      {hasHead ? (
        <header className="card-head">
          <div className="card-head-text">
            {title !== undefined ? (
              <h2 className="card-title">
                {icon}
                {title}
              </h2>
            ) : null}
            {subtitle !== undefined ? <p className="card-subtitle">{subtitle}</p> : null}
          </div>
          {actions !== undefined ? <div className="card-actions">{actions}</div> : null}
        </header>
      ) : null}
      <div className={cx('card-body', flush && 'card-body--flush')}>{children}</div>
      {footer !== undefined ? <footer className="card-foot">{footer}</footer> : null}
    </section>
  )
}

export function GlassPanel(props: Omit<CardProps, 'glass'>) {
  return <Card {...props} glass />
}

export function SectionHeader({
  title,
  description,
  actions,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="section-header">
      <div className="section-header-text">
        <h2 className="section-title">{title}</h2>
        {description !== undefined ? <p className="section-desc">{description}</p> : null}
      </div>
      {actions !== undefined ? <div className="section-actions">{actions}</div> : null}
    </div>
  )
}

export function PageHeader({
  eyebrow,
  title,
  description,
  meta,
  actions,
}: {
  eyebrow?: ReactNode
  title: ReactNode
  description?: ReactNode
  meta?: ReactNode
  actions?: ReactNode
}) {
  return (
    <header className="page-header">
      <div className="page-header-text">
        {eyebrow !== undefined ? <span className="page-eyebrow">{eyebrow}</span> : null}
        <h1 className="page-title">{title}</h1>
        {description !== undefined ? <p className="page-subtitle">{description}</p> : null}
        {meta !== undefined ? <div className="page-meta">{meta}</div> : null}
      </div>
      {actions !== undefined ? <div className="page-actions">{actions}</div> : null}
    </header>
  )
}

/* -------------------------------------------------------------- Indicadores */

export function StatusBadge({
  state,
  label,
  showDot = true,
  className,
}: {
  state: HealthState
  label?: ReactNode
  showDot?: boolean
  className?: string
}) {
  return (
    <span className={cx('badge', HEALTH_TONE[state], className)} role="status">
      {showDot ? <span className="badge-dot" aria-hidden="true" /> : null}
      {label ?? HEALTH_LABEL[state]}
    </span>
  )
}

export function BooleanPill({
  ok,
  okLabel,
  badLabel,
  className,
}: {
  ok: boolean
  okLabel: ReactNode
  badLabel: ReactNode
  className?: string
}) {
  return (
    <span className={cx('badge', ok ? 'badge--healthy' : 'badge--error', className)} role="status">
      <span className="badge-dot" aria-hidden="true" />
      {ok ? okLabel : badLabel}
    </span>
  )
}

export type KpiTone = 'accent' | 'success' | 'warning' | 'error' | 'unknown'

export function KpiCard({
  label,
  value,
  hint,
  icon,
  tone,
}: {
  label: ReactNode
  value: ReactNode
  hint?: ReactNode
  icon?: ReactNode
  tone?: KpiTone
}) {
  return (
    <div className="kpi">
      <div className="kpi-top">
        <span className="kpi-label">{label}</span>
        {icon !== undefined ? (
          <span className={cx('kpi-icon', tone !== undefined && `kpi-icon--${tone}`)}>{icon}</span>
        ) : null}
      </div>
      <div className="kpi-value">{value}</div>
      {hint !== undefined ? <div className="kpi-hint">{hint}</div> : null}
    </div>
  )
}

export type ProgressTone = 'accent' | 'success' | 'warning' | 'error' | 'unknown'

export function ProgressBar({
  label,
  value,
  max = 100,
  tone,
  valueLabel,
  hint,
}: {
  label: ReactNode
  value: number | null | undefined
  max?: number
  tone?: ProgressTone
  valueLabel?: ReactNode
  hint?: ReactNode
}) {
  const known = value !== null && value !== undefined && !Number.isNaN(value)
  const pct = known ? Math.max(0, Math.min(100, (value / max) * 100)) : 0
  const resolvedTone: ProgressTone =
    tone ?? (known ? (pct >= 90 ? 'error' : pct >= 75 ? 'warning' : 'accent') : 'unknown')

  return (
    <div className="progress">
      <div className="progress-head">
        <span className="progress-label">{label}</span>
        <span className="progress-value">{known ? (valueLabel ?? `${Math.round(value)}%`) : 'Sem medição'}</span>
      </div>
      <div
        className="progress-track"
        role="progressbar"
        aria-label={typeof label === 'string' ? label : undefined}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={known ? Math.round(pct) : undefined}
      >
        <div className={cx('progress-fill', `progress-fill--${resolvedTone}`)} style={{ width: `${known ? pct : 0}%` }} />
      </div>
      {hint !== undefined ? <div className="progress-hint">{hint}</div> : null}
    </div>
  )
}

/** Métrica percentual do servidor. Sem valor → estado vazio explícito. */
export function Metric({ label, value }: { label: string; value: number | null | undefined }) {
  return <ProgressBar label={label} value={value} />
}

/**
 * Série temporal compacta (SVG puro, sem dependência).
 *
 * Só deve ser renderizada com pelo menos dois valores REAIS medidos: o
 * chamador é responsável pelo estado vazio. Não inventa eixo, legenda ou
 * tendência — desenha exatamente a amostra recebida.
 *
 * A escala parte de zero: com poucas amostras, uma escala mínima→máxima
 * transformaria ruído de milissegundos em uma queda dramática e falsa.
 */
export function Sparkline({
  values,
  height = 88,
  label,
  summary,
}: {
  values: number[]
  height?: number
  label: string
  summary?: string
}) {
  const gradientId = useId().replace(/:/g, '')
  const width = 600
  const pad = 6
  const min = 0
  const max = Math.max(...values, 1)
  // 15% de folga no topo para o traço não encostar na borda.
  const span = max * 1.15
  const step = values.length > 1 ? (width - pad * 2) / (values.length - 1) : 0

  const points = values.map((value, index) => {
    const x = pad + index * step
    const y = pad + (1 - (value - min) / span) * (height - pad * 2)
    return `${x.toFixed(2)},${y.toFixed(2)}`
  })
  const last = points[points.length - 1].split(',')
  const line = `M${points.join(' L')}`
  const area = `${line} L${(pad + (values.length - 1) * step).toFixed(2)},${height - pad} L${pad},${height - pad} Z`

  return (
    <svg
      className="sparkline"
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="none"
      role="img"
      aria-label={summary ?? label}
    >
      <defs>
        <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="var(--chart-area-opacity)" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <line
        x1={pad}
        y1={height - pad}
        x2={width - pad}
        y2={height - pad}
        stroke="var(--chart-grid)"
        strokeWidth="1"
        vectorEffect="non-scaling-stroke"
      />
      <path d={area} fill={`url(#${gradientId})`} />
      <path
        d={line}
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        vectorEffect="non-scaling-stroke"
      />
      <circle cx={last[0]} cy={last[1]} r="3" fill="var(--accent-bright)" />
    </svg>
  )
}

/**
 * Estatística rotulada usada em faixas de resumo.
 * Valor ausente é exibido como “—”, nunca como zero.
 */
export function Stat({
  label,
  value,
  hint,
  tone = 'default',
}: {
  label: ReactNode
  value: ReactNode
  hint?: ReactNode
  tone?: 'default' | 'success' | 'warning' | 'danger'
}) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className={cx('stat-value', tone !== 'default' && `stat-value--${tone}`)}>{value}</span>
      {hint !== undefined ? <span className="stat-hint">{hint}</span> : null}
    </div>
  )
}

/* ---------------------------------------------------------------- Controles */

export type ButtonVariant = 'default' | 'primary' | 'ghost' | 'danger'

export function Button({
  variant = 'default',
  size,
  block,
  icon,
  className,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant
  size?: 'sm'
  block?: boolean
  icon?: ReactNode
}) {
  return (
    <button
      type="button"
      className={cx(
        'btn',
        variant !== 'default' && `btn--${variant}`,
        size === 'sm' && 'btn--sm',
        block && 'btn--block',
        className,
      )}
      {...rest}
    >
      {icon}
      {children}
    </button>
  )
}

export function IconButton({
  label,
  size,
  className,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; size?: 'sm' }) {
  return (
    <button
      type="button"
      className={cx('icon-btn', size === 'sm' && 'icon-btn--sm', className)}
      aria-label={label}
      title={label}
      {...rest}
    >
      {children}
    </button>
  )
}

export function Field({
  label,
  hint,
  error,
  htmlFor,
  children,
}: {
  label?: ReactNode
  hint?: ReactNode
  error?: ReactNode
  htmlFor?: string
  children: ReactNode
}) {
  return (
    <div className={cx('field', error !== undefined && 'field--error')}>
      {label !== undefined ? (
        <label className="field-label" htmlFor={htmlFor}>
          {label}
        </label>
      ) : null}
      {children}
      {error !== undefined ? (
        <span className="field-error">{error}</span>
      ) : hint !== undefined ? (
        <span className="field-hint">{hint}</span>
      ) : null}
    </div>
  )
}

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cx('input', className)} {...rest} />
}

export function Select({
  inline,
  className,
  children,
  ...rest
}: SelectHTMLAttributes<HTMLSelectElement> & { inline?: boolean }) {
  return (
    <select className={cx('select', inline && 'select--inline', className)} {...rest}>
      {children}
    </select>
  )
}

export interface SegmentOption {
  value: string
  label: ReactNode
}

export function SegmentedControl({
  options,
  value,
  onChange,
  label,
}: {
  options: SegmentOption[]
  value: string
  onChange: (value: string) => void
  label?: string
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className={cx('segmented-item', option.value === value && 'is-active')}
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}

export function SearchInput({
  value,
  onChange,
  placeholder = 'Buscar',
  className,
}: {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  className?: string
}) {
  return (
    <div className={cx('input-wrap', 'search', className)}>
      <Search size={14} aria-hidden="true" />
      <input
        className="input"
        type="search"
        value={value}
        placeholder={placeholder}
        aria-label={placeholder}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  )
}

/* ------------------------------------------------------------------ Estados */

export function EmptyState({
  title = 'Nada para exibir',
  description,
  icon,
  action,
}: {
  title?: ReactNode
  description?: ReactNode
  icon?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="state">
      <span className="state-icon">{icon ?? <Inbox size={16} />}</span>
      <div className="state-title">{title}</div>
      {description !== undefined ? <div className="state-text">{description}</div> : null}
      {action !== undefined ? <div className="state-actions">{action}</div> : null}
    </div>
  )
}

export function ErrorState({
  title = 'Falha ao carregar',
  description,
  action,
}: {
  title?: ReactNode
  description?: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="state state--error" role="alert">
      <span className="state-icon">
        <AlertTriangle size={16} />
      </span>
      <div className="state-title">{title}</div>
      {description !== undefined ? <div className="state-text">{description}</div> : null}
      {action !== undefined ? <div className="state-actions">{action}</div> : null}
    </div>
  )
}

export function UnavailableState({
  title = 'Não disponível',
  reason,
  action,
}: {
  title?: ReactNode
  reason: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="state state--unavailable">
      <span className="state-icon">
        <EyeOff size={16} />
      </span>
      <div className="state-title">{title}</div>
      <div className="state-text">{reason}</div>
      {action !== undefined ? <div className="state-actions">{action}</div> : null}
    </div>
  )
}

export function Skeleton({ lines = 3, block = false }: { lines?: number; block?: boolean }) {
  return (
    <div className="skeleton" aria-hidden="true">
      {block ? <div className="skeleton-block" /> : null}
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className={cx(
            'skeleton-line',
            index === 0 && 'skeleton-line--lg',
            index === lines - 1 && lines > 1 && 'skeleton-line--sm',
          )}
        />
      ))}
    </div>
  )
}

export type BannerTone = 'info' | 'success' | 'warning' | 'danger' | 'neutral'

export function Banner({
  tone = 'info',
  title,
  children,
  icon,
}: {
  tone?: BannerTone
  title?: ReactNode
  children?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div
      className={cx('banner', tone !== 'neutral' && `banner--${tone}`)}
      role={tone === 'danger' ? 'alert' : 'status'}
    >
      <span className="banner-icon">
        {icon ?? (tone === 'danger' || tone === 'warning' ? <AlertTriangle size={15} /> : <Info size={15} />)}
      </span>
      <div className="banner-body">
        {title !== undefined ? <div className="banner-title">{title}</div> : null}
        {children !== undefined ? <div className="banner-body-text">{children}</div> : null}
      </div>
    </div>
  )
}

/* -------------------------------------------------------------- Informação */

export interface KeyValueItem {
  term: ReactNode
  value: ReactNode
  mono?: boolean
}

export function KeyValue({ items, className }: { items: KeyValueItem[]; className?: string }) {
  return (
    <dl className={cx('kv', className)}>
      {items.map((item, index) => (
        <div className="kv-row" key={index}>
          <dt className="kv-term">{item.term}</dt>
          <dd className={cx('kv-desc', item.mono && 'kv-desc--mono')}>{item.value}</dd>
        </div>
      ))}
    </dl>
  )
}

export interface TimelineItem {
  id: string
  title: ReactNode
  time?: ReactNode
  description?: ReactNode
  tone?: 'success' | 'warning' | 'error' | 'neutral'
  meta?: Array<{ label: ReactNode; value: ReactNode }>
}

export function Timeline({ items }: { items: TimelineItem[] }) {
  return (
    <div className="timeline">
      {items.map((item) => (
        <div className="timeline-item" key={item.id}>
          <span
            className={cx(
              'timeline-marker',
              item.tone !== undefined && item.tone !== 'neutral' && `timeline-marker--${item.tone}`,
            )}
          />
          <div className="timeline-body">
            <div className="timeline-head">
              <span className="timeline-title">{item.title}</span>
              {item.time !== undefined ? <span className="timeline-time">{item.time}</span> : null}
            </div>
            {item.description !== undefined ? <div className="timeline-text">{item.description}</div> : null}
            {item.meta !== undefined && item.meta.length > 0 ? (
              <div className="timeline-meta">
                {item.meta.map((entry, index) => (
                  <span className="timeline-meta-item" key={index}>
                    <strong>{entry.label}:</strong> {entry.value}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      ))}
    </div>
  )
}

export interface Column<T> {
  key: string
  header: ReactNode
  render: (row: T) => ReactNode
  mono?: boolean
  align?: 'right'
}

export function DataTable<T>({
  columns,
  rows,
  rowKey,
  empty,
}: {
  columns: Array<Column<T>>
  rows: T[]
  rowKey: (row: T) => string
  empty?: ReactNode
}) {
  if (rows.length === 0) {
    return <>{empty ?? <EmptyState title="Nenhum registro" />}</>
  }

  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} className={cx(column.align === 'right' && 'cell-right')}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((column) => (
                <td
                  key={column.key}
                  className={cx(column.mono && 'cell-mono', column.align === 'right' && 'cell-right')}
                >
                  {column.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
