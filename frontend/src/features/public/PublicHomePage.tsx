import { Link } from 'react-router-dom'
import { ArrowRight, ClipboardList, MapPin, PackageSearch, Truck } from 'lucide-react'
import { buttonVariants } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { cn } from '@/lib/utils'
import { usePageTitle } from './usePageTitle'

const STEPS = [
  {
    icon: PackageSearch,
    title: 'Escolha os produtos',
    description: 'Veja o catálogo com preços e disponibilidade atualizados pela loja.',
  },
  {
    icon: ClipboardList,
    title: 'Faça seu pedido',
    description: 'Informe seus dados, o endereço de entrega e a forma de pagamento.',
  },
  {
    icon: Truck,
    title: 'Acompanhe a entrega',
    description: 'Use o código do pedido e seu telefone para consultar o andamento.',
  },
]

export function PublicHomePage() {
  usePageTitle('Início')

  return (
    <div className="mx-auto w-full max-w-5xl px-4 py-12 md:py-16">
      <section className="max-w-3xl">
        <p className="mb-3 text-sm font-medium uppercase tracking-wider text-primary">
          Energia que move você.
        </p>
        <h1 className="font-display text-3xl font-bold leading-tight text-foreground md:text-5xl">
          Peça seu gás de forma simples, do pedido à entrega
        </h1>
        <p className="mt-4 max-w-2xl text-base text-muted-foreground md:text-lg">
          Consulte os produtos disponíveis, faça seu pedido informando o endereço de entrega e
          acompanhe o andamento sem precisar criar conta.
        </p>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link to="/pedir" className={cn(buttonVariants({ size: 'lg' }))}>
            Fazer pedido
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            to="/produtos"
            className={cn(buttonVariants({ variant: 'outline', size: 'lg' }))}
          >
            Ver produtos
          </Link>
        </div>
      </section>

      <section aria-labelledby="como-funciona" className="mt-14">
        <h2 id="como-funciona" className="font-display text-2xl font-semibold text-foreground">
          Como funciona
        </h2>
        <div className="mt-6 grid gap-4 md:grid-cols-3">
          {STEPS.map((step, index) => (
            <Card key={step.title}>
              <CardHeader>
                <div className="mb-2 flex items-center gap-2 text-primary">
                  <step.icon className="h-5 w-5" aria-hidden="true" />
                  <span className="text-xs font-semibold uppercase tracking-wider">
                    Etapa {index + 1}
                  </span>
                </div>
                <CardTitle>{step.title}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted-foreground">{step.description}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      </section>

      <section aria-labelledby="atalhos" className="mt-12 grid gap-4 sm:grid-cols-2">
        <h2 id="atalhos" className="sr-only">
          Atalhos úteis
        </h2>
        <Card>
          <CardHeader>
            <div className="mb-2 flex items-center gap-2 text-primary">
              <MapPin className="h-5 w-5" aria-hidden="true" />
              <CardTitle>Acompanhar pedido</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Consulte o status do pedido usando o código de 6 dígitos e o telefone informado.
            </p>
            <Link to="/acompanhar" className={cn(buttonVariants({ variant: 'outline' }))}>
              Acompanhar pedido
            </Link>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Precisa de ajuda?</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Envie uma mensagem pelo formulário de atendimento ou fale pelos canais da loja.
            </p>
            <Link to="/atendimento" className={cn(buttonVariants({ variant: 'outline' }))}>
              Ir para atendimento
            </Link>
          </CardContent>
        </Card>
      </section>
    </div>
  )
}
