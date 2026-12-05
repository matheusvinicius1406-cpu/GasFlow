import { Banner, Card, KeyValue, SectionHeader, StatusBadge, UnavailableState } from '../components/ui'
import { readyOf, reasonOf } from '../lib/overview'
import type { OverviewState } from '../lib/types'

export function DatabasePage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)

  return (
    <div className="grid">
      <SectionHeader
        title="Banco de dados"
        description="Disponibilidade, motor e latência reportados pela visão consolidada."
      />

      <Card
        title="PostgreSQL"
        subtitle="Somente os campos presentes no contrato da API."
        actions={ready?.database ? <StatusBadge state={ready.database.status} /> : undefined}
      >
        {ready?.database ? (
          <KeyValue
            items={[
              { term: 'Disponibilidade', value: <StatusBadge state={ready.database.status} /> },
              { term: 'Motor', value: ready.database.engine ?? '—', mono: true },
              {
                term: 'Latência',
                value: ready.database.latency_ms != null ? `${ready.database.latency_ms} ms` : '—',
                mono: true,
              },
              {
                term: 'Último backup',
                value: ready.database.last_backup_at
                  ? new Date(ready.database.last_backup_at).toLocaleString('pt-BR')
                  : '—',
                mono: true,
              },
            ]}
          />
        ) : (
          <UnavailableState reason={reasonOf(overview) || 'O servidor não reportou o estado do banco.'} />
        )}
      </Card>

      <Banner tone="info" title="Backups em tela dedicada">
        Destinos, integridade e histórico de execuções ficam na tela <strong>Backups</strong>, evitando duplicação de
        informação entre as telas.
      </Banner>

      <Banner tone="warning" title="Somente leitura">
        Nenhuma operação destrutiva é oferecida nesta fase. O aplicativo apenas consulta o estado reportado pelo servidor.
      </Banner>
    </div>
  )
}
