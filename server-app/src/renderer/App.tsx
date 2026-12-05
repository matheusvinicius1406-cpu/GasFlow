import { useEffect, useState } from 'react'
import type { ComponentType } from 'react'
import {
  Database,
  HardDrive,
  LayoutDashboard,
  MessageSquare,
  RefreshCw,
  ScrollText,
  Server,
  Settings,
  Wifi,
} from 'lucide-react'
import { bridge } from './lib/bridge'
import { useServerData } from './lib/useServerData'
import { StatusBadge, IconButton } from './components/ui'
import { DashboardPage } from './pages/Dashboard'
import { InfrastructurePage } from './pages/Infrastructure'
import { DatabasePage } from './pages/Database'
import { BackupsPage } from './pages/Backups'
import { WhatsAppPage } from './pages/WhatsApp'
import { NetworkPage } from './pages/Network'
import { LogsPage } from './pages/Logs'
import { SettingsPage } from './pages/Settings'

type PageId = 'dashboard' | 'infra' | 'database' | 'backups' | 'whatsapp' | 'network' | 'logs' | 'settings'

interface NavItem {
  id: PageId
  label: string
  icon: ComponentType<{ size?: number | string; className?: string }>
}

const NAV_GROUPS: Array<{ label: string; items: NavItem[] }> = [
  {
    label: 'Visão geral',
    items: [{ id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard }],
  },
  {
    label: 'Operação',
    items: [
      { id: 'infra', label: 'Infraestrutura', icon: Server },
      { id: 'database', label: 'PostgreSQL', icon: Database },
      { id: 'backups', label: 'Backups', icon: HardDrive },
      { id: 'whatsapp', label: 'WhatsApp', icon: MessageSquare },
    ],
  },
  {
    label: 'Sistema',
    items: [
      { id: 'network', label: 'Rede', icon: Wifi },
      { id: 'logs', label: 'Logs', icon: ScrollText },
      { id: 'settings', label: 'Configurações', icon: Settings },
    ],
  },
]

const TITLES: Record<PageId, string> = {
  dashboard: 'Visão geral',
  infra: 'Infraestrutura',
  database: 'PostgreSQL',
  backups: 'Backups',
  whatsapp: 'WhatsApp',
  network: 'Rede e acesso remoto',
  logs: 'Logs e diagnóstico',
  settings: 'Configurações',
}

const SUBTITLES: Record<PageId, string> = {
  dashboard: 'Estado consolidado do Home Server',
  infra: 'Recursos e serviços em execução',
  database: 'Disponibilidade e latência do banco',
  backups: 'Destinos, integridade e histórico',
  whatsapp: 'Sessão e diagnóstico do serviço',
  network: 'LAN, Caddy e túnel de acesso',
  logs: 'Eventos recentes reportados pelo servidor',
  settings: 'Conexão e política de segurança',
}

export default function App() {
  const [page, setPage] = useState<PageId>('dashboard')
  const [baseUrl, setBaseUrl] = useState('')
  const data = useServerData()

  useEffect(() => {
    bridge()
      ?.getConfig()
      .then((cfg) => setBaseUrl(cfg.baseUrl))
      .catch(() => setBaseUrl(''))
  }, [])

  const connection = connectionState(data.status)

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">
            G
          </div>
          <div className="brand-text">
            <div className="brand-title">GasFlow Server</div>
            <div className="brand-sub">Home Server</div>
          </div>
        </div>

        <nav className="nav" aria-label="Navegação principal">
          {NAV_GROUPS.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-group-label">{group.label}</div>
              {group.items.map((item) => {
                const Icon = item.icon
                const isActive = page === item.id
                return (
                  <button
                    key={item.id}
                    type="button"
                    className="nav-item"
                    aria-current={isActive ? 'page' : undefined}
                    onClick={() => setPage(item.id)}
                  >
                    <Icon size={16} />
                    {item.label}
                  </button>
                )
              })}
            </div>
          ))}
        </nav>

        <footer className="sidebar-footer">
          <div className="sidebar-footer-row">
            <span className="sidebar-mode">
              <span className="sidebar-mode-dot" aria-hidden="true" />
              Somente leitura
            </span>
            <span className="mono">v0.1.0</span>
          </div>
          <div className="sidebar-footer-row">
            <span>GasFlow Server</span>
            <span className="mono">Electron</span>
          </div>
        </footer>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-title">
            <h1>{TITLES[page]}</h1>
            <div className="topbar-sub">{SUBTITLES[page]}</div>
          </div>

          <div className="topbar-meta">
            <span className="meta-chip meta-chip--address" title={baseUrl || undefined}>
              <Server size={13} aria-hidden="true" />
              <span className="mono">{baseUrl || 'sem endereço configurado'}</span>
            </span>
            <span className="topbar-divider" aria-hidden="true" />
            <StatusBadge state={connection.state} label={connection.label} />
            <span className="meta-chip">
              {data.updatedAt ? `Atualizado ${data.updatedAt.toLocaleTimeString('pt-BR')}` : 'Aguardando verificação'}
            </span>
            <IconButton label="Atualizar" onClick={data.refresh} disabled={data.refreshing}>
              <RefreshCw size={14} className={data.refreshing ? 'spin' : undefined} />
            </IconButton>
          </div>
        </header>

        <main className="content">
          <div className="content-inner">
            {page === 'dashboard' && <DashboardPage data={data} />}
            {page === 'infra' && <InfrastructurePage overview={data.overview} diagnostics={data.diagnostics} />}
            {page === 'database' && <DatabasePage overview={data.overview} />}
            {page === 'backups' && <BackupsPage overview={data.overview} />}
            {page === 'whatsapp' && <WhatsAppPage overview={data.overview} />}
            {page === 'network' && <NetworkPage overview={data.overview} />}
            {page === 'logs' && <LogsPage overview={data.overview} />}
            {page === 'settings' && <SettingsPage onAuthChange={data.refresh} />}
          </div>
        </main>
      </div>
    </div>
  )
}

function connectionState(status: ReturnType<typeof useServerData>['status']): {
  state: 'healthy' | 'degraded' | 'down' | 'unknown'
  label: string
} {
  if (status === null) return { state: 'unknown', label: 'Verificando' }
  if (status.ok) return { state: 'healthy', label: 'Conectado' }
  if (status.status !== null) return { state: 'down', label: `HTTP ${status.status}` }
  return { state: 'down', label: 'Sem resposta' }
}
