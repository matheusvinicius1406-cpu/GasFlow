import { useEffect, useMemo, useState } from 'react'
import {
  Banner,
  Card,
  cx,
  EmptyState,
  SearchInput,
  SectionHeader,
  SegmentedControl,
  Select,
  UnavailableState,
} from '../components/ui'
import { bridge, type AuditEntry } from '../lib/bridge'
import { readyOf, reasonOf } from '../lib/overview'
import type { LogLine, OverviewState } from '../lib/types'

const LEVEL_LABEL: Record<LogLine['level'], string> = {
  debug: 'debug',
  info: 'info',
  warning: 'aviso',
  error: 'erro',
}

function AuditTrailCard() {
  const [entries, setEntries] = useState<AuditEntry[] | null>(null)
  const [available, setAvailable] = useState(true)

  useEffect(() => {
    const api = bridge()
    if (!api || typeof api.getAuditLog !== 'function') {
      setAvailable(false)
      return
    }
    let active = true
    api
      .getAuditLog(30)
      .then((result) => {
        if (!active) return
        setEntries(Array.isArray(result) ? result : [])
      })
      .catch(() => {
        if (active) setAvailable(false)
      })
    return () => {
      active = false
    }
  }, [])

  return (
    <Card
      title="Auditoria local"
      subtitle="Ações mutáveis do processo principal (login, logout e alteração de endereço), em trilha append-only e sem segredos."
    >
      {!available ? (
        <Banner tone="neutral" title="Trilha local indisponível">
          Disponível apenas no aplicativo desktop com a ponte IPC desta versão.
        </Banner>
      ) : entries === null ? (
        <span className="muted">Carregando trilha local…</span>
      ) : entries.length === 0 ? (
        <EmptyState
          title="Nenhum evento local"
          description="Ainda não há ações mutáveis registradas nesta instalação."
        />
      ) : (
        <div className="log-console">
          {entries.map((entry, index) => (
            <div className="log-row" key={`${entry.timestamp}-${index}`}>
              <span className="log-time">
                {new Date(entry.timestamp).toLocaleTimeString('pt-BR')}
              </span>
              <span
                className={cx(
                  'log-level',
                  entry.outcome === 'ok'
                    ? 'log-level--info'
                    : entry.outcome === 'denied'
                      ? 'log-level--warning'
                      : 'log-level--error',
                )}
              >
                {entry.outcome}
              </span>
              <span className="log-service" title={entry.actor}>
                {entry.action}
              </span>
              <span className="log-message">
                {entry.detail || '—'} <span className="muted">({entry.actor})</span>
              </span>
            </div>
          ))}
        </div>
      )}
    </Card>
  )
}

export function LogsPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  const [service, setService] = useState('all')
  const [level, setLevel] = useState('all')
  const [query, setQuery] = useState('')

  const lines = ready?.logs ?? []

  const services = useMemo(() => Array.from(new Set(lines.map((line) => line.service))), [lines])

  const normalizedQuery = query.trim().toLowerCase()
  const filtered = lines.filter((line) => {
    if (service !== 'all' && line.service !== service) return false
    if (level !== 'all' && line.level !== level) return false
    if (normalizedQuery === '') return true
    return (
      line.message.toLowerCase().includes(normalizedQuery) ||
      line.service.toLowerCase().includes(normalizedQuery)
    )
  })

  return (
    <div className="grid">
      <SectionHeader
        title="Logs e diagnóstico"
        description="Eventos retornados pela visão consolidada. A busca e os filtros atuam apenas sobre o que já foi recebido."
      />

      <Card
        title="Eventos"
        subtitle="Mensagens longas quebram linha em vez de serem truncadas."
        actions={
          overview.kind === 'ready' ? (
            <span className="muted">
              {filtered.length} de {lines.length}
            </span>
          ) : undefined
        }
      >
        {overview.kind !== 'ready' ? (
          <UnavailableState reason={reasonOf(overview)} />
        ) : (
          <div className="stack">
            <div className="toolbar">
              <div className="toolbar-group">
                <SearchInput
                  value={query}
                  onChange={setQuery}
                  placeholder="Buscar mensagem ou serviço"
                />
                <Select
                  inline
                  value={service}
                  aria-label="Filtrar por serviço"
                  onChange={(event) => setService(event.target.value)}
                >
                  <option value="all">Todos os serviços</option>
                  {services.map((item) => (
                    <option key={item} value={item}>
                      {item}
                    </option>
                  ))}
                </Select>
                <SegmentedControl
                  label="Filtrar por nível"
                  value={level}
                  onChange={setLevel}
                  options={[
                    { value: 'all', label: 'Todos' },
                    { value: 'error', label: 'Erro' },
                    { value: 'warning', label: 'Aviso' },
                    { value: 'info', label: 'Info' },
                    { value: 'debug', label: 'Debug' },
                  ]}
                />
              </div>
              <span className="toolbar-label">{lines.length} eventos recebidos</span>
            </div>

            {filtered.length === 0 ? (
              <EmptyState
                title={lines.length === 0 ? 'Nenhuma linha de log' : 'Nenhum evento corresponde ao filtro'}
                description={
                  lines.length === 0
                    ? 'O servidor respondeu à visão consolidada sem linhas de log nesta consulta.'
                    : 'Ajuste a busca ou os filtros para ver outros eventos.'
                }
              />
            ) : (
              <div className="log-console">
                {filtered.map((line) => (
                  <div className="log-row" key={line.id}>
                    <span className="log-time">{new Date(line.timestamp).toLocaleTimeString('pt-BR')}</span>
                    <span className={cx('log-level', `log-level--${line.level}`)}>{LEVEL_LABEL[line.level]}</span>
                    <span className="log-service" title={line.service}>
                      {line.service}
                    </span>
                    <span className="log-message">{line.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Card>

      <AuditTrailCard />

      <Banner tone="neutral" title="Dados sensíveis">
        Tokens, senhas e chaves nunca são exibidos nem registrados por este aplicativo. A redação definitiva é
        responsabilidade do servidor que produz os logs.
      </Banner>
    </div>
  )
}
