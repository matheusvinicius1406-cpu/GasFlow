import { Link, NavLink, Outlet } from 'react-router-dom'
import { BrandMark } from '@/components/brand/BrandLogo'
import { cn } from '@/lib/utils'

const NAV_ITEMS = [
  { to: '/', label: 'Início', end: true },
  { to: '/produtos', label: 'Produtos', end: false },
  { to: '/pedir', label: 'Fazer pedido', end: false },
  { to: '/acompanhar', label: 'Acompanhar', end: false },
  { to: '/atendimento', label: 'Atendimento', end: false },
]

/**
 * Moldura do site institucional: navegação pública apenas — nunca o menu
 * interno do painel (Sidebar/DashboardLayout). Reutiliza tokens e marca do
 * design system.
 */
export function PublicLayout() {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <a href="#conteudo-publico" className="skip-link">
        Pular para o conteúdo
      </a>

      <header className="sticky top-0 z-40 border-b border-border bg-card/90 backdrop-blur">
        <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <Link to="/" aria-label="GasFlow — página inicial" className="rounded-md">
            <BrandMark />
          </Link>

          <nav aria-label="Navegação pública" className="flex flex-wrap items-center gap-1">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    'rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
                    isActive && 'bg-primary/10 text-primary',
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>

      <main id="conteudo-publico" className="flex-1">
        <Outlet />
      </main>

      <footer className="border-t border-border bg-card/40">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-2 px-4 py-6 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <p className="font-display text-sm font-semibold text-foreground">
              Energia que move você.
            </p>
            <p>
              Seus dados são tratados conforme a LGPD e o Aviso de Privacidade (versão 1.0).
            </p>
          </div>
          <Link
            to="/app/login"
            className="font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Acesso da equipe
          </Link>
        </div>
      </footer>
    </div>
  )
}
