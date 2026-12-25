import { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { MapPin } from 'lucide-react'
import type { DriverLocationUpdate, OptimizedRoute } from '@/lib/tracking'

/**
 * DriverMap — mapa do operador com a posição dos entregadores (F1b).
 *
 * Leaflet + tiles OSM (sem API key — decisão do dono 16/09). Usado nas
 * páginas Entregas e Motoristas via prop `locations`:
 *
 * - Todos os entregadores com posição aparecem.
 * - Marcador cinza quando `is_stale` (posição antiga, >5min no backend).
 * - Popup com nome/idade da posição.
 * - Sem coordenadas em logs/telemetria (LGPD).
 *
 * A posição chega por polling no pai (React Query refetchInterval 30s);
 * este componente é puramente visual e re-renderiza os marcadores quando
 * os dados mudam.
 */

export interface DriverMapPoint {
  driver_id: string
  name?: string
  latitude: number
  longitude: number
  accuracy?: number | null
  speed?: number | null
  timestamp: string
  is_stale: boolean
  age_seconds?: number
  /** Fase 7.5: distância percorrida hoje (km), quando o backend informar. */
  today_distance_km?: number
}

export interface MapDestination {
  latitude: number
  longitude: number
  /** Rótulo do ETA (ex.: "12 min") mostrado no popup do destino. */
  etaLabel?: string
  /**
   * Parte 1 (fix 5): `"default"` significa velocidade média estimada, não
   * medida — o rótulo ganha `~` para não vender precisão que não existe.
   */
  speedSource?: 'history' | 'default'
  /**
   * Entregador a quem o destino pertence. É a origem da linha tracejada: sem
   * isto o mapa escolhia a **primeira** posição da lista e a linha saía de um
   * ponto de 30 min atrás.
   */
  driverId?: string
}

export interface MapStopMarker {
  delivery_id: string
  latitude: number
  longitude: number
  sequence: number
  label?: string
  status?: string
}

/** Coordenada oficial do depósito (só existe quando configurada pelo proprietário). */
export interface MapDepotMarker {
  latitude: number
  longitude: number
  label?: string | null
  address?: string | null
  source?: string | null
}

export interface MapViewport {
  latitude: number
  longitude: number
  zoom?: number
}

interface DriverMapProps {
  points: DriverMapPoint[]
  /** Altura do mapa (classe Tailwind no container). Default: h-72. */
  className?: string
  /**
   * Fase 7.1: destino (endereço da entrega em rota). Desenha a **linha
   * tracejada** do entregador até o endereço do último ponto conhecido.
   */
  destination?: MapDestination
  /**
   * Fase 6: trajetos por entregador (`driver_id` → pontos ordenados). Desenha a
   * polyline do trecho recente; atualizado incrementalmente pelo WebSocket.
   */
  trails?: Record<string, DriverLocationUpdate[]>
  /**
   * Fase 8: rota otimizada do entregador selecionado. Desenha a polyline da
   * sequência com marcadores numerados (pontos de parada).
   */
  optimizedRoute?: OptimizedRoute | null
  /**
   * Central de Despacho: paradas ativas no mapa (mesmas coordenadas da lista).
   * Desenha marcadores numerados na ordem da viagem.
   */
  stopMarkers?: MapStopMarker[]
  /** Central de Despacho: coordenada oficial do depósito, quando configurada. */
  depot?: MapDepotMarker | null
  /** Enquadramento inicial (região operacional), não é marcador. */
  viewport?: MapViewport | null
  /** Central de Despacho: centraliza/seguir o entregador selecionado. */
  focus?: { latitude: number; longitude: number; zoom?: number } | null
}

/** Marcador circular: verde (fresco) / cinza (stale). */
function createDotIcon(stale: boolean): L.DivIcon {
  const color = stale ? '#9ca3af' : '#16a34a'
  return L.divIcon({
    className: 'gasflow-driver-dot',
    html: `<span style="display:block;width:16px;height:16px;border-radius:9999px;background:${color};border:3px solid white;box-shadow:0 1px 4px rgba(0,0,0,.4);"></span>`,
    iconSize: [16, 16],
    iconAnchor: [8, 8],
    popupAnchor: [0, -10],
  })
}

function ageLabel(ageSeconds?: number): string {
  if (ageSeconds === undefined) return 'agora'
  if (ageSeconds < 60) return `${ageSeconds}s atrás`
  const minutes = Math.floor(ageSeconds / 60)
  if (minutes < 60) return `${minutes}min atrás`
  return `${Math.floor(minutes / 60)}h atrás`
}

export function DriverMap({ points, className = 'h-72', trails, destination, optimizedRoute, stopMarkers, depot, viewport, focus }: DriverMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layerRef = useRef<L.LayerGroup | null>(null)
  const lastBoundsKeyRef = useRef('')
  const lastFocusKeyRef = useRef('')
  const validStopMarkers = (stopMarkers ?? []).filter(
    (s) => Number.isFinite(s.latitude) && Number.isFinite(s.longitude)
  )
  const validDepot =
    depot && Number.isFinite(depot.latitude) && Number.isFinite(depot.longitude) ? depot : null
  const showMap = points.length > 0 || validStopMarkers.length > 0 || validDepot !== null

  // Cria o mapa uma única vez (e quando o container passa a existir depois de
  // um estado vazio — antes o efeito rodava sem ref e nunca reinicializava).
  useEffect(() => {
    if (!showMap || !containerRef.current || mapRef.current) return
    const map = L.map(containerRef.current, {
      // Enquadramento da região operacional (Belém/Icoaraci). Não é marcador:
      // o marcador de depósito só existe quando há coordenada oficial.
      center: [viewport?.latitude ?? -1.299, viewport?.longitude ?? -48.48],
      zoom: viewport?.zoom ?? 13,
      zoomControl: true,
      attributionControl: true,
    })
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map)
    layerRef.current = L.layerGroup().addTo(map)
    mapRef.current = map
    lastBoundsKeyRef.current = ''
    lastFocusKeyRef.current = ''
    return () => {
      map.remove()
      mapRef.current = null
      layerRef.current = null
    }
  }, [showMap])

  // Re-renderiza marcadores quando os pontos mudam.
  useEffect(() => {
    const map = mapRef.current
    const layer = layerRef.current
    if (!map || !layer) return

    layer.clearLayers()
    const valid = points.filter((p) => Number.isFinite(p.latitude) && Number.isFinite(p.longitude))

    for (const p of valid) {
      const label = p.name || p.driver_id
      L.marker([p.latitude, p.longitude], { icon: createDotIcon(p.is_stale) })
        .bindPopup(
          `<strong>${escapeHtml(label)}</strong><br/>${p.is_stale ? 'Posição antiga' : 'Em movimento'} · ${ageLabel(p.age_seconds)}${typeof p.today_distance_km === 'number' ? `<br/>Hoje: ${p.today_distance_km.toFixed(1)} km` : ''}`
        )
        .addTo(layer)
    }

    // Fase 6: polyline do trajeto recente (mesmo trajeto = 1 origem de dados,
    // sem re-render do mapa inteiro — só a LayerGroup é reescrita).
    for (const trail of Object.values(trails ?? {})) {
      const path = trail
        .filter((p) => Number.isFinite(p.latitude) && Number.isFinite(p.longitude))
        .map((p) => [p.latitude, p.longitude] as [number, number])
      if (path.length < 2) continue
      L.polyline(path, { color: '#16a34a', weight: 3, opacity: 0.7 }).addTo(layer)
    }

    // Fase 7.1: linha tracejada até o endereço da entrega em rota.
    if (destination && valid.length > 0) {
      const origin =
        (destination.driverId
          ? valid.find((p) => p.driver_id === destination.driverId)
          : undefined) ?? valid[valid.length - 1]!
      L.polyline(
        [
          [origin.latitude, origin.longitude],
          [destination.latitude, destination.longitude],
        ],
        { color: '#f59e0b', weight: 3, dashArray: '6 6' }
      ).addTo(layer)
      L.marker([destination.latitude, destination.longitude], { icon: createDotIcon(false) })
        .bindPopup(
          `<strong>Destino</strong>${formatEtaLine(destination)}`
        )
        .addTo(layer)
    }

    // Fase 8: polyline da sequência otimizada (azul, com marcadores numerados).
    if (optimizedRoute && optimizedRoute.geometry && optimizedRoute.geometry.length >= 2) {
      const path = optimizedRoute.geometry
        .filter(([lat, lng]) => Number.isFinite(lat) && Number.isFinite(lng))
        .map(([lat, lng]) => [lat, lng] as [number, number])
      if (path.length >= 2) {
        L.polyline(path, { color: '#2563eb', weight: 4, opacity: 0.8 }).addTo(layer)
        // Marcadores numerados: 1 = origem (entregador), 2..N = pontos de parada.
        const numberedIcon = (n: number) =>
          L.divIcon({
            className: 'gasflow-route-number',
            html: `<span style="display:flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;background:#2563eb;color:white;font-size:11px;font-weight:700;border:2px solid white;box-shadow:0 1px 3px rgba(0,0,0,.3);">${n}</span>`,
            iconSize: [22, 22],
            iconAnchor: [11, 11],
            popupAnchor: [0, -14],
          })
        for (let i = 0; i < path.length; i++) {
          const pt = path[i]
          if (!pt) continue
          L.marker(pt, { icon: numberedIcon(i + 1) })
            .bindPopup(`<strong>Parada ${i + 1}</strong>`)
            .addTo(layer)
        }
      }
    }

    // Central de Despacho: paradas ordenadas com coordenadas reais.
    if (validStopMarkers.length > 0) {
      const stopIcon = (n: number) =>
        L.divIcon({
          className: 'gasflow-dispatch-stop',
          html: `<span style="display:flex;align-items:center;justify-content:center;width:22px;height:22px;border-radius:50%;background:#ff6b00;color:#101114;font-size:11px;font-weight:700;border:2px solid #f4f4f4;box-shadow:0 1px 3px rgba(0,0,0,.4);">${n}</span>`,
          iconSize: [22, 22],
          iconAnchor: [11, 11],
          popupAnchor: [0, -14],
        })
      const ordered = [...validStopMarkers].sort((a, b) => a.sequence - b.sequence)
      for (const stop of ordered) {
        L.marker([stop.latitude, stop.longitude], { icon: stopIcon(stop.sequence) })
          .bindPopup(`<strong>Parada ${stop.sequence}</strong><br/>${escapeHtml(stop.label || stop.delivery_id)}`)
          .addTo(layer)
      }
    }

    // Central de Despacho: depósito só quando há coordenada oficial configurada.
    if (validDepot) {
      const depotIcon = L.divIcon({
        className: 'gasflow-dispatch-depot',
        html: '<span style="display:flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:6px;background:#101114;color:#f4f4f4;font-size:11px;font-weight:700;border:2px solid #f5b52e;box-shadow:0 1px 3px rgba(0,0,0,.45);">DEP</span>',
        iconSize: [24, 24],
        iconAnchor: [12, 12],
        popupAnchor: [0, -14],
      })
      const depotLabel = validDepot.label || 'Depósito'
      const depotLines = [
        `<strong>${escapeHtml(depotLabel)}</strong>`,
        validDepot.address ? escapeHtml(validDepot.address) : '',
        validDepot.source === 'env' ? 'Origem: variável de ambiente' : 'Origem: configurações comerciais',
      ].filter(Boolean)
      L.marker([validDepot.latitude, validDepot.longitude], { icon: depotIcon })
        .bindPopup(depotLines.join('<br/>'))
        .addTo(layer)
    }

    // Enquadramento: só refaz o fitBounds quando o conjunto de marcadores
    // muda (ex.: filtro de entregador ou novas paradas) — atualizações de GPS
    // do mesmo entregador não podem resetar o pan/zoom manual do operador.
    const fitCoords: Array<[number, number]> = [
      ...valid.map((p) => [p.latitude, p.longitude] as [number, number]),
      ...validStopMarkers.map((s) => [s.latitude, s.longitude] as [number, number]),
      ...(validDepot ? ([[validDepot.latitude, validDepot.longitude]] as Array<[number, number]>) : []),
    ]
    const boundsKey = [
      valid.length > 0 ? `p:${valid.map((p) => p.driver_id).sort().join(',')}` : '',
      validStopMarkers.length > 0
        ? `s:${validStopMarkers.map((s) => `${s.delivery_id}:${s.sequence}`).sort().join(',')}`
        : '',
      validDepot ? `d:${validDepot.latitude},${validDepot.longitude}` : '',
    ]
      .filter(Boolean)
      .join('|')
    if (boundsKey && boundsKey !== lastBoundsKeyRef.current && fitCoords.length > 0) {
      lastBoundsKeyRef.current = boundsKey
      const bounds = L.latLngBounds(fitCoords)
      map.fitBounds(bounds.pad(0.25), { maxZoom: 15 })
    }
  }, [points, trails, destination, optimizedRoute, stopMarkers, depot])

  // Foco/seguir entregador: centraliza apenas quando o alvo muda, para não
  // sobrescrever o pan/zoom manual a cada atualização de posição.
  const focusLat = focus?.latitude
  const focusLng = focus?.longitude
  const focusZoom = focus?.zoom ?? 15
  const focusKey =
    focus && Number.isFinite(focusLat) && Number.isFinite(focusLng)
      ? `${focusLat}:${focusLng}:${focusZoom}`
      : ''
  useEffect(() => {
    const map = mapRef.current
    if (!map || focusKey === '' || focusLat === undefined || focusLng === undefined) return
    if (lastFocusKeyRef.current === focusKey) return
    lastFocusKeyRef.current = focusKey
    map.setView([focusLat, focusLng], focusZoom)
  }, [showMap, focusKey, focusLat, focusLng, focusZoom])

  if (!showMap) {
    return (
      <div className={`${className} flex items-center justify-center rounded-lg border border-border bg-muted/30`}>
        <div className="text-center text-muted-foreground">
          <MapPin className="mx-auto mb-2 h-6 w-6 opacity-50" />
          <p className="text-sm">Nenhuma posição de entregador ainda.</p>
          <p className="text-xs">O mapa mostra o GPS quando o entregador ligar o rastreio.</p>
        </div>
      </div>
    )
  }

  return <div ref={containerRef} className={`${className} z-0 rounded-lg border border-border`} aria-label="Mapa de entregadores" />
}

/**
 * Linha do popup do destino. `speedSource="default"` é estimativa por
 * velocidade média → `~12 min` deixa isso explícito para o operador.
 */
function formatEtaLine(destination: MapDestination): string {
  if (!destination.etaLabel) return ''
  const prefix = destination.speedSource === 'default' ? '~' : ''
  const source = destination.speedSource === 'default' ? ' (estimado)' : ''
  return `<br/>Chega em ${prefix}${escapeHtml(destination.etaLabel)}${source}`
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c)
}
