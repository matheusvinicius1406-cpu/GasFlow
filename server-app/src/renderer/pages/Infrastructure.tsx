import {
  Banner,
  Card,
  type Column,
  DataTable,
  EmptyState,
  KeyValue,
  ProgressBar,
  SectionHeader,
  StatusBadge,
} from '../components/ui'
import { ServiceStatusList, serviceRowsFromDiagnostics } from '../components/ServiceStatusList'
import {
  formatUptime as formatUptimeValue,
  type DiagnosticsState,
  type TlsView,
} from '../lib/diagnostics'
import { failureLabel, failureSentence } from '../lib/dashboardState'
import { readyOf, reasonOf } from '../lib/overview'
import { resourceRows } from '../lib/overviewResult'
import type { OverviewState, ServiceStatus } from '../lib/types'

function formatUptime(seconds: number | null | undefined): string {
  return formatUptimeValue(seconds) ?? '—'
}

function formatDateTime(value: Date | null | undefined): string {
  if (!value) return '—'
  return value.toLocaleString('pt-BR')
}

function tlsStatusBadge(tls: TlsView) {
  if (tls.status === 'valid') return <StatusBadge state="healthy" label="Válido" />
  if (tls.status === 'not_applicable') {
    return <StatusBadge state="unknown" label="Não aplicável (HTTP loopback)" showDot={false} />
  }
  return <StatusBadge state="down" label="Inválido / não confiável" />
}

function caSourceLabel(source: TlsView['caSource']): string {
  if (source === 'environment') return 'CA interna via GASFLOW_SERVER_CA_PATH (somada às raízes)'
  if (source === 'none') return 'Raízes do sistema/Node (sem CA interna configurada)'
  return 'Origem da CA não informada'
}

function validityLabel(tls: TlsView): string {
  const cert = tls.certificate
  if (!tls.applicable) return '—'
  if (!cert || !cert.validTo) return '—'
  const until = cert.validTo.toLocaleDateString('pt-BR')
  if (cert.daysRemaining === null) return `até ${until}`
  if (cert.daysRemaining < 0) return `expirado em ${until}`
  return `até ${until} (${cert.daysRemaining} dias restantes)`
}

function TlsCard({
  diagnostics,
  latencyMs,
}: {
  diagnostics: DiagnosticsState
  latencyMs: number | null
}) {
  const diag = diagnostics.kind === 'ready' ? diagnostics.data : null
  const tls = diag?.tls ?? null
  return (
    <Card
      title="TLS e conexão"
      subtitle="Sondagem direta do processo principal: URL, origem, timestamp, validade, latência e validação do certificado."
    >
      {!tls ? (
        <Banner tone="neutral" title="Diagnóstico TLS indisponível">
          A ponte atual não retornou os metadados TLS desta conexão. A validação estrita continua ativa
          no processo principal.
        </Banner>
      ) : (
        <div className="stack">
          <KeyValue
            items={[
              {
                term: 'URL',
                value: <span className="mono">{tls.url ?? '—'}</span>,
              },
              {
                term: 'Origem',
                value: 'Sondagem TLS direta do processo principal',
              },
              {
                term: 'Medido em',
                value: formatDateTime(tls.checkedAt ?? diag?.checkedAt),
              },
              {
                term: 'Latência (readiness)',
                value: latencyMs !== null ? `${latencyMs} ms` : 'Sem medição',
              },
              {
                term: 'TLS',
                value: (
                  <span className="row">
                    {tlsStatusBadge(tls)}
                    {tls.protocol ? <span className="mono">{tls.protocol}</span> : null}
                    {tls.cipher ? <span className="muted">{tls.cipher}</span> : null}
                  </span>
                ),
              },
              {
                term: 'Validade do certificado',
                value: validityLabel(tls),
              },
              {
                term: 'Subject',
                value: <span className="mono">{tls.certificate?.subject ?? '—'}</span>,
              },
              {
                term: 'Issuer',
                value: <span className="mono">{tls.certificate?.issuer ?? '—'}</span>,
              },
              {
                term: 'SAN',
                value: (
                  <span className="mono">
                    {tls.certificate && tls.certificate.san.length > 0
                      ? tls.certificate.san.join(', ')
                      : '—'}
                  </span>
                ),
              },
              {
                term: 'Confiança da CA',
                value: caSourceLabel(tls.caSource),
              },
            ]}
          />
          {tls.failure ? (
            <Banner tone={tls.applicable ? 'danger' : 'neutral'} title="Resultado do TLS">
              {tls.failure}
            </Banner>
          ) : null}
        </div>
      )}
    </Card>
  )
}

export function InfrastructurePage({
  overview,
  diagnostics,
}: {
  overview: OverviewState
  diagnostics: DiagnosticsState
}) {
  const ready = readyOf(overview)
  const services = ready?.services ?? []
  const diag = diagnostics.kind === 'ready' ? diagnostics.data : null
  const directRows = serviceRowsFromDiagnostics(diag)

  const columns: Array<Column<ServiceStatus>> = [
    {
      key: 'name',
      header: 'Serviço',
      render: (service) => <span className="cell-strong">{service.name}</span>,
    },
    {
      key: 'status',
      header: 'Estado',
      render: (service) => <StatusBadge state={service.status} />,
    },
    {
      key: 'health',
      header: 'Healthcheck',
      mono: true,
      render: (service) => service.health ?? '—',
    },
    {
      key: 'uptime',
      header: 'Uptime',
      mono: true,
      render: (service) => formatUptime(service.uptime_seconds),
    },
    {
      key: 'error',
      header: 'Último erro',
      render: (service) => <span className="cell-muted">{service.last_error ?? '—'}</span>,
    },
  ]

  return (
    <div className="grid">
      <SectionHeader
        title="Infraestrutura"
        description="Sondagem direta de saúde agora; recursos e containers quando a visão consolidada estiver disponível."
      />

      <Card
        title="Sondagem direta"
        subtitle="Lido agora de GET /health e dos checks de GET /ready — independe da visão consolidada."
        actions={diag ? <span className="muted">{directRows.length}</span> : undefined}
      >
        {directRows.length > 0 ? (
          <ServiceStatusList rows={directRows} />
        ) : (
          <Banner
            tone={diagnostics.kind === 'error' ? 'danger' : 'neutral'}
            title={diagnostics.kind === 'error' ? failureLabel(diagnostics.failure) : 'Aguardando sondagem'}
          >
            {diagnostics.kind === 'error'
              ? failureSentence(diagnostics.failure)
              : diagnostics.kind === 'loading'
                ? 'A primeira leitura de /health e /ready ainda não foi concluída.'
                : 'O servidor respondeu sem reportar serviços na sondagem direta.'}
          </Banner>
        )}
      </Card>

      <TlsCard diagnostics={diagnostics} latencyMs={diag?.latencyMs ?? null} />

      {ready ? (
        <>
          <Card
            title="Utilização (WSL2)"
            subtitle="Medido pelo node-exporter no WSL2 do Home Server — não é o hardware Windows. Cada linha mostra origem e horário da medição."
          >
            <div className="grid grid-3">
              {resourceRows(ready).map((row) => (
                <ProgressBar
                  key={row.id}
                  label={row.label}
                  value={row.percent}
                  valueLabel={row.value}
                  hint={row.reason ?? row.origin}
                />
              ))}
            </div>
            {ready.containers && !ready.containers.available ? (
              <p className="faint" style={{ marginTop: 'var(--space-3)' }}>
                Containers: {ready.containers.reason}
              </p>
            ) : null}
          </Card>

          <Card
            title="Containers e serviços"
            subtitle="Estado reportado pelo servidor para cada serviço monitorado."
            actions={<span className="muted">{services.length}</span>}
          >
            <DataTable
              columns={columns}
              rows={services}
              rowKey={(service) => service.id}
              empty={
                <EmptyState
                  title="Nenhum serviço reportado"
                  description="O servidor respondeu à visão consolidada sem listar serviços nesta consulta."
                />
              }
            />
          </Card>
        </>
      ) : (
        <Card
          title="Recursos e containers"
          subtitle="Percentuais de CPU, memória e armazenamento e a lista de containers."
        >
          <Banner
            tone={overview.kind === 'error' ? 'danger' : 'warning'}
            title={overview.kind === 'error' ? 'Falha de comunicação' : 'Visão consolidada indisponível'}
          >
            {reasonOf(overview)}
          </Banner>
          <p className="faint" style={{ marginTop: 'var(--space-3)' }}>
            Esses indicadores dependem de <span className="mono">GET /api/admin/server/overview</span>. Até o endpoint
            existir, nenhum percentual é estimado — a sondagem direta acima cobre o que o servidor realmente expõe.
          </p>
        </Card>
      )}
    </div>
  )
}
