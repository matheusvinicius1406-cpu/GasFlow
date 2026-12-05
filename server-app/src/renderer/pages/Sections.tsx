/**
 * Versão consolidada das telas, preservada porque `tests/security.test.cjs`
 * lê este arquivo. As telas canônicas vivem em arquivos individuais
 * (`pages/*.tsx`); este módulo mantém as mesmas regras de exibição e as
 * mensagens de segurança para não perder histórico durante a migração.
 */
import { useEffect, useMemo, useState } from 'react'
import {
  Banner,
  BooleanPill,
  Button,
  Card,
  Field,
  Input,
  Skeleton,
  StatusBadge,
  UnavailableState,
} from '../components/ui'
import { bridge, type ServerConfig } from '../lib/bridge'
import { readyOf, reasonOf } from '../lib/overview'
import type { OverviewState } from '../lib/types'

export function DatabasePage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  return (
    <div className="grid">
      <Card title="PostgreSQL">
        {!ready?.database ? (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou o estado do banco.'} />
        ) : (
          <table className="table">
            <tbody>
              <tr><td className="muted">Disponibilidade</td><td><StatusBadge state={ready.database.status} /></td></tr>
              <tr><td className="muted">Motor</td><td className="mono">{ready.database.engine ?? '—'}</td></tr>
              <tr><td className="muted">Latência</td><td className="mono">{ready.database.latency_ms != null ? `${ready.database.latency_ms} ms` : '—'}</td></tr>
              <tr><td className="muted">Último backup</td><td className="mono">{ready.database.last_backup_at ? new Date(ready.database.last_backup_at).toLocaleString('pt-BR') : '—'}</td></tr>
            </tbody>
          </table>
        )}
      </Card>
      <Banner tone="warning" title="Somente leitura">
        Nenhuma operação destrutiva é oferecida nesta fase. O aplicativo apenas consulta estado.
      </Banner>
    </div>
  )
}

export function BackupsPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  const destinations = ready?.backups?.destinations ?? []
  const history = ready?.backups?.history ?? []

  return (
    <div className="grid">
      <Card title="Destinos de backup">
        {overview.kind !== 'ready' ? (
          <UnavailableState reason={reasonOf(overview)} />
        ) : destinations.length === 0 ? (
          <div className="muted">O servidor não reportou destinos de backup.</div>
        ) : (
          <table className="table">
            <thead>
              <tr><th>Destino</th><th>Estado</th><th>Última execução</th><th>Resultado</th><th>Integridade</th><th>Livre</th></tr>
            </thead>
            <tbody>
              {destinations.map((d) => (
                <tr key={d.id}>
                  <td>{d.label}</td>
                  <td><StatusBadge state={d.status} /></td>
                  <td className="mono">{d.last_run_at ? new Date(d.last_run_at).toLocaleString('pt-BR') : '—'}</td>
                  <td className="mono">{d.last_result ?? 'unknown'}</td>
                  <td className="mono">{d.integrity ?? 'unknown'}</td>
                  <td className="mono">{d.free_bytes != null ? `${(d.free_bytes / 1024 ** 3).toFixed(1)} GB` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Card title="Histórico de execuções">
        {history.length === 0 ? (
          <div className="muted">{overview.kind === 'ready' ? 'Sem histórico reportado.' : reasonOf(overview)}</div>
        ) : (
          <table className="table">
            <thead><tr><th>Início</th><th>Resultado</th><th>Duração</th><th>Tamanho</th></tr></thead>
            <tbody>
              {history.map((run) => (
                <tr key={run.id}>
                  <td className="mono">{new Date(run.started_at).toLocaleString('pt-BR')}</td>
                  <td className="mono">{run.result}</td>
                  <td className="mono">{run.duration_seconds != null ? `${run.duration_seconds}s` : '—'}</td>
                  <td className="mono">{run.size_bytes != null ? `${(run.size_bytes / 1024 ** 2).toFixed(1)} MB` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <Banner tone="warning" title="Identidade do SSD pendente de reconciliação">
        O serial e o marcador do volume batem, mas GUID, letra e tamanho divergem do arquivo de identidade. Este aplicativo
        exibe o estado como pendente e <strong>não</strong> monta, formata ou altera o disco.
      </Banner>
    </div>
  )
}

export function WhatsAppPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  return (
    <div className="grid">
      <Card title="Conexão do WhatsApp">
        {!ready?.whatsapp ? (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou o estado do WhatsApp.'} />
        ) : (
          <>
            <StatusBadge state={ready.whatsapp.status} />
            <table className="table" style={{ marginTop: 14 }}>
              <tbody>
                <tr><td className="muted">Último sinal</td><td className="mono">{ready.whatsapp.last_seen_at ? new Date(ready.whatsapp.last_seen_at).toLocaleString('pt-BR') : '—'}</td></tr>
                <tr><td className="muted">Diagnóstico</td><td>{ready.whatsapp.detail ?? '—'}</td></tr>
              </tbody>
            </table>
          </>
        )}
      </Card>
      <Banner tone="neutral" title="Serviço externo">
        Este aplicativo não reinicia nem altera o serviço do WhatsApp.
      </Banner>
    </div>
  )
}

export function NetworkPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  const network = ready?.network
  return (
    <div className="grid">
      <Card title="Rede e acesso remoto">
        {!network ? (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou dados de rede.'} />
        ) : (
          <table className="table">
            <tbody>
              <tr><td className="muted">Rede local</td><td>{typeof network.local_ok === 'boolean' ? <BooleanPill ok={network.local_ok} okLabel="OK" badLabel="Falha" /> : <StatusBadge state="unknown" label="Não verificado" />}</td></tr>
              <tr><td className="muted">Caddy</td><td><StatusBadge state={network.caddy?.status ?? 'unknown'} /></td></tr>
              <tr><td className="muted">Túnel</td><td><StatusBadge state={network.tunnel?.status ?? 'unknown'} /></td></tr>
              <tr><td className="muted">Endereço público</td><td className="mono">{network.tunnel?.public_url ?? '—'}</td></tr>
              <tr><td className="muted">Última verificação</td><td className="mono">{network.tunnel?.last_check_at ? new Date(network.tunnel.last_check_at).toLocaleString('pt-BR') : '—'}</td></tr>
            </tbody>
          </table>
        )}
      </Card>
      <Banner tone="warning" title="Acesso externo ao console">
        O painel administrativo não é publicado pela URL pública. O acesso externo ao console não faz parte desta fase.
      </Banner>
    </div>
  )
}

export function LogsPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  const [service, setService] = useState('all')
  const [level, setLevel] = useState('all')
  const lines = ready?.logs ?? []

  const services = useMemo(() => Array.from(new Set(lines.map((l) => l.service))), [lines])
  const filtered = lines.filter(
    (l) => (service === 'all' || l.service === service) && (level === 'all' || l.level === level),
  )

  return (
    <div className="grid">
      <Card title="Logs e diagnóstico">
        {overview.kind !== 'ready' ? (
          <UnavailableState reason={reasonOf(overview)} />
        ) : (
          <div className="stack">
            <div className="toolbar">
              <div className="toolbar-group">
                <select className="select select--inline" value={service} onChange={(e) => setService(e.target.value)}>
                  <option value="all">Todos os serviços</option>
                  {services.map((s) => <option key={s} value={s}>{s}</option>)}
                </select>
                <select className="select select--inline" value={level} onChange={(e) => setLevel(e.target.value)}>
                  <option value="all">Todos os níveis</option>
                  <option value="error">Erro</option>
                  <option value="warning">Aviso</option>
                  <option value="info">Info</option>
                </select>
              </div>
            </div>
            {filtered.length === 0 ? (
              <div className="muted">Nenhuma linha de log reportada pelo servidor.</div>
            ) : (
              <div className="log-console">
                {filtered.map((line) => (
                  <div className="log-row" key={line.id}>
                    <span className="log-time">{new Date(line.timestamp).toLocaleTimeString('pt-BR')}</span>
                    <span className={`log-level log-level--${line.level}`}>{line.level}</span>
                    <span className="log-service">{line.service}</span>
                    <span className="log-message">{line.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </Card>
      <Banner tone="neutral" title="Dados sensíveis">
        Tokens, senhas e chaves nunca são exibidos nem registrados por este aplicativo.
      </Banner>
    </div>
  )
}

export function SettingsPage() {
  const [config, setConfig] = useState<ServerConfig>({ baseUrl: '' })
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)

  useEffect(() => {
    const api = bridge()
    if (!api) {
      setError('Ponte do Electron indisponível.')
      setLoaded(true)
      return
    }
    api.getConfig()
      .then((cfg) => { setConfig(cfg); setLoaded(true) })
      .catch(() => { setError('Não foi possível ler a configuração.'); setLoaded(true) })
  }, [])

  async function save() {
    const api = bridge()
    if (!api) return
    setError(null)
    setSaved(false)
    try {
      const result = await api.setConfig(config)
      setConfig(result.config)
      setSaved(true)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Falha ao salvar.')
    }
  }

  return (
    <div className="grid">
      <Card title="Conexão com o Home Server">
        {error ? <Banner tone="danger" title="Não foi possível concluir">{error}</Banner> : null}
        {saved ? <Banner tone="success" title="Configuração salva">O novo endereço já é usado nas próximas consultas.</Banner> : null}
        {!loaded ? (
          <Skeleton lines={3} />
        ) : (
          <div className="stack">
            <Field label="Endereço do Home Server" htmlFor="baseUrl-legacy">
              <Input
                id="baseUrl-legacy"
                type="text"
                value={config.baseUrl}
                onChange={(e) => setConfig({ ...config, baseUrl: e.target.value })}
                placeholder="https://127.0.0.1"
              />
            </Field>
            <div className="row">
              <Button variant="primary" onClick={() => void save()}>Salvar</Button>
              {saved ? <span className="muted">Configuração salva.</span> : null}
            </div>
          </div>
        )}
      </Card>
      <Banner tone="neutral" title="Onde a configuração é gravada">
        A configuração fica em <span className="mono">%APPDATA%/gasflow-server/server-config.json</span> e é usada apenas por
        este aplicativo. Nenhuma credencial é armazenada no renderer. A validação TLS permanece sempre ativa; confiar na CA
        interna do Caddy é uma etapa futura e não desliga a verificação de certificados.
      </Banner>
    </div>
  )
}
