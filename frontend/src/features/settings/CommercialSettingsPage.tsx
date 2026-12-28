import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  Clock,
  CreditCard,
  History,
  MapPin,
  Package,
  RefreshCw,
  Save,
  Store,
  Truck,
  X,
} from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Textarea } from '@/components/ui/Textarea'
import { Badge } from '@/components/ui/Badge'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { ErrorState } from '@/components/ui/ErrorState'
import { Page, PageHeader, PageTitle, PageActions } from '@/components/layout/Page'
import { apiClient } from '@/lib/api/client'

interface ProductRow {
  codigo: string
  nome: string
  tipo: string
  ativo: boolean
  bloqueado: boolean
  preco: number
  cartao_habilitado: boolean
  preco_cartao_1x: number | null
  preco_cartao_2x: number | null
}

interface DaySchedule {
  label: string
  enabled: boolean
  start: string
  end: string
}

interface PendingDecision {
  key: string
  title: string
  detail: string
}

interface CommercialSettings {
  products: ProductRow[]
  schedule: {
    timezone: string
    weekly_schedule: Record<string, DaySchedule>
  }
  neighborhoods: string[]
  delivery: {
    free_delivery_max_km: number
    above_free_km_fee: number
    water_max_km: number
    delivery_fee_configured: number | null
    minimum_order: number | null
    minimum_order_defined: boolean
    p13_max_distance_defined: boolean
    depot: {
      latitude: number
      longitude: number
      source: string
      label?: string | null
      address?: string | null
      precision_m?: number | null
      declared_source?: string | null
      responsible?: string | null
      verified_at?: string | null
    } | null
    depot_configured: boolean
    route_provider: string
  }
  payments: {
    prepaid: string[]
    on_delivery: string[]
    max_installments: number
    installments_note: string
    active_payment_methods: { code: string; name: string }[]
    debit_credit_price_defined: boolean
    mixed_installments_defined: boolean
  }
  cancellation_policy: string
  blocked_product_terms: string[]
  ordering: {
    orders_enabled_setting: boolean
    block_reason: string | null
    missing_config: string[]
    is_open_now: boolean
    timezone: string
  }
  pending_decisions: PendingDecision[]
}

interface HistoryItem {
  id: string
  action: string
  resource: string
  resource_id: string
  actor_id: string
  timestamp: string | null
  before: unknown
  after: unknown
}

type Section =
  | 'products'
  | 'schedule'
  | 'neighborhoods'
  | 'delivery'
  | 'payments'
  | 'cancellation'
  | 'depot'
  | 'status'

const SECTIONS: { key: Section; label: string }[] = [
  { key: 'products', label: 'Produtos e preços' },
  { key: 'schedule', label: 'Horários' },
  { key: 'neighborhoods', label: 'Bairros' },
  { key: 'delivery', label: 'Entrega e taxas' },
  { key: 'payments', label: 'Pagamentos' },
  { key: 'cancellation', label: 'Política de cancelamento' },
  { key: 'depot', label: 'Origem de roteamento' },
  { key: 'status', label: 'Status do recebimento' },
]

function formatMoney(value: number | null | undefined): string {
  if (value === null || value === undefined) return 'Não configurado'
  return value.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
}

function errorDetail(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string }
    if (first?.msg) return first.msg
  }
  return fallback
}

interface ProductDraft {
  preco: string
  cartao_habilitado: boolean
  preco_cartao_1x: string
  preco_cartao_2x: string
}

function draftFromProduct(product: ProductRow): ProductDraft {
  return {
    preco: String(product.preco),
    cartao_habilitado: product.cartao_habilitado,
    preco_cartao_1x: product.preco_cartao_1x === null ? '' : String(product.preco_cartao_1x),
    preco_cartao_2x: product.preco_cartao_2x === null ? '' : String(product.preco_cartao_2x),
  }
}

export function CommercialSettingsPage() {
  const [data, setData] = useState<CommercialSettings | null>(null)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [section, setSection] = useState<Section>('products')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')

  const [productDrafts, setProductDrafts] = useState<Record<string, ProductDraft>>({})
  const [scheduleDraft, setScheduleDraft] = useState<Record<string, DaySchedule>>({})
  const [neighborhoodDraft, setNeighborhoodDraft] = useState<string[]>([])
  const [neighborhoodInput, setNeighborhoodInput] = useState('')
  const [policyDraft, setPolicyDraft] = useState('')
  const [depotDraft, setDepotDraft] = useState({ latitude: '', longitude: '' })
  const [depotMeta, setDepotMeta] = useState({
    label: '',
    address: '',
    source: '',
    responsible: '',
    verified_at: '',
    precision_m: '',
  })

  const applyData = useCallback((next: CommercialSettings) => {
    setData(next)
    const nextProducts: Record<string, ProductDraft> = {}
    for (const product of next.products) {
      nextProducts[product.codigo] = draftFromProduct(product)
    }
    setProductDrafts(nextProducts)
    setScheduleDraft(JSON.parse(JSON.stringify(next.schedule.weekly_schedule)))
    setNeighborhoodDraft([...next.neighborhoods])
    setPolicyDraft(next.cancellation_policy)
    setDepotDraft({
      latitude: next.delivery.depot ? String(next.delivery.depot.latitude) : '',
      longitude: next.delivery.depot ? String(next.delivery.depot.longitude) : '',
    })
    setDepotMeta({
      label: next.delivery.depot?.label ?? '',
      address: next.delivery.depot?.address ?? '',
      source: next.delivery.depot?.declared_source ?? '',
      responsible: next.delivery.depot?.responsible ?? '',
      verified_at: next.delivery.depot?.verified_at ?? '',
      precision_m:
        next.delivery.depot?.precision_m !== null && next.delivery.depot?.precision_m !== undefined
          ? String(next.delivery.depot.precision_m)
          : '',
    })
  }, [])

  const fetchAll = useCallback(async () => {
    setLoading(true)
    setError(null)
    setNotice('')
    try {
      const [settingsRes, historyRes] = await Promise.all([
        apiClient.get<CommercialSettings>('/settings/commercial'),
        apiClient.get<{ items: HistoryItem[] }>('/settings/commercial/history?limit=30'),
      ])
      applyData(settingsRes.data)
      setHistory(historyRes.data.items ?? [])
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [applyData])

  useEffect(() => {
    fetchAll()
  }, [fetchAll])

  const saveSettings = async (payload: Record<string, unknown>, successMessage: string) => {
    setSaving(true)
    setFormError('')
    setNotice('')
    try {
      const { data: next } = await apiClient.put<CommercialSettings>('/settings/commercial', payload)
      applyData(next)
      setNotice(successMessage)
      const historyRes = await apiClient.get<{ items: HistoryItem[] }>(
        '/settings/commercial/history?limit=30',
      )
      setHistory(historyRes.data.items ?? [])
    } catch (err) {
      setFormError(errorDetail(err, 'Não foi possível salvar a configuração.'))
    } finally {
      setSaving(false)
    }
  }

  const saveProduct = async (product: ProductRow) => {
    const draft = productDrafts[product.codigo]
    if (!draft) return
    const preco = Number(draft.preco)
    if (!Number.isFinite(preco) || preco <= 0) {
      setFormError('Preço inválido: informe um valor maior que zero.')
      return
    }
    const payload: Record<string, unknown> = {
      preco,
      cartao_habilitado: draft.cartao_habilitado,
    }
    if (draft.cartao_habilitado) {
      const oneX = Number(draft.preco_cartao_1x)
      if (!Number.isFinite(oneX) || oneX <= 0) {
        setFormError('Cartão habilitado exige preço de cartão 1x maior que zero.')
        return
      }
      payload.preco_cartao_1x = oneX
      if (draft.preco_cartao_2x.trim() !== '') {
        const twoX = Number(draft.preco_cartao_2x)
        if (!Number.isFinite(twoX) || twoX <= 0) {
          setFormError('Preço total 2x inválido.')
          return
        }
        payload.preco_cartao_2x = twoX
      } else {
        payload.clear_preco_cartao_2x = true
      }
    }
    if (!window.confirm(`Confirmar alteração de preço de ${product.nome} (${product.codigo})?`)) return
    setSaving(true)
    setFormError('')
    setNotice('')
    try {
      await apiClient.put(`/settings/commercial/products/${encodeURIComponent(product.codigo)}`, payload)
      setNotice(`Preço de ${product.nome} atualizado.`)
      const [settingsRes, historyRes] = await Promise.all([
        apiClient.get<CommercialSettings>('/settings/commercial'),
        apiClient.get<{ items: HistoryItem[] }>('/settings/commercial/history?limit=30'),
      ])
      applyData(settingsRes.data)
      setHistory(historyRes.data.items ?? [])
    } catch (err) {
      setFormError(errorDetail(err, 'Não foi possível salvar o preço.'))
    } finally {
      setSaving(false)
    }
  }

  const saveSchedule = async () => {
    if (!window.confirm('Confirmar alteração dos horários de funcionamento?')) return
    const weekly: Record<string, { start: string; end: string } | null> = {}
    for (const [day, cfg] of Object.entries(scheduleDraft)) {
      if (!cfg.enabled) {
        weekly[day] = null
        continue
      }
      if (!cfg.start || !cfg.end) {
        setFormError(`Preencha abertura e fechamento de ${cfg.label}.`)
        return
      }
      if (cfg.start === cfg.end) {
        setFormError(`Abertura e fechamento iguais em ${cfg.label}.`)
        return
      }
      weekly[day] = { start: cfg.start, end: cfg.end }
    }
    await saveSettings({ weekly_schedule: weekly }, 'Horários atualizados.')
  }

  const saveNeighborhoods = async () => {
    if (!window.confirm('Confirmar alteração dos bairros atendidos?')) return
    if (neighborhoodDraft.length === 0) {
      setFormError('Informe ao menos um bairro atendido.')
      return
    }
    await saveSettings({ delivery_neighborhoods: neighborhoodDraft }, 'Bairros atualizados.')
  }

  const savePolicy = async () => {
    if (!window.confirm('Confirmar alteração da política de cancelamento?')) return
    await saveSettings({ cancellation_policy: policyDraft }, 'Política de cancelamento atualizada.')
  }

  const saveDepot = async () => {
    if (!window.confirm('Confirmar coordenadas de origem do roteamento?')) return
    if (depotDraft.latitude.trim() === '' || depotDraft.longitude.trim() === '') {
      setFormError('Informe latitude e longitude juntas.')
      return
    }
    const lat = Number(depotDraft.latitude)
    const lng = Number(depotDraft.longitude)
    if (!Number.isFinite(lat) || !Number.isFinite(lng) || lat < -90 || lat > 90 || lng < -180 || lng > 180) {
      setFormError('Coordenadas fora do intervalo válido.')
      return
    }
    const precisionRaw = depotMeta.precision_m.trim()
    let precision: number | null = null
    if (precisionRaw !== '') {
      precision = Number(precisionRaw)
      if (!Number.isFinite(precision) || precision < 0 || precision > 100000) {
        setFormError('Precisão fora do intervalo (0–100000 m).')
        return
      }
    }
    const text = (value: string) => value.trim() || null
    await saveSettings(
      {
        depot_latitude: lat,
        depot_longitude: lng,
        depot_label: text(depotMeta.label),
        depot_address: text(depotMeta.address),
        depot_source: text(depotMeta.source),
        depot_responsible: text(depotMeta.responsible),
        depot_verified_at: text(depotMeta.verified_at),
        depot_precision_m: precision,
      },
      'Origem de roteamento atualizada. A coordenada só é exibida no mapa quando configurada.',
    )
  }

  const clearDepot = async () => {
    if (!window.confirm('Remover a origem configurada (roteamento por distância fica bloqueado)?')) return
    await saveSettings({ clear_depot: true }, 'Origem de roteamento removida.')
  }

  const hasPendingEdits = useMemo(() => {
    if (!data) return false
    const scheduleChanged = JSON.stringify(scheduleDraft) !== JSON.stringify(data.schedule.weekly_schedule)
    const hoodsChanged = JSON.stringify(neighborhoodDraft) !== JSON.stringify(data.neighborhoods)
    const policyChanged = policyDraft !== data.cancellation_policy
    return scheduleChanged || hoodsChanged || policyChanged
  }, [data, scheduleDraft, neighborhoodDraft, policyDraft])

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }
  if (error || !data) {
    return (
      <ErrorState
        message="Não foi possível carregar as configurações comerciais."
        error={error}
        onRetry={fetchAll}
      />
    )
  }

  return (
    <Page>
      <PageHeader>
        <PageTitle subtitle="Controle comercial do site e dos preços (somente administrador)">
          Configurações comerciais
        </PageTitle>
        <PageActions>
          <Button onClick={fetchAll} variant="outline" aria-label="Recarregar configurações">
            <RefreshCw className="h-4 w-4" />
          </Button>
        </PageActions>
      </PageHeader>

      {notice && (
        <div className="rounded-md border border-green-300 bg-green-50 px-3 py-2 text-sm text-green-800" role="status">
          {notice}
        </div>
      )}
      {formError && (
        <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive" role="alert">
          {formError}
        </div>
      )}

      <div className="flex flex-wrap gap-2 border-b pb-2">
        {SECTIONS.map((item) => (
          <Button
            key={item.key}
            variant={section === item.key ? 'default' : 'ghost'}
            onClick={() => {
              setSection(item.key)
              setFormError('')
            }}
          >
            {item.label}
          </Button>
        ))}
      </div>

      {section === 'products' && (
        <div className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Alterações valem para novos pedidos. Pedidos antigos mantêm o snapshot do valor praticado.
            O P45 é bloqueado obrigatoriamente para novas vendas; termos adicionais podem ser configurados,
            sem apagar o histórico.
          </p>
          {data.products.length === 0 ? (
            <Card>
              <CardContent className="py-8 text-center text-sm text-muted-foreground">
                Nenhum produto cadastrado.
              </CardContent>
            </Card>
          ) : (
            data.products.map((product) => {
              const draft = productDrafts[product.codigo] ?? draftFromProduct(product)
              return (
                <Card key={product.codigo}>
                  <CardHeader>
                    <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                      <Package className="h-4 w-4" />
                      {product.nome} <span className="text-muted-foreground">({product.codigo})</span>
                      {product.bloqueado && <Badge variant="destructive">Bloqueado para novas vendas</Badge>}
                      {!product.ativo && <Badge variant="secondary">Inativo</Badge>}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-3">
                    <div className="grid gap-3 md:grid-cols-2">
                      <label className="text-sm">
                        <span className="text-muted-foreground">Preço normal (R$)</span>
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          value={draft.preco}
                          onChange={(e) =>
                            setProductDrafts({
                              ...productDrafts,
                              [product.codigo]: { ...draft, preco: e.target.value },
                            })
                          }
                        />
                      </label>
                      <label className="flex items-center gap-2 text-sm pt-5">
                        <input
                          type="checkbox"
                          checked={draft.cartao_habilitado}
                          onChange={(e) =>
                            setProductDrafts({
                              ...productDrafts,
                              [product.codigo]: { ...draft, cartao_habilitado: e.target.checked },
                            })
                          }
                        />
                        Aceita cartão (débito/crédito)
                      </label>
                      <label className="text-sm">
                        <span className="text-muted-foreground">Cartão 1x (R$)</span>
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          disabled={!draft.cartao_habilitado}
                          value={draft.preco_cartao_1x}
                          onChange={(e) =>
                            setProductDrafts({
                              ...productDrafts,
                              [product.codigo]: { ...draft, preco_cartao_1x: e.target.value },
                            })
                          }
                        />
                      </label>
                      <label className="text-sm">
                        <span className="text-muted-foreground">Cartão 2x total (R$)</span>
                        <Input
                          type="number"
                          step="0.01"
                          min="0"
                          disabled={!draft.cartao_habilitado}
                          value={draft.preco_cartao_2x}
                          onChange={(e) =>
                            setProductDrafts({
                              ...productDrafts,
                              [product.codigo]: { ...draft, preco_cartao_2x: e.target.value },
                            })
                          }
                        />
                      </label>
                    </div>
                    <div className="flex gap-2">
                      <Button disabled={saving} onClick={() => saveProduct(product)}>
                        <Save className="h-4 w-4 mr-1" /> Salvar preço
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={saving}
                        onClick={() =>
                          setProductDrafts({ ...productDrafts, [product.codigo]: draftFromProduct(product) })
                        }
                      >
                        <X className="h-4 w-4 mr-1" /> Cancelar
                      </Button>
                    </div>
                  </CardContent>
                </Card>
              )
            })
          )}
        </div>
      )}

      {section === 'schedule' && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Clock className="h-4 w-4" /> Horários de funcionamento
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Fuso: {data.schedule.timezone}. Dia desabilitado fica fechado. Formato 24h (HH:MM).
            </p>
            {Object.entries(scheduleDraft).map(([day, cfg]) => (
              <div key={day} className="grid items-center gap-2 md:grid-cols-4">
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={cfg.enabled}
                    onChange={(e) =>
                      setScheduleDraft({
                        ...scheduleDraft,
                        [day]: { ...cfg, enabled: e.target.checked },
                      })
                    }
                  />
                  {cfg.label}
                </label>
                <Input
                  type="time"
                  aria-label={`Abertura ${cfg.label}`}
                  disabled={!cfg.enabled}
                  value={cfg.start}
                  onChange={(e) =>
                    setScheduleDraft({ ...scheduleDraft, [day]: { ...cfg, start: e.target.value } })
                  }
                />
                <Input
                  type="time"
                  aria-label={`Fechamento ${cfg.label}`}
                  disabled={!cfg.enabled}
                  value={cfg.end}
                  onChange={(e) => setScheduleDraft({ ...scheduleDraft, [day]: { ...cfg, end: e.target.value } })}
                />
              </div>
            ))}
            <div className="flex gap-2">
              <Button disabled={saving} onClick={saveSchedule}>
                <Save className="h-4 w-4 mr-1" /> Salvar horários
              </Button>
              <Button
                variant="ghost"
                disabled={saving}
                onClick={() => setScheduleDraft(JSON.parse(JSON.stringify(data.schedule.weekly_schedule)))}
              >
                <X className="h-4 w-4 mr-1" /> Cancelar
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {section === 'neighborhoods' && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <MapPin className="h-4 w-4" /> Bairros atendidos
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              Ajuste a lista e adicione bairros futuros. Pedidos antigos preservam o endereço registrado.
            </p>
            <div className="space-y-2">
              {neighborhoodDraft.map((name, index) => (
                <div key={`${name}-${index}`} className="flex items-center gap-2">
                  <Input
                    value={name}
                    aria-label={`Bairro ${index + 1}`}
                    onChange={(e) => {
                      const next = [...neighborhoodDraft]
                      next[index] = e.target.value
                      setNeighborhoodDraft(next)
                    }}
                  />
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remover bairro ${name}`}
                    onClick={() => setNeighborhoodDraft(neighborhoodDraft.filter((_, i) => i !== index))}
                  >
                    <X className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              <Input
                placeholder="Novo bairro"
                value={neighborhoodInput}
                onChange={(e) => setNeighborhoodInput(e.target.value)}
                className="max-w-xs"
              />
              <Button
                variant="outline"
                onClick={() => {
                  const name = neighborhoodInput.trim()
                  if (!name) return
                  setNeighborhoodDraft([...neighborhoodDraft, name])
                  setNeighborhoodInput('')
                }}
              >
                Adicionar
              </Button>
            </div>
            <div className="flex gap-2">
              <Button disabled={saving} onClick={saveNeighborhoods}>
                <Save className="h-4 w-4 mr-1" /> Salvar bairros
              </Button>
              <Button variant="ghost" disabled={saving} onClick={() => setNeighborhoodDraft([...data.neighborhoods])}>
                <X className="h-4 w-4 mr-1" /> Cancelar
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {section === 'delivery' && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Truck className="h-4 w-4" /> Entrega e taxas
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p>
              Até {data.delivery.free_delivery_max_km} km (inclusive):{' '}
              <strong>{formatMoney(0)}</strong>
            </p>
            <p>
              Acima de {data.delivery.free_delivery_max_km} km:{' '}
              <strong>{formatMoney(data.delivery.above_free_km_fee)}</strong> fixos por pedido
            </p>
            <p>
              Água: permitida até {data.delivery.water_max_km} km (inclusive); acima disso é bloqueada e,
              em pedido misto, só a água é removida.
            </p>
            <div>
              Distância máxima do P13: <Badge variant="secondary">Não definida</Badge>
            </div>
            <div>
              Pedido mínimo:{' '}
              {data.delivery.minimum_order_defined ? (
                <strong>{formatMoney(data.delivery.minimum_order)}</strong>
              ) : (
                <Badge variant="secondary">Não definido</Badge>
              )}
            </div>
            <div>
              Origem de roteamento:{' '}
              {data.delivery.depot_configured ? (
                <Badge variant="success">Configurada</Badge>
              ) : (
                <Badge variant="destructive">Pendente</Badge>
              )}
            </div>
            <p>Provedor de rotas: {data.delivery.route_provider}</p>
            <p className="text-muted-foreground">
              Taxa configurada na chave legada: {formatMoney(data.delivery.delivery_fee_configured)}.
            </p>
          </CardContent>
        </Card>
      )}

      {section === 'payments' && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <CreditCard className="h-4 w-4" /> Pagamentos
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p>
              Antecipado: <strong>{data.payments.prepaid.join(', ')}</strong>
            </p>
            <p>
              Na entrega: <strong>{data.payments.on_delivery.join(', ')}</strong>
            </p>
            <p>
              Parcelamento: crédito em até {data.payments.max_installments}x. {data.payments.installments_note}
            </p>
            <div className="rounded-md border border-amber-300 bg-amber-50 p-3 text-amber-900">
              <p className="flex items-center gap-2 font-medium">
                <AlertTriangle className="h-4 w-4" /> Condições ainda não definidas
              </p>
              <ul className="mt-1 list-disc pl-5">
                <li>Preço diferenciado entre débito e crédito: não definido</li>
                <li>Parcelamento em compra mista: não definido</li>
              </ul>
            </div>
            <p>
              Métodos ativos no cadastro:{' '}
              {data.payments.active_payment_methods.length === 0
                ? 'Nenhum método ativo'
                : data.payments.active_payment_methods.map((m) => `${m.name} (${m.code})`).join(', ')}
            </p>
          </CardContent>
        </Card>
      )}

      {section === 'cancellation' && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Política de cancelamento</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <Textarea
              rows={5}
              value={policyDraft}
              onChange={(e) => setPolicyDraft(e.target.value)}
              placeholder="Texto informativo exibido ao cliente antes de finalizar o pedido."
            />
            <div className="flex gap-2">
              <Button disabled={saving} onClick={savePolicy}>
                <Save className="h-4 w-4 mr-1" /> Salvar política
              </Button>
              <Button variant="ghost" disabled={saving} onClick={() => setPolicyDraft(data.cancellation_policy)}>
                <X className="h-4 w-4 mr-1" /> Cancelar
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {section === 'depot' && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <MapPin className="h-4 w-4" /> Origem de roteamento
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">
              As coordenadas oficiais do depósito ainda não foram fornecidas. Informe somente quando
              confirmadas pelo responsável; sem origem o cálculo de frete por rota real fica bloqueado e
              nenhuma coordenada é presumida.
            </p>
            <div className="text-sm">
              Estado atual:{' '}
              {data.delivery.depot_configured ? (
                <Badge variant="success">
                  Configurada ({data.delivery.depot?.latitude}, {data.delivery.depot?.longitude})
                </Badge>
              ) : (
                <Badge variant="destructive">Não configurada (pendente)</Badge>
              )}
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <label className="text-sm">
                <span className="text-muted-foreground">Latitude</span>
                <Input
                  type="number"
                  step="0.000001"
                  value={depotDraft.latitude}
                  onChange={(e) => setDepotDraft({ ...depotDraft, latitude: e.target.value })}
                />
              </label>
              <label className="text-sm">
                <span className="text-muted-foreground">Longitude</span>
                <Input
                  type="number"
                  step="0.000001"
                  value={depotDraft.longitude}
                  onChange={(e) => setDepotDraft({ ...depotDraft, longitude: e.target.value })}
                />
              </label>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <label className="text-sm">
                <span className="text-muted-foreground">Nome do depósito (opcional)</span>
                <Input
                  value={depotMeta.label}
                  placeholder="Ex.: Depósito principal"
                  onChange={(e) => setDepotMeta({ ...depotMeta, label: e.target.value })}
                />
              </label>
              <label className="text-sm">
                <span className="text-muted-foreground">Endereço confirmado (opcional)</span>
                <Input
                  value={depotMeta.address}
                  placeholder="Endereço validado pelo proprietário"
                  onChange={(e) => setDepotMeta({ ...depotMeta, address: e.target.value })}
                />
              </label>
              <label className="text-sm">
                <span className="text-muted-foreground">Origem da confirmação (opcional)</span>
                <Input
                  value={depotMeta.source}
                  placeholder="Ex.: confirmacao_proprietario"
                  onChange={(e) => setDepotMeta({ ...depotMeta, source: e.target.value })}
                />
              </label>
              <label className="text-sm">
                <span className="text-muted-foreground">Responsável pela confirmação (opcional)</span>
                <Input
                  value={depotMeta.responsible}
                  placeholder="Nome ou função de quem confirmou"
                  onChange={(e) => setDepotMeta({ ...depotMeta, responsible: e.target.value })}
                />
              </label>
              <label className="text-sm">
                <span className="text-muted-foreground">Confirmado em ISO 8601 (opcional)</span>
                <Input
                  value={depotMeta.verified_at}
                  placeholder="2026-12-25T12:00:00-03:00"
                  onChange={(e) => setDepotMeta({ ...depotMeta, verified_at: e.target.value })}
                />
              </label>
              <label className="text-sm">
                <span className="text-muted-foreground">Precisão em metros (opcional)</span>
                <Input
                  type="number"
                  min={0}
                  max={100000}
                  step="1"
                  value={depotMeta.precision_m}
                  placeholder="Ex.: 15"
                  onChange={(e) => setDepotMeta({ ...depotMeta, precision_m: e.target.value })}
                />
              </label>
            </div>
            <p className="text-xs text-muted-foreground">
              Esses metadados registram quem confirmou a coordenada oficial. Eles não são inferidos
              e não movem o ponto: o marcador do depósito só aparece na Central de Despacho com a
              coordenada salva acima.
            </p>
            <div className="flex gap-2">
              <Button disabled={saving} onClick={saveDepot}>
                <Save className="h-4 w-4 mr-1" /> Salvar origem
              </Button>
              <Button
                variant="ghost"
                disabled={saving}
                onClick={() => {
                  setDepotDraft({
                    latitude: data.delivery.depot ? String(data.delivery.depot.latitude) : '',
                    longitude: data.delivery.depot ? String(data.delivery.depot.longitude) : '',
                  })
                  setDepotMeta({
                    label: data.delivery.depot?.label ?? '',
                    address: data.delivery.depot?.address ?? '',
                    source: data.delivery.depot?.declared_source ?? '',
                    responsible: data.delivery.depot?.responsible ?? '',
                    verified_at: data.delivery.depot?.verified_at ?? '',
                    precision_m:
                      data.delivery.depot?.precision_m !== null &&
                      data.delivery.depot?.precision_m !== undefined
                        ? String(data.delivery.depot.precision_m)
                        : '',
                  })
                }}
              >
                <X className="h-4 w-4 mr-1" /> Cancelar
              </Button>
              {data.delivery.depot_configured && (
                <Button variant="destructive" disabled={saving} onClick={clearDepot}>
                  Remover origem
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {section === 'status' && (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Store className="h-4 w-4" /> Status do recebimento de pedidos
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <div>
                Recebimento configurado:{' '}
                <Badge variant={data.ordering.orders_enabled_setting ? 'success' : 'secondary'}>
                  {data.ordering.orders_enabled_setting ? 'Ligado' : 'Desligado'}
                </Badge>
              </div>
              <div>
                Loja aberta agora: <Badge variant={data.ordering.is_open_now ? 'success' : 'secondary'}>{data.ordering.is_open_now ? 'Aberta' : 'Fechada'}</Badge>{' '}
                (fuso {data.ordering.timezone})
              </div>
              <p>
                Motivo de bloqueio:{' '}
                {data.ordering.block_reason ?? 'Nenhum — operação liberada pelas regras configuradas.'}
              </p>
              {data.ordering.missing_config.length > 0 && (
                <div>
                  <p className="font-medium">Configurações obrigatórias ausentes:</p>
                  <ul className="list-disc pl-5">
                    {data.ordering.missing_config.map((key) => (
                      <li key={key}>{key}</li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="text-muted-foreground">
                Esta tela apenas consulta o estado; ligar/desligar pedidos é uma ação separada e não é
                alterada automaticamente.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <AlertTriangle className="h-4 w-4" /> Decisões comerciais pendentes
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="space-y-2 text-sm">
                {data.pending_decisions.map((item) => (
                  <li key={item.key}>
                    <span className="font-medium">{item.title}:</span> {item.detail}
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <History className="h-4 w-4" /> Histórico de alterações
              </CardTitle>
            </CardHeader>
            <CardContent>
              {history.length === 0 ? (
                <p className="text-sm text-muted-foreground">Nenhuma alteração registrada.</p>
              ) : (
                <ul className="space-y-2 text-sm">
                  {history.map((item) => (
                    <li key={item.id} className="border-b pb-2 last:border-b-0">
                      <p className="font-medium">
                        {item.action === 'COMMERCIAL_PRODUCT_UPDATED' ? 'Produto' : 'Configuração'}{' '}
                        {item.resource_id}
                      </p>
                      <p className="text-muted-foreground">
                        {item.timestamp ? new Date(item.timestamp + 'Z').toLocaleString('pt-BR') : ''} ·{' '}
                        {item.actor_id}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {hasPendingEdits && (
        <p className="text-xs text-muted-foreground">
          Há alterações não salvas em outra seção. Salve ou cancele antes de sair.
        </p>
      )}
    </Page>
  )
}
