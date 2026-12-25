import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { renderWithProviders } from '@/test/utils'
import type {
  DispatchBoard,
  DispatchGeoStatus,
  DispatchPerformance,
  DispatchTripsResponse,
} from '../types'

const assignMock = vi.fn()
const updateTripMock = vi.fn()
const updateStatusMock = vi.fn()
const refetchCenterMock = vi.fn()
const refetchTripsMock = vi.fn()
const refetchPerfMock = vi.fn()

interface QueryState<T> {
  data: T | null | undefined
  isLoading: boolean
  error: unknown
  refetch: ReturnType<typeof vi.fn>
  isFetching?: boolean
}

let centerState: QueryState<DispatchBoard>
let tripsState: QueryState<DispatchTripsResponse>
let perfState: QueryState<DispatchPerformance>
let trackingState: {
  lastByDriver: Record<string, { driver_id: string; latitude: number; longitude: number; recorded_at: string }>
  isConnected: boolean
}
let geoState: { data: DispatchGeoStatus | undefined }

vi.mock('@/lib/api/hooks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api/hooks')>()
  return {
    ...actual,
    useDispatchCenter: () => centerState,
    useDispatchTrips: () => tripsState,
    useDispatchPerformance: () => perfState,
    useDispatchRoutingStatus: () => geoState,
    useAssignDelivery: () => ({ mutateAsync: assignMock, isPending: false }),
    useUpdateDeliveryTrip: () => ({ mutateAsync: updateTripMock, isPending: false }),
    useUpdateDeliveryStatus: () => ({ mutateAsync: updateStatusMock, isPending: false }),
  }
})

vi.mock('@/lib/hooks/useTrackingSocket', () => ({
  useTrackingSocket: () => trackingState,
}))

vi.mock('@/components/map/DriverMap', () => ({
  DriverMap: (props: {
    points?: Array<{ driver_id: string }>
    stopMarkers?: Array<{ delivery_id: string; sequence: number }>
    depot?: { latitude: number; longitude: number; label?: string | null } | null
    focus?: { latitude: number; longitude: number } | null
  }) => (
    <div
      data-testid="driver-map"
      data-points={props.points?.length ?? 0}
      data-stops={props.stopMarkers?.length ?? 0}
      data-stops-seq={(props.stopMarkers ?? []).map((s) => s.sequence).join(',')}
      data-depot={props.depot ? `${props.depot.latitude},${props.depot.longitude},${props.depot.label ?? ''}` : ''}
      data-focus={props.focus ? `${props.focus.latitude},${props.focus.longitude}` : ''}
    />
  ),
}))

vi.mock('recharts', () => {
  const Box = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>
  return {
    ResponsiveContainer: Box,
    BarChart: Box,
    Bar: () => null,
    XAxis: () => null,
    YAxis: () => null,
    CartesianGrid: () => null,
    Tooltip: () => null,
    Legend: () => null,
  }
})

import { DispatchPage } from '../DispatchPage'

function makeBoard(): DispatchBoard {
  const now = new Date().toISOString()
  return {
    generated_at: now,
    timezone: 'America/Sao_Paulo',
    weight_tracking: false,
    summary: {
      deliveries: {
        total: 3,
        by_status: { PENDING: 1, ASSIGNED: 1, DELIVERED: 1 },
        pending: 1,
        active: 1,
        late: 1,
        delivered_today: 1,
        failed_today: 0,
      },
      drivers: { total: 2, available: 2, busy: 0, paused: 0, offline: 0, with_gps: 0, stale_gps: 0 },
    },
    unassigned: [
      {
        id: 'u1',
        order_id: 'ORD-U1',
        status: 'PENDING',
        version: 1,
        priority: 'HIGH',
        customer_codigo: 'C1',
        customer_name: 'Cliente Pendente',
        address: {
          street: 'Rua Um',
          number: '10',
          complement: '',
          neighborhood: 'Centro',
          city: 'Porto Alegre',
          state: 'RS',
          zip_code: '',
          reference: '',
          lat: -30.1,
          lng: -51.1,
        },
        address_label: 'Rua Um, 10, Centro, Porto Alegre - RS',
        latitude: -30.1,
        longitude: -51.1,
        has_coordinates: true,
        driver_id: null,
        driver_name: null,
        vehicle_id: null,
        vehicle_plate: null,
        scheduled_at: '2026-12-16T18:00:00Z',
        created_at: now,
        assigned_at: null,
        started_at: null,
        arrived_at: null,
        delivered_at: null,
        failed_at: null,
        updated_at: now,
        late: false,
        delay_minutes: null,
        waiting_minutes: 5,
        failed_reason: null,
        failure_notes: '',
        notes: 'Entregar após as 18h',
        demand: [{ product_codigo: 'P13', product_name: 'Gás P13', quantity: 2 }],
      },
      {
        id: 'u2',
        order_id: 'ORD-U2',
        status: 'PENDING',
        version: 1,
        priority: 'NORMAL',
        customer_codigo: 'C2',
        customer_name: 'Cliente Sem Coordenada',
        address: {
          street: 'Rua Dois',
          number: '20',
          complement: '',
          neighborhood: '',
          city: '',
          state: '',
          zip_code: '',
          reference: '',
          lat: null,
          lng: null,
        },
        address_label: 'Rua Dois, 20',
        latitude: null,
        longitude: null,
        has_coordinates: false,
        driver_id: null,
        driver_name: null,
        vehicle_id: null,
        vehicle_plate: null,
        scheduled_at: null,
        created_at: now,
        assigned_at: null,
        started_at: null,
        arrived_at: null,
        delivered_at: null,
        failed_at: null,
        updated_at: now,
        late: false,
        delay_minutes: null,
        waiting_minutes: 1,
        failed_reason: null,
        failure_notes: '',
        notes: '',
        demand: [],
      },
    ],
    active: [
      {
        id: 'a1',
        order_id: 'ORD-A1',
        status: 'ASSIGNED',
        version: 2,
        priority: 'URGENT',
        customer_codigo: 'C3',
        customer_name: 'Maria Em Rota',
        address: {
          street: 'Rua Três',
          number: '30',
          complement: '',
          neighborhood: 'Centro',
          city: 'Porto Alegre',
          state: 'RS',
          zip_code: '',
          reference: '',
          lat: -30.2,
          lng: -51.2,
        },
        address_label: 'Rua Três, 30, Centro, Porto Alegre - RS',
        latitude: -30.2,
        longitude: -51.2,
        has_coordinates: true,
        driver_id: 'd1',
        driver_name: 'Ana Entregadora',
        vehicle_id: '1',
        vehicle_plate: 'ABC1D23',
        scheduled_at: '2026-12-16T16:00:00Z',
        created_at: now,
        assigned_at: now,
        started_at: null,
        arrived_at: null,
        delivered_at: null,
        failed_at: null,
        updated_at: now,
        late: true,
        delay_minutes: 25,
        waiting_minutes: null,
        failed_reason: null,
        failure_notes: '',
        notes: '',
        demand: [{ product_codigo: 'P45', product_name: 'Gás P45', quantity: 1 }],
        sequence: 1,
      },
    ],
    drivers: [
      {
        driver_id: 'd1',
        name: 'Ana Entregadora',
        phone: '51999990001',
        status: 'BUSY',
        active: true,
        vehicle_id: '1',
        vehicle: {
          id: '1',
          plate: 'ABC1D23',
          model: 'Van',
          vehicle_type: 'VAN',
          status: 'IN_USE',
          capacity_total: 10,
          weight_tracking: false,
          capacities: [
            {
              product_codigo: 'P13',
              product_name: 'Gás P13',
              unit: 'CYLINDERS',
              max_capacity: 10,
              loaded: 3,
              reserved: 1,
              committed: 2,
              available: 4,
            },
          ],
        },
        active_deliveries: 1,
        location: null,
        stock: [
          {
            product_codigo: 'P13',
            product_name: 'Gás P13',
            full_tanks_loaded: 5,
            empty_tanks_returned: 1,
            blocked: false,
            blocked_reason: null,
            committed: 2,
          },
        ],
        stock_tracked: true,
        stock_blocked: false,
        stock_blocked_reason: null,
        available_to_promise: { P13: 3 },
      },
      {
        driver_id: 'd2',
        name: 'Bruno Entregador',
        phone: '51999990002',
        status: 'AVAILABLE',
        active: true,
        vehicle_id: null,
        vehicle: null,
        active_deliveries: 0,
        location: null,
        stock: [],
        stock_tracked: false,
        stock_blocked: false,
        stock_blocked_reason: null,
        available_to_promise: {},
      },
    ],
    alerts: [
      {
        id: 'delivery_active_late:a1',
        kind: 'delivery_late',
        severity: 'warning',
        title: 'Entrega atrasada',
        message: 'Maria Em Rota está 25 min após o horário previsto',
        driver_id: 'd1',
        delivery_id: 'a1',
        created_at: now,
      },
    ],
  }
}

function makeTrips(): DispatchTripsResponse {
  const board = makeBoard()
  return {
    generated_at: new Date().toISOString(),
    timezone: 'America/Sao_Paulo',
    date: '2026-12-16',
    count: 1,
    total_stops: 1,
    trips: [
      {
        id: 'd1:2026-12-16',
        date: '2026-12-16',
        driver_id: 'd1',
        driver_name: 'Ana Entregadora',
        state: 'ACTIVE',
        status: 'EM_ROTA',
        stop_count: 1,
        completed_stops: 0,
        failed_stops: 0,
        active_stops: 1,
        late_stops: 1,
        started_at: '2026-12-16T14:00:00Z',
        last_updated_at: '2026-12-16T14:30:00Z',
        stops: [board.active[0]!],
      },
    ],
  }
}

function makePerformance(): DispatchPerformance {
  const day1 = {
    date: '2026-12-15',
    weekday: 1,
    weekday_label: 'Ter',
    is_partial: false,
    is_future: false,
    delivered: 2,
    failed: 1,
    late_delivered: 1,
    on_time_rate: 50,
    success_rate: 66.7,
    avg_delay_minutes: 15,
    avg_delivery_minutes: 40,
    previous_week: {
      date: '2026-12-08',
      weekday: 1,
      weekday_label: 'Ter',
      is_partial: false,
      is_future: false,
      delivered: 4,
      failed: 0,
      late_delivered: 2,
      on_time_rate: 50,
      success_rate: 100,
      avg_delay_minutes: 20,
      avg_delivery_minutes: 35,
    },
    previous_week_delivered: 4,
    previous_week_failed: 0,
    previous_week_late_delivered: 2,
    delta_delivered: -2,
    delta_pct: -50,
  }
  const day2 = {
    ...day1,
    date: '2026-12-16',
    weekday: 2,
    weekday_label: 'Qua',
    is_partial: true,
    delivered: 5,
    failed: 0,
    late_delivered: 0,
    on_time_rate: 100,
    success_rate: 100,
    avg_delay_minutes: null,
    avg_delivery_minutes: 30,
    previous_week: { ...day1.previous_week, date: '2026-12-09', weekday: 2, weekday_label: 'Qua', delivered: 3 },
    previous_week_delivered: 3,
    previous_week_failed: 0,
    previous_week_late_delivered: 1,
    delta_delivered: 2,
    delta_pct: 66.7,
  }
  return {
    generated_at: new Date().toISOString(),
    timezone: 'America/Sao_Paulo',
    period: { days: 14, from: '2026-12-03', to: '2026-12-16' },
    totals: {
      delivered: 7,
      failed: 1,
      attempted: 8,
      late_delivered: 1,
      success_rate: 87.5,
      on_time_rate: 85.7,
      avg_delay_minutes: 15,
      avg_delivery_minutes: 36,
      previous_week_delivered: 7,
      previous_week_failed: 0,
      previous_week_late_delivered: 3,
      previous_week_success_rate: 100,
      previous_week_on_time_rate: 57.1,
      delta_delivered: 0,
      delta_pct: 0,
    },
    today_vs_last_week: {
      ...day2,
      previous_week: { ...day2.previous_week },
      previous_week_date: '2026-12-09',
      previous_week_delivered: 3,
      delta_delivered: 2,
      delta_pct: 66.7,
    },
    daily: [day1, day2],
    drivers: [
      {
        driver_id: 'd1',
        driver_name: 'Ana Entregadora',
        active: true,
        status: 'BUSY',
        delivered: 7,
        failed: 1,
        attempted: 8,
        late_delivered: 1,
        success_rate: 87.5,
        on_time_rate: 85.7,
        avg_delay_minutes: 15,
        avg_minutes: 36,
      },
    ],
    team_availability: {
      snapshot: 'current',
      active_drivers: 2,
      available: 1,
      busy: 1,
      paused: 0,
      offline: 0,
      note: 'Retrato da equipe agora; o sistema ainda não registra turnos históricos.',
    },
  }
}

function resetStates() {
  centerState = { data: makeBoard(), isLoading: false, error: null, refetch: refetchCenterMock, isFetching: false }
  tripsState = { data: makeTrips(), isLoading: false, error: null, refetch: refetchTripsMock, isFetching: false }
  perfState = { data: makePerformance(), isLoading: false, error: null, refetch: refetchPerfMock, isFetching: false }
  trackingState = { lastByDriver: {}, isConnected: true }
  geoState = {
    data: {
      routing: {
        provider: 'haversine',
        real_routing: false,
        osrm_configured: false,
        estimated_only: true,
        label: 'Estimativa em linha reta (Haversine) — sem rota viária real',
        reason: 'ROUTING_PROVIDER não está definido como osrm.',
      },
      map: {
        tiles: 'OpenStreetMap',
        attribution: '© OpenStreetMap contributors',
        viewport: { latitude: -1.299, longitude: -48.48, zoom: 13 },
        tile_policy: 'Uso sujeito à política do OSM.',
      },
      depot: null,
      depot_configured: false,
      generated_at: new Date().toISOString(),
      tenant_id: 'default',
    },
  }
}

describe('DispatchPage (Central de Despacho)', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    resetStates()
    assignMock.mockResolvedValue({ success: true, action: 'assigned', delivery: {} })
    updateTripMock.mockResolvedValue({ success: true, delivery: {} })
    updateStatusMock.mockResolvedValue({ success: true, delivery: {} })
  })

  it('mostra carregamento enquanto busca o painel', () => {
    centerState = { ...centerState, data: null, isLoading: true }
    const { container } = renderWithProviders(<DispatchPage />)
    expect(container.querySelector('.animate-spin')).toBeInTheDocument()
  })

  it('mostra erro com tentativa de recarga', () => {
    centerState = { ...centerState, data: null, error: new Error('boom') }
    renderWithProviders(<DispatchPage />)
    expect(screen.getByText('Não foi possível carregar a Central de Despacho.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /tentar novamente/i }))
    expect(refetchCenterMock).toHaveBeenCalled()
  })

  it('mostra permissão negada em 403', () => {
    centerState = { ...centerState, data: null, error: { response: { status: 403 } } }
    renderWithProviders(<DispatchPage />)
    expect(screen.getByText('Sem permissão')).toBeInTheDocument()
  })

  it('desenha resumo, mapa com coordenadas reais e listas', () => {
    renderWithProviders(<DispatchPage />)
    expect(screen.getByText('Central de Despacho')).toBeInTheDocument()
    expect(screen.getByText('Cliente Pendente')).toBeInTheDocument()
    expect(screen.getByText('Maria Em Rota')).toBeInTheDocument()
    expect(screen.getByText(/2× Gás P13/)).toBeInTheDocument()
    expect(screen.getByText('Sem coordenadas')).toBeInTheDocument()
    expect(screen.getByText(/Sem itens de produto registrados/)).toBeInTheDocument()
    expect(screen.getByText('Entrega atrasada')).toBeInTheDocument()

    const map = screen.getByTestId('driver-map')
    // Sem GPS de entregador: nenhum ponto fabricado; só a parada com coordenada real.
    expect(map).toHaveAttribute('data-points', '0')
    expect(map).toHaveAttribute('data-stops', '1')
    expect(map).toHaveAttribute('data-stops-seq', '1')
    expect(map).toHaveAttribute('data-focus', '')
  })

  it('filtra por entregador, mostra capacidade e centraliza a próxima parada', async () => {
    renderWithProviders(<DispatchPage />)
    const driverFilter = screen.getByLabelText('Entregador')
    fireEvent.change(driverFilter, { target: { value: 'd1' } })

    await waitFor(() => {
      expect(screen.queryByText('Cliente Pendente')).not.toBeInTheDocument()
    })
    expect(screen.getByText('Maria Em Rota')).toBeInTheDocument()
    const map = screen.getByTestId('driver-map')
    expect(map).toHaveAttribute('data-stops', '1')

    // Opção do select de atribuição traz a capacidade real do entregador (sem kg).
    const assignSelect = screen.getByLabelText('Reatribuir para')
    const option = within(assignSelect).getByRole('option', { name: /Ana Entregadora/ })
    expect(option).toHaveTextContent('carga P13: 3/5')

    fireEvent.click(screen.getByRole('button', { name: /centralizar próxima parada/i }))
    await waitFor(() => {
      expect(map).toHaveAttribute('data-focus', '-30.2,-51.2')
    })
  })

  it('atribui entrega com versão e mostra prévia de capacidade do destino', async () => {
    renderWithProviders(<DispatchPage />)
    const selects = screen.getAllByLabelText('Atribuir a') as HTMLSelectElement[]
    const select = selects[0]!
    fireEvent.change(select, { target: { value: 'd1' } })
    expect(screen.getByText(/carregado 5, comprometido 2, livre 3/)).toBeInTheDocument()
    expect(screen.getByText(/livre 4 de 10/)).toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('button', { name: /^Atribuir$/ })[0]!)
    await waitFor(() => {
      expect(assignMock).toHaveBeenCalledWith({ id: 'u1', driver_id: 'd1', expected_version: 1 })
    })
  })

  it('exibe erro 409 de estoque/capacidade sem esconder a entrega', async () => {
    assignMock.mockRejectedValueOnce({
      response: { status: 409, data: { detail: 'Estoque carregado insuficiente para Gás P13: necessário 2, disponível 0.' } },
    })
    renderWithProviders(<DispatchPage />)
    fireEvent.change(screen.getAllByLabelText('Atribuir a')[0]!, { target: { value: 'd1' } })
    fireEvent.click(screen.getAllByRole('button', { name: /^Atribuir$/ })[0]!)
    await waitFor(() => {
      const alerts = screen.getAllByRole('alert')
      expect(alerts.some((el) => el.textContent?.includes('Estoque carregado insuficiente'))).toBe(true)
    })
    expect(screen.getByText('Cliente Pendente')).toBeInTheDocument()
  })

  it('mostra status explícito sem rota real e permite filtrar camadas do mapa', () => {
    renderWithProviders(<DispatchPage />)
    expect(screen.getByText(/Estimativa em linha reta \(Haversine\)/)).toBeInTheDocument()
    expect(screen.getByText('Sem rota viária real')).toBeInTheDocument()
    expect(
      screen.getByText(/Coordenada oficial do depósito não configurada/)
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Depósito' })).toBeDisabled()

    const map = screen.getByTestId('driver-map')
    expect(map).toHaveAttribute('data-stops', '1')
    expect(map).toHaveAttribute('data-depot', '')

    fireEvent.click(screen.getByRole('button', { name: 'Paradas' }))
    expect(map).toHaveAttribute('data-stops', '0')
    fireEvent.click(screen.getByRole('button', { name: 'Entregadores' }))
    expect(map).toHaveAttribute('data-points', '0')
  })

  it('exibe marcador de depósito somente quando a coordenada oficial está configurada', () => {
    geoState = {
      data: {
        ...geoState.data!,
        depot_configured: true,
        depot: {
          latitude: -1.31,
          longitude: -48.49,
          source: 'settings',
          label: 'Depósito Icoaraci',
          address: 'Endereço confirmado pelo proprietário',
          precision_m: 15,
          responsible: 'proprietario',
          verified_at: '2026-12-25T12:00:00-03:00',
        },
      },
    }
    renderWithProviders(<DispatchPage />)
    const map = screen.getByTestId('driver-map')
    expect(map).toHaveAttribute('data-depot', '-1.31,-48.49,Depósito Icoaraci')
    expect(screen.getByText('Depósito Icoaraci')).toBeInTheDocument()
    expect(screen.getByText(/Endereço confirmado pelo proprietário/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Depósito' })).not.toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Depósito' }))
    expect(map).toHaveAttribute('data-depot', '')
  })

  it('mostra posição ao vivo do WebSocket no mapa quando disponível', () => {
    trackingState = {
      isConnected: true,
      lastByDriver: {
        d1: {
          driver_id: 'd1',
          latitude: -30.05,
          longitude: -51.05,
          recorded_at: new Date().toISOString(),
        },
      },
    }
    renderWithProviders(<DispatchPage />)
    expect(screen.getByTestId('driver-map')).toHaveAttribute('data-points', '1')
  })

  it('mostra aviso offline', async () => {
    renderWithProviders(<DispatchPage />)
    fireEvent(window, new Event('offline'))
    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(/Sem conexão com a internet/)
    })
    fireEvent(window, new Event('online'))
  })

  it('edita viagem (prioridade, observação, atraso) e avança status', async () => {
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Viagens/ }))
    expect(await screen.findByText(/Viagem em rota/)).toBeInTheDocument()
    expect(screen.getByText('Maria Em Rota')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Editar viagem/ }))
    const priority = screen.getByLabelText('Prioridade')
    fireEvent.change(priority, { target: { value: 'HIGH' } })
    const notes = screen.getByLabelText('Observação')
    fireEvent.change(notes, { target: { value: 'Cliente pediu após as 18h' } })
    fireEvent.click(screen.getByRole('button', { name: /\+30 min/ }))

    fireEvent.click(screen.getByRole('button', { name: 'Salvar alterações' }))
    await waitFor(() => {
      expect(updateTripMock).toHaveBeenCalled()
    })
    const call = updateTripMock.mock.calls[0]![0]
    expect(call.id).toBe('a1')
    expect(call.expected_version).toBe(2)
    expect(call.priority).toBe('HIGH')
    expect(call.notes).toBe('Cliente pediu após as 18h')
    expect(typeof call.scheduled_at).toBe('string')

    fireEvent.click(screen.getByRole('button', { name: /Iniciar rota/ }))
    await waitFor(() => {
      expect(updateStatusMock).toHaveBeenCalledWith({ id: 'a1', status: 'EN_ROUTE' })
    })
  })

  it('lista capacidade, veículo e reatribui entrega na aba Entregadores', async () => {
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Entregadores/ }))
    expect(await screen.findByText('Ana Entregadora')).toBeInTheDocument()
    expect(screen.getByText('Bruno Entregador')).toBeInTheDocument()
    expect(screen.getAllByText(/O sistema não registra peso \(kg\)/).length).toBeGreaterThan(0)
    // Linha de estoque: carregado 5 / comprometido 2 / livre 3 / vazios 1
    const tables = screen.getAllByRole('table')
    expect(tables[0]).toHaveTextContent('Gás P13')
    expect(tables[0]).toHaveTextContent('5')
    expect(tables[1]).toHaveTextContent('Gás P13')
    expect(tables[1]).toHaveTextContent('10')
    expect(screen.getByText(/ABC1D23/)).toBeInTheDocument()

    const reassignSelect = screen.getByLabelText(/Entregador de destino para Maria Em Rota/)
    fireEvent.change(reassignSelect, { target: { value: 'd2' } })
    expect(screen.getByText(/Sem controle de carga cadastrado para o destino/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Reatribuir entrega/ }))
    await waitFor(() => {
      expect(assignMock).toHaveBeenCalledWith({ id: 'a1', driver_id: 'd2', expected_version: 2 })
    })
  })

  it('mostra desempenho comparativo e troca o dia selecionado', async () => {
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Desempenho/ }))
    expect(await screen.findByText(/Volume diário · últimos 14 dias/)).toBeInTheDocument()
    expect(screen.getByText(/Retrato da equipe agora/)).toBeInTheDocument()

    // Hoje (16/12) selecionado por padrão: 5 entregues vs 3 na semana anterior.
    // Atraso médio nulo hoje é exibido como travessão, nunca como zero inventado.
    expect(screen.getByText(/Comparado com Qua, 09\/12/)).toBeInTheDocument()
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
    const dayButton = screen.getByRole('button', { name: /Ter 15\/12/ })
    fireEvent.click(dayButton)
    expect(await screen.findByText(/Comparado com Ter, 08\/12/)).toBeInTheDocument()
    expect(screen.getByText(/2 entrega\(s\) · -50%/)).toBeInTheDocument()
  })

  it('mostra permissão negada no desempenho em 403', () => {
    perfState = { ...perfState, data: null, error: { response: { status: 403 } } }
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Desempenho/ }))
    expect(screen.getByText('Sem permissão')).toBeInTheDocument()
  })

  it('viagem vazia mostra estado vazio em Viagens', async () => {
    tripsState = {
      ...tripsState,
      data: { generated_at: new Date().toISOString(), timezone: 'America/Sao_Paulo', date: '2026-12-16', trips: [], count: 0, total_stops: 0 },
    }
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Viagens/ }))
    expect(await screen.findByText('Nenhuma viagem hoje')).toBeInTheDocument()
  })

  it('salvar viagem envia só os campos alterados (sem bump por ruído de input)', async () => {
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Viagens/ }))
    expect(await screen.findByText(/Viagem em rota/)).toBeInTheDocument()

    // Só a observação mudou: prioridade e horário (que tem segundos no ISO e
    // precisão de minuto no input) não podem ser reenviados.
    fireEvent.click(screen.getByRole('button', { name: /Editar viagem/ }))
    fireEvent.change(screen.getByLabelText('Observação'), { target: { value: 'Só observação' } })
    fireEvent.click(screen.getByRole('button', { name: 'Salvar alterações' }))
    await waitFor(() => expect(updateTripMock).toHaveBeenCalledTimes(1))
    const first = updateTripMock.mock.calls[0]![0] as Record<string, unknown>
    expect(first).toEqual({ id: 'a1', expected_version: 2, notes: 'Só observação' })
    expect('priority' in first).toBe(false)
    expect('scheduled_at' in first).toBe(false)

    // Só o atraso mudou: envia scheduled_at sem reenviar prioridade/observação.
    fireEvent.click(screen.getByRole('button', { name: /Editar viagem/ }))
    fireEvent.click(screen.getByRole('button', { name: /\+30 min/ }))
    fireEvent.click(screen.getByRole('button', { name: 'Salvar alterações' }))
    await waitFor(() => expect(updateTripMock).toHaveBeenCalledTimes(2))
    const second = updateTripMock.mock.calls[1]![0] as Record<string, unknown>
    expect(Object.keys(second).sort()).toEqual(['expected_version', 'id', 'scheduled_at'])
    expect(typeof second.scheduled_at).toBe('string')
  })

  it('navega pelas abas com teclado e mantém ARIA consistente', async () => {
    renderWithProviders(<DispatchPage />)
    const list = screen.getByRole('tablist', { name: /Seções da Central de Despacho/ })
    const despacho = screen.getByRole('tab', { name: /Despacho/ })
    expect(despacho).toHaveAttribute('aria-selected', 'true')
    expect(despacho).toHaveAttribute('aria-controls', 'dispatch-panel-despacho')
    expect(despacho).toHaveAttribute('tabindex', '0')
    // Aba inativa não aponta para painel inexistente.
    expect(screen.getByRole('tab', { name: /Viagens/ })).not.toHaveAttribute('aria-controls')
    expect(screen.getByRole('tab', { name: /Viagens/ })).toHaveAttribute('tabindex', '-1')
    expect(screen.getByRole('tabpanel')).toHaveAttribute('id', 'dispatch-panel-despacho')

    fireEvent.keyDown(list, { key: 'ArrowRight' })
    await waitFor(() => {
      const viagens = screen.getByRole('tab', { name: /Viagens/ })
      expect(viagens).toHaveAttribute('aria-selected', 'true')
      expect(viagens).toHaveAttribute('aria-controls', 'dispatch-panel-viagens')
      expect(viagens).toHaveFocus()
    })
    expect(screen.getByRole('tabpanel')).toHaveAttribute('id', 'dispatch-panel-viagens')

    fireEvent.keyDown(list, { key: 'End' })
    await waitFor(() => expect(screen.getByRole('tab', { name: /Desempenho/ })).toHaveAttribute('aria-selected', 'true'))
    expect(screen.getByRole('tabpanel')).toHaveAttribute('id', 'dispatch-panel-desempenho')

    fireEvent.keyDown(list, { key: 'Home' })
    await waitFor(() => expect(screen.getByRole('tab', { name: /Despacho/ })).toHaveAttribute('aria-selected', 'true'))

    fireEvent.keyDown(list, { key: 'ArrowLeft' })
    await waitFor(() => expect(screen.getByRole('tab', { name: /Desempenho/ })).toHaveAttribute('aria-selected', 'true'))
  })

  it('mostra permissão negada na aba Viagens em 403', async () => {
    tripsState = { ...tripsState, data: null, error: { response: { status: 403 } } }
    renderWithProviders(<DispatchPage />)
    fireEvent.click(screen.getByRole('tab', { name: /Viagens/ }))
    expect(await screen.findByText('Sem permissão')).toBeInTheDocument()
  })
})
