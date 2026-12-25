export type DispatchPriority = 'LOW' | 'NORMAL' | 'HIGH' | 'URGENT'

export interface DispatchDemandItem {
  product_codigo: string
  product_name: string
  quantity: number
}

export interface DispatchDelivery {
  id: string
  order_id: string
  tenant_id?: string
  status: string
  version: number
  priority: DispatchPriority | string
  customer_codigo: string
  customer_name: string
  address: {
    street: string
    number: string
    complement: string
    neighborhood: string
    city: string
    state: string
    zip_code: string
    reference: string
    lat: number | null
    lng: number | null
  }
  address_label: string
  latitude: number | null
  longitude: number | null
  has_coordinates: boolean
  driver_id: string | null
  driver_name: string | null
  vehicle_id: string | null
  vehicle_plate: string | null
  scheduled_at: string | null
  created_at: string | null
  assigned_at: string | null
  started_at: string | null
  arrived_at: string | null
  delivered_at: string | null
  failed_at: string | null
  updated_at: string | null
  late: boolean
  delay_minutes: number | null
  waiting_minutes: number | null
  failed_reason: string | null
  failure_notes: string
  notes: string
  demand: DispatchDemandItem[]
  sequence?: number
  timeline?: Array<{
    status?: string
    timestamp?: string
    notes?: string
    actor_type?: string
    metadata?: Record<string, unknown>
  }>
}

export interface DispatchDriverLocation {
  latitude: number
  longitude: number
  accuracy: number | null
  speed: number | null
  bearing: number | null
  timestamp: string | null
  age_seconds: number | null
  is_stale: boolean
}

export interface DispatchDriverStockRow {
  product_codigo: string
  product_name: string
  full_tanks_loaded: number
  empty_tanks_returned: number
  blocked: boolean
  blocked_reason: string | null
  committed: number
}

export interface DispatchVehicleCapacity {
  product_codigo: string
  product_name: string
  unit: string
  max_capacity: number
  loaded: number
  reserved: number
  committed: number
  available: number
}

export interface DispatchVehicle {
  id: string
  plate: string
  model: string | null
  vehicle_type: string
  status: string
  capacity_total: number | null
  capacities: DispatchVehicleCapacity[]
  weight_tracking: boolean
}

export interface DispatchDriver {
  driver_id: string
  name: string
  phone: string
  status: string
  active: boolean
  vehicle_id: string | null
  vehicle: DispatchVehicle | null
  active_deliveries: number
  location: DispatchDriverLocation | null
  stock: DispatchDriverStockRow[]
  stock_tracked: boolean
  stock_blocked: boolean
  stock_blocked_reason: string | null
  available_to_promise: Record<string, number>
}

export interface DispatchAlert {
  id: string
  kind: string
  severity: 'critical' | 'warning' | 'info' | string
  title: string
  message: string
  driver_id: string | null
  delivery_id: string | null
  created_at: string | null
}

export interface DispatchSummary {
  deliveries: {
    total: number
    by_status: Record<string, number>
    pending: number
    active: number
    late: number
    delivered_today: number
    failed_today: number
  }
  drivers: {
    total: number
    available: number
    busy: number
    paused: number
    offline: number
    with_gps: number
    stale_gps: number
  }
}

export interface DispatchDepot {
  latitude: number
  longitude: number
  source: string
  label: string | null
  address: string | null
  precision_m: number | null
  responsible: string | null
  verified_at: string | null
}

export interface DispatchGeoStatus {
  routing: {
    provider: string
    real_routing: boolean
    osrm_configured: boolean
    estimated_only: boolean
    label: string
    reason: string | null
  }
  map: {
    tiles: string
    attribution: string
    viewport: { latitude: number; longitude: number; zoom: number }
    tile_policy: string
  }
  depot: DispatchDepot | null
  depot_configured: boolean
  generated_at: string
  tenant_id: string
}

export interface DispatchBoard {
  generated_at: string
  timezone: string
  weight_tracking: boolean
  summary: DispatchSummary
  unassigned: DispatchDelivery[]
  active: DispatchDelivery[]
  drivers: DispatchDriver[]
  alerts: DispatchAlert[]
}

export interface DispatchTrip {
  id: string
  date: string
  driver_id: string
  driver_name: string
  state: 'ACTIVE' | 'FINISHED' | string
  status: string
  stop_count: number
  completed_stops: number
  failed_stops: number
  active_stops: number
  late_stops: number
  started_at: string | null
  last_updated_at: string | null
  stops: DispatchDelivery[]
}

export interface DispatchTripsResponse {
  generated_at: string
  timezone: string
  date: string
  trips: DispatchTrip[]
  count: number
  total_stops: number
}

export interface PerformanceDayMetrics {
  date: string
  weekday: number
  weekday_label: string
  is_partial: boolean
  is_future: boolean
  delivered: number
  failed: number
  late_delivered: number
  on_time_rate: number | null
  success_rate: number | null
  avg_delay_minutes: number | null
  avg_delivery_minutes: number | null
}

export interface PerformanceDay extends PerformanceDayMetrics {
  previous_week: PerformanceDayMetrics
  previous_week_delivered: number
  previous_week_failed: number
  previous_week_late_delivered: number
  delta_delivered: number
  delta_pct: number | null
}

export interface DispatchPerformance {
  generated_at: string
  timezone: string
  period: { days: number; from: string; to: string }
  totals: {
    delivered: number
    failed: number
    attempted: number
    late_delivered: number
    success_rate: number | null
    on_time_rate: number | null
    avg_delay_minutes: number | null
    avg_delivery_minutes: number | null
    previous_week_delivered: number
    previous_week_failed: number
    previous_week_late_delivered: number
    previous_week_success_rate: number | null
    previous_week_on_time_rate: number | null
    delta_delivered: number
    delta_pct: number | null
  }
  today_vs_last_week: PerformanceDayMetrics & {
    previous_week: PerformanceDayMetrics
    previous_week_date: string
    previous_week_delivered: number
    delta_delivered: number
    delta_pct: number | null
  }
  daily: PerformanceDay[]
  drivers: Array<{
    driver_id: string
    driver_name: string
    active: boolean
    status: string
    delivered: number
    failed: number
    attempted: number
    late_delivered: number
    success_rate: number | null
    on_time_rate: number | null
    avg_delay_minutes: number | null
    avg_minutes: number | null
  }>
  team_availability: {
    snapshot: string
    active_drivers: number
    available: number
    busy: number
    paused: number
    offline: number
    note: string
  }
}
