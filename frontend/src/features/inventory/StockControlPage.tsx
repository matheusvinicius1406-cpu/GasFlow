import { useCallback, useEffect, useState } from 'react'
import { ClipboardList, RotateCcw } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Badge } from '@/components/ui/Badge'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { ErrorState } from '@/components/ui/ErrorState'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/Tabs'
import { apiClient } from '@/lib/api/client'

interface ConferenceItem {
  product_codigo: string
  registered_quantity: number
  physical_quantity: number
  reserved_quantity: number
  in_transit_quantity: number
  divergence: number
  reason?: string | null
}

interface Conference {
  id: number
  kind: string
  status: string
  created_by?: string | null
  confirmed_by?: string | null
  items: ConferenceItem[]
}

interface StockReturn {
  id: number
  order_codigo?: string | null
  product_codigo: string
  quantity: number
  status: string
  reason?: string | null
  destination?: string | null
}

export function StockControlPage() {
  const [conferences, setConferences] = useState<Conference[]>([])
  const [returns, setReturns] = useState<StockReturn[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<unknown>(null)
  const [toast, setToast] = useState<string | null>(null)

  const [kind, setKind] = useState('OPENING')
  const [productCode, setProductCode] = useState('')
  const [physical, setPhysical] = useState('')
  const [reason, setReason] = useState('')

  const [retProduct, setRetProduct] = useState('')
  const [retQty, setRetQty] = useState('')
  const [retReason, setRetReason] = useState('')

  const notify = (msg: string) => {
    setToast(msg)
    window.setTimeout(() => setToast(null), 4000)
  }

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [c, r] = await Promise.all([
        apiClient.get<{ items: Conference[] }>('/inventory/conferences'),
        apiClient.get<{ items: StockReturn[] }>('/inventory/returns'),
      ])
      setConferences(c.data.items)
      setReturns(r.data.items)
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const createConference = async () => {
    try {
      await apiClient.post('/inventory/conferences', {
        kind,
        items: [{ product_codigo: productCode.trim(), physical_quantity: parseInt(physical || '0', 10) }],
      })
      setProductCode('')
      setPhysical('')
      notify('Conferência registrada como rascunho.')
      load()
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      notify(typeof detail === 'string' ? detail : 'Falha ao criar conferência.')
    }
  }

  const confirmConference = async (c: Conference) => {
    const itemReasons: Record<string, string> = {}
    if (!reason.trim() && c.items.some((i) => i.divergence !== 0)) {
      notify('Informe o motivo da divergência antes de confirmar.')
      return
    }
    for (const item of c.items) itemReasons[item.product_codigo] = reason.trim()
    try {
      await apiClient.post(`/inventory/conferences/${c.id}/confirm`, { item_reasons: itemReasons })
      setReason('')
      notify('Conferência confirmada e ajuste auditado.')
      load()
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      notify(typeof detail === 'string' ? detail : 'Falha ao confirmar conferência.')
    }
  }

  const createReturn = async () => {
    try {
      await apiClient.post('/inventory/returns', {
        product_codigo: retProduct.trim(),
        quantity: parseInt(retQty || '0', 10),
        reason: retReason || undefined,
      })
      setRetProduct('')
      setRetQty('')
      setRetReason('')
      notify('Devolução registrada como pendente de inspeção (não vendável).')
      load()
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      notify(typeof detail === 'string' ? detail : 'Falha ao registrar devolução.')
    }
  }

  const inspect = async (r: StockReturn, decision: 'APPROVED' | 'REJECTED') => {
    const inspectionReason = window.prompt(
      decision === 'APPROVED' ? 'Motivo/observação da aprovação' : 'Motivo da rejeição (obrigatório)'
    )
    if (inspectionReason === null) return
    try {
      await apiClient.post(`/inventory/returns/${r.id}/inspect`, {
        decision,
        reason: inspectionReason || undefined,
        destination: decision === 'REJECTED' ? 'descarte' : undefined,
      })
      notify(decision === 'APPROVED' ? 'Devolução aprovada.' : 'Devolução rejeitada.')
      load()
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      notify(typeof detail === 'string' ? detail : 'Falha ao inspecionar devolução.')
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }
  if (error) return <ErrorState error={error} message="Não foi possível carregar conferências e devoluções." onRetry={load} />

  return (
    <div className="space-y-4">
      <div>
        <h1 className="flex items-center gap-2 text-xl font-semibold">
          <ClipboardList className="h-6 w-6" /> Conferências e devoluções
        </h1>
        <p className="text-sm text-muted-foreground">
          Conferência de abertura/fechamento com divergência justificada e devoluções pendentes de inspeção.
        </p>
      </div>

      <Tabs defaultValue="conferences">
        <TabsList>
          <TabsTrigger value="conferences">Conferências</TabsTrigger>
          <TabsTrigger value="returns">Devoluções</TabsTrigger>
        </TabsList>

        <TabsContent value="conferences" className="space-y-4">
          <Card>
            <CardHeader><CardTitle className="text-base">Nova conferência</CardTitle></CardHeader>
            <CardContent className="flex flex-wrap items-end gap-2">
              <select
                aria-label="Tipo de conferência"
                className="h-10 rounded-md border border-border bg-background px-3 text-sm"
                value={kind}
                onChange={(e) => setKind(e.target.value)}
              >
                <option value="OPENING">Abertura</option>
                <option value="CLOSING">Fechamento</option>
              </select>
              <Input placeholder="Código do produto" value={productCode} onChange={(e) => setProductCode(e.target.value)} className="w-44" />
              <Input placeholder="Contagem física" type="number" value={physical} onChange={(e) => setPhysical(e.target.value)} className="w-40" />
              <Button onClick={createConference} disabled={!productCode || physical === ''}>Registrar rascunho</Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">Histórico ({conferences.length})</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              <Input placeholder="Motivo da divergência (usado ao confirmar)" value={reason} onChange={(e) => setReason(e.target.value)} />
              {conferences.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma conferência registrada.</p>}
              {conferences.map((c) => (
                <div key={c.id} className="rounded-lg border border-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant="outline">{c.kind === 'OPENING' ? 'Abertura' : 'Fechamento'}</Badge>
                      <Badge variant={c.status === 'CONFIRMED' ? 'success' : 'warning'}>{c.status}</Badge>
                      <span className="text-sm text-muted-foreground">#{c.id}</span>
                    </div>
                    {c.status !== 'CONFIRMED' && (
                      <Button size="sm" onClick={() => confirmConference(c)}>Confirmar</Button>
                    )}
                  </div>
                  <div className="mt-2 space-y-1 text-sm">
                    {c.items.map((i) => (
                      <div key={i.product_codigo} className="flex flex-wrap gap-3 text-muted-foreground">
                        <span className="font-medium text-foreground">{i.product_codigo}</span>
                        <span>Registrado {i.registered_quantity}</span>
                        <span>Físico {i.physical_quantity}</span>
                        <span>Reservado {i.reserved_quantity}</span>
                        <span>Trânsito {i.in_transit_quantity}</span>
                        <span className={i.divergence !== 0 ? 'font-semibold text-warning' : ''}>
                          Divergência {i.divergence}
                        </span>
                        {i.reason && <span>Motivo: {i.reason}</span>}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="returns" className="space-y-4">
          <Card>
            <CardHeader><CardTitle className="text-base">Registrar devolução</CardTitle></CardHeader>
            <CardContent className="flex flex-wrap items-end gap-2">
              <Input placeholder="Código do produto" value={retProduct} onChange={(e) => setRetProduct(e.target.value)} className="w-44" />
              <Input placeholder="Quantidade" type="number" value={retQty} onChange={(e) => setRetQty(e.target.value)} className="w-32" />
              <Input placeholder="Motivo" value={retReason} onChange={(e) => setRetReason(e.target.value)} className="w-64" />
              <Button onClick={createReturn} disabled={!retProduct || !retQty}>Registrar (pendente)</Button>
            </CardContent>
          </Card>

          <Card>
            <CardHeader><CardTitle className="text-base">Devoluções ({returns.length})</CardTitle></CardHeader>
            <CardContent className="space-y-3">
              {returns.length === 0 && <p className="text-sm text-muted-foreground">Nenhuma devolução registrada.</p>}
              {returns.map((r) => (
                <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border p-3">
                  <div className="flex items-center gap-2 text-sm">
                    <RotateCcw className="h-4 w-4" />
                    <span className="font-medium">{r.product_codigo}</span>
                    <span>× {r.quantity}</span>
                    <Badge variant={r.status === 'PENDING_INSPECTION' ? 'warning' : r.status === 'APPROVED' ? 'success' : 'destructive'}>
                      {r.status}
                    </Badge>
                    {r.reason && <span className="text-muted-foreground">{r.reason}</span>}
                  </div>
                  {r.status === 'PENDING_INSPECTION' && (
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => inspect(r, 'APPROVED')}>Aprovar</Button>
                      <Button size="sm" variant="destructive" onClick={() => inspect(r, 'REJECTED')}>Rejeitar</Button>
                    </div>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>

      {toast && (
        <div role="status" className="fixed bottom-4 right-4 z-50 rounded-md border border-border bg-background px-4 py-2 text-sm shadow-lg">
          {toast}
        </div>
      )}
    </div>
  )
}
