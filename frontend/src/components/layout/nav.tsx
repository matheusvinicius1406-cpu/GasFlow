/**
 * Navegação em 7 grupos (reorg F2 + consolidação: Pedidos entra no grupo de
 * logística — pedido vira entrega).
 *
 * Fonte única da verdade usada por Sidebar (desktop) e MobileSidebar (mobile):
 * Dashboard é o único item direto; os demais são grupos colapsáveis.
 * A IA NÃO é item de menu — vive na bolinha flutuante (FloatingCopilot, F4).
 */

import { useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  Brain,
  ChevronDown,
  Contact,
  DatabaseBackup,
  DollarSign,
  FileText,
  Filter,
  LayoutDashboard,
  List,
  Megaphone,
  MessageSquare,
  Navigation,
  Package,
  Plug,
  Repeat,
  Route,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Smartphone,
  Sparkles,
  Store,
  Ticket,
  Truck,
  UserCog,
  Users,
  Warehouse,
  Workflow,
  Zap,
  ClipboardList,
} from 'lucide-react'
import { cn } from '@/lib/utils'

export interface NavLeaf {
  label: string
  href: string
  icon: React.ElementType
}

export interface NavEntry {
  label: string
  icon: React.ElementType
  /** Presente = item único (navega direto); ausente = grupo colapsável. */
  href?: string
  items?: NavLeaf[]
}

export const NAV_GROUPS: NavEntry[] = [
  { label: 'Dashboard', icon: LayoutDashboard, href: '/app' },
  {
    label: 'WhatsApp',
    icon: MessageSquare,
    items: [
      { label: 'Conversas', href: '/app/whatsapp', icon: MessageSquare },
      { label: 'Contatos', href: '/app/whatsapp/contacts', icon: Contact },
      { label: 'Organizador', href: '/app/whatsapp/contacts/organizer', icon: Sparkles },
      { label: 'Renomeador', href: '/app/whatsapp/contacts/renomeador', icon: Route },
  { label: 'Listas', href: '/app/whatsapp/lists', icon: List },
  { label: 'Base WhatsApp', href: '/app/whatsapp/customers', icon: Users },
      { label: 'Campanhas', href: '/app/whatsapp/campaigns', icon: Megaphone },
      { label: 'Automações', href: '/app/whatsapp/automations', icon: Zap },
      { label: 'Contas & Conexão', href: '/app/whatsapp/accounts', icon: Smartphone },
    ],
  },
  {
    label: 'Pedidos & Entregas',
    icon: ShoppingCart,
    items: [
      { label: 'Pedidos', href: '/app/orders', icon: ShoppingCart },
      { label: 'Central de Despacho', href: '/app/dispatch', icon: Navigation },
      { label: 'Entregas', href: '/app/deliveries', icon: Truck },
      { label: 'Motoristas', href: '/app/drivers', icon: UserCog },
    ],
  },
  {
    label: 'Clientes',
    icon: Users,
    items: [
      { label: 'Lista', href: '/app/customers', icon: Users },
      { label: 'Segmentos', href: '/app/segments', icon: Filter },
      { label: 'Recompra', href: '/app/reorder', icon: Repeat },
      { label: 'Cupons', href: '/app/promotions', icon: Ticket },
    ],
  },
  {
    label: 'Produtos & Estoque',
    icon: Package,
    items: [
      { label: 'Produtos', href: '/app/products', icon: Package },
      { label: 'Estoque', href: '/app/inventory', icon: Warehouse },
      { label: 'Conferências & Devoluções', href: '/app/inventory-control', icon: ClipboardList },
      { label: 'Notas de Compra', href: '/app/purchase-notes', icon: FileText },
    ],
  },
  // Financeiro virou item único no P11: a Central reúne relatórios, mapa de
  // calor, orçamento e auditoria (as URLs antigas viram redirect).
  { label: 'Financeiro', icon: DollarSign, href: '/app/finance' },
  {
    label: 'Site e Vendas',
    icon: Store,
    items: [
      { label: 'Site e Vendas Online', href: '/app/site', icon: Store },
    ],
  },
  {
    label: 'Configurações',
    icon: Settings,
    items: [
      { label: 'Geral', href: '/app/settings', icon: Settings },
      { label: 'Configurações comerciais', href: '/app/settings/commercial', icon: Store },
      { label: 'Integrações', href: '/app/settings/integrations', icon: Plug },
      { label: 'Usuários', href: '/admin/users', icon: UserCog },
      { label: 'Auditoria', href: '/admin/audit', icon: ShieldCheck },
      { label: 'Backup', href: '/admin/backup', icon: DatabaseBackup },
      { label: 'Automações', href: '/app/automation', icon: Workflow },
      { label: 'IA', href: '/app/settings/ai', icon: Brain },
    ],
  },
]

const linkCls =
  'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors text-muted-foreground hover:bg-accent hover:text-accent-foreground'
const activeCls = 'bg-primary/10 text-primary'

/** Atividade por prefixo de rota ('/app' é exato). */
function pathMatches(href: string, pathname: string): boolean {
  if (href === '/app') return pathname === '/app'
  return pathname === href || pathname.startsWith(`${href}/`)
}

interface NavTreeProps {
  /** Chamado ao navegar — fecha o drawer mobile. */
  onNavigate?: () => void
}

/**
 * Árvore de navegação renderizada igual no desktop e no mobile.
 * Grupos abrem sozinhos quando a rota atual pertence a eles;
 * o usuário pode abrir/fechar manualmente (override em memória).
 */
export function NavTree({ onNavigate }: NavTreeProps) {
  const { pathname } = useLocation()
  const [toggled, setToggled] = useState<Record<string, boolean>>({})

  return (
    <nav className="space-y-1 p-4">
      {NAV_GROUPS.map((entry) => {
        // Item único (Dashboard, Pedidos)
        if (entry.href) {
          return (
            <NavLink
              key={entry.label}
              to={entry.href}
              end={entry.href === '/app'}
              onClick={onNavigate}
              className={({ isActive }) => cn(linkCls, isActive && activeCls)}
            >
              <entry.icon className="h-4 w-4" />
              {entry.label}
            </NavLink>
          )
        }

        // Grupo colapsável
        const items = entry.items ?? []
        const groupActive = items.some((item) => pathMatches(item.href, pathname))
        const open = toggled[entry.label] ?? groupActive

        return (
          <div key={entry.label} className="space-y-1">
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setToggled((prev) => ({ ...prev, [entry.label]: !open }))}
              className={cn(linkCls, 'w-full cursor-pointer', groupActive && activeCls)}
            >
              <entry.icon className="h-4 w-4" />
              <span className="flex-1 text-left">{entry.label}</span>
              <ChevronDown
                className={cn('h-4 w-4 shrink-0 transition-transform duration-200', !open && '-rotate-90')}
              />
            </button>

            {open &&
              items.map((item) => (
                <NavLink
                  key={item.href}
                  to={item.href}
                  // Conversas é home do módulo: sem prefixo, senão ficaria ativa
                  // em todas as rotas /app/whatsapp/*.
                  end={item.href === '/app/whatsapp'}
                  onClick={onNavigate}
                  className={({ isActive }) =>
                    cn(linkCls, 'py-1.5 pl-9 text-[13px]', isActive && activeCls)
                  }
                >
                  <item.icon className="h-4 w-4" />
                  {item.label}
                </NavLink>
              ))}
          </div>
        )
      })}
    </nav>
  )
}
