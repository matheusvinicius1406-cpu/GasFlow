import { Banner, Card, KeyValue, SectionHeader, StatusBadge, UnavailableState } from '../components/ui'
import { readyOf, reasonOf } from '../lib/overview'
import type { OverviewState } from '../lib/types'

export function WhatsAppPage({ overview }: { overview: OverviewState }) {
  const whatsapp = readyOf(overview)?.whatsapp

  return (
    <div className="grid">
      <SectionHeader
        title="Conexão do WhatsApp"
        description="Estado da sessão e diagnóstico reportados pelo servidor."
      />

      <Card
        title="Sessão"
        subtitle="O aplicativo não reinicia nem altera o serviço do WhatsApp."
        actions={whatsapp ? <StatusBadge state={whatsapp.status} /> : undefined}
      >
        {whatsapp ? (
          <KeyValue
            items={[
              { term: 'Estado', value: <StatusBadge state={whatsapp.status} /> },
              {
                term: 'Último sinal',
                value: whatsapp.last_seen_at ? new Date(whatsapp.last_seen_at).toLocaleString('pt-BR') : '—',
                mono: true,
              },
              { term: 'Diagnóstico', value: whatsapp.detail ?? '—' },
            ]}
          />
        ) : (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou o estado do WhatsApp.'} />
        )}
      </Card>

      <Banner tone="neutral" title="Serviço externo">
        Este aplicativo não reinicia, reconecta nem altera o serviço do WhatsApp. Toda ação operacional permanece fora do
        console de administração.
      </Banner>
    </div>
  )
}
