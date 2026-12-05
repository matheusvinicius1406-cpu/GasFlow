import { Banner, BooleanPill, Card, KeyValue, SectionHeader, StatusBadge, UnavailableState } from '../components/ui'
import { readyOf, reasonOf } from '../lib/overview'
import type { OverviewState } from '../lib/types'

function formatTime(value?: string | null): string {
  return value ? new Date(value).toLocaleString('pt-BR') : '—'
}

export function NetworkPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  const network = ready?.network

  return (
    <div className="grid">
      <SectionHeader
        title="Rede e acesso remoto"
        description="Zrok, Cloudflare, Caddy e LAN reportados pela visão consolidada do servidor."
      />

      <Card title="Zrok" subtitle="Acesso externo persistente. Fonte: probe do host (gasflow-network-status).">
        {network?.zrok ? (
          <KeyValue
            items={[
              { term: 'Estado', value: <StatusBadge state={network.zrok.status} /> },
              { term: 'Agente', value: <StatusBadge state={network.zrok.agent} /> },
              {
                term: 'Compartilhamento',
                value: network.zrok.share_active ? (
                  <BooleanPill ok okLabel="Ativo" badLabel="Inativo" />
                ) : (
                  <StatusBadge state="unknown" label="Inativo" />
                ),
              },
              { term: 'Nome', value: network.zrok.share_name ?? '—', mono: true },
              { term: 'Endereço público', value: network.zrok.public_url ?? '—', mono: true },
              { term: 'HTTP público', value: network.zrok.public_http ?? '—', mono: true },
              { term: 'TLS', value: network.zrok.tls ?? 'unknown', mono: true },
              {
                term: 'Latência',
                value: network.zrok.latency_ms != null ? `${network.zrok.latency_ms} ms` : '—',
                mono: true,
              },
              { term: 'Última verificação', value: formatTime(network.zrok.last_check_at), mono: true },
              { term: 'Diagnóstico', value: network.zrok.reason ?? '—' },
            ]}
          />
        ) : (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou dados do Zrok.'} />
        )}
      </Card>

      <Card title="Cloudflare" subtitle="Conector preservado como caminho alternativo.">
        {network?.cloudflare ? (
          <KeyValue
            items={[
              { term: 'Estado', value: <StatusBadge state={network.cloudflare.status} /> },
              { term: 'Conector', value: <StatusBadge state={network.cloudflare.connector} /> },
              { term: 'Diagnóstico', value: network.cloudflare.reason ?? '—' },
            ]}
          />
        ) : (
          <UnavailableState reason="O servidor não reportou dados do Cloudflare." />
        )}
      </Card>

      <Card title="Caddy e LAN" subtitle="Borda interna e endereço local.">
        {network ? (
          <KeyValue
            items={[
              { term: 'Rede local', value: network.local_ok === true ? <BooleanPill ok okLabel="OK" badLabel="Falha" /> : <StatusBadge state="unknown" label="Não verificado" /> },
              { term: 'Caddy', value: <StatusBadge state={network.caddy?.status ?? 'unknown'} /> },
              { term: 'HTTP Caddy', value: network.caddy?.http_code ?? '—', mono: true },
              { term: 'Latência Caddy', value: network.caddy?.latency_ms != null ? `${network.caddy.latency_ms} ms` : '—', mono: true },
              { term: 'Verificado em', value: formatTime(network.caddy?.checked_at), mono: true },
              { term: 'Endereço LAN', value: network.lan?.address ?? '—', mono: true },
              { term: 'HTTPS LAN', value: network.lan?.https ?? 'unknown', mono: true },
              { term: 'Diagnóstico', value: network.caddy?.reason ?? network.local_reason ?? '—' },
            ]}
          />
        ) : (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou dados de rede.'} />
        )}
      </Card>

      <Banner tone="warning" title="Acesso externo ao console">
        O painel administrativo não é publicado pelas URLs públicas. A entrada do túnel bloqueia /admin e /api/admin na
        borda e o backend continua exigindo autenticação.
      </Banner>
    </div>
  )
}
