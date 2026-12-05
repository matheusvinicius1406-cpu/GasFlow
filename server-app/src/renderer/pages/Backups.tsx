import {
  Banner,
  Card,
  type Column,
  DataTable,
  EmptyState,
  SectionHeader,
  StatusBadge,
  Timeline,
  type TimelineItem,
  UnavailableState,
} from '../components/ui'
import { readyOf, reasonOf } from '../lib/overview'
import type { BackupDestination, BackupRun, OverviewState } from '../lib/types'

const RUN_LABEL: Record<BackupRun['result'], string> = {
  ok: 'Concluído',
  failed: 'Falhou',
  unknown: 'Desconhecido',
}

const RUN_TONE: Record<BackupRun['result'], TimelineItem['tone']> = {
  ok: 'success',
  failed: 'error',
  unknown: 'neutral',
}

export function BackupsPage({ overview }: { overview: OverviewState }) {
  const ready = readyOf(overview)
  const destinations = ready?.backups?.destinations ?? []
  const history = ready?.backups?.history ?? []
  const notes = destinations.filter((destination) => destination.note)

  const columns: Array<Column<BackupDestination>> = [
    {
      key: 'label',
      header: 'Destino',
      render: (destination) => <span className="cell-strong">{destination.label}</span>,
    },
    {
      key: 'status',
      header: 'Estado',
      render: (destination) => <StatusBadge state={destination.status} />,
    },
    {
      key: 'lastRun',
      header: 'Última execução',
      mono: true,
      render: (destination) =>
        destination.last_run_at ? new Date(destination.last_run_at).toLocaleString('pt-BR') : '—',
    },
    {
      key: 'result',
      header: 'Resultado',
      mono: true,
      render: (destination) => destination.last_result ?? 'unknown',
    },
    {
      key: 'integrity',
      header: 'Integridade',
      mono: true,
      render: (destination) => destination.integrity ?? 'unknown',
    },
    {
      key: 'free',
      header: 'Livre',
      mono: true,
      align: 'right',
      render: (destination) =>
        destination.free_bytes != null ? `${(destination.free_bytes / 1024 ** 3).toFixed(1)} GB` : '—',
    },
  ]

  const timeline: TimelineItem[] = history.map((run) => ({
    id: run.id,
    title: RUN_LABEL[run.result],
    time: new Date(run.started_at).toLocaleString('pt-BR'),
    tone: RUN_TONE[run.result],
    meta: [
      { label: 'Duração', value: run.duration_seconds != null ? `${run.duration_seconds}s` : '—' },
      { label: 'Tamanho', value: run.size_bytes != null ? `${(run.size_bytes / 1024 ** 2).toFixed(1)} MB` : '—' },
    ],
  }))

  return (
    <div className="grid">
      <SectionHeader
        title="Destinos de backup"
        description="Estado, integridade e espaço livre exatamente como o servidor reporta."
      />

      <Card
        title="Destinos"
        subtitle="Nenhum disco é montado, formatado ou alterado por este aplicativo."
        actions={ready ? <span className="muted">{destinations.length}</span> : undefined}
      >
        {overview.kind !== 'ready' ? (
          <UnavailableState reason={reasonOf(overview)} />
        ) : (
          <DataTable
            columns={columns}
            rows={destinations}
            rowKey={(destination) => destination.id}
            empty={
              <EmptyState
                title="Nenhum destino reportado"
                description="O servidor respondeu à visão consolidada sem listar destinos de backup."
              />
            }
          />
        )}
      </Card>

      {notes.length > 0 ? (
        <Banner tone="warning" title="Observações de identidade">
          <ul className="stack stack--tight">
            {notes.map((destination) => (
              <li key={destination.id}>
                <strong>{destination.label}:</strong> {destination.note}
              </li>
            ))}
          </ul>
        </Banner>
      ) : null}

      <Card title="Histórico de execuções" subtitle="Execuções mais recentes reportadas pelo servidor.">
        {history.length > 0 ? (
          <Timeline items={timeline} />
        ) : ready ? (
          <EmptyState title="Sem histórico reportado" description="O servidor não retornou execuções de backup." />
        ) : (
          <UnavailableState reason={reasonOf(overview) || 'Endpoint de visão geral indisponível.'} />
        )}
      </Card>

      <Banner tone="neutral" title="Identidade do SSD">
        O estado de cada destino é exibido exatamente como o servidor o reporta. Este aplicativo não monta, não formata e
        não altera discos de backup.
      </Banner>
    </div>
  )
}
