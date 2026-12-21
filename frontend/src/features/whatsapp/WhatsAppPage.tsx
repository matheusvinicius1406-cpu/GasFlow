/**
 * WhatsApp Page — Multi-Account Management
 *
 * FASE 4.1 — Architecture Boundary:
 * This page talks ONLY to the FastAPI backend.
 * The backend proxies to the WhatsApp Service.
 * Frontend NEVER knows about the Node.js service.
 */

import { useState, useEffect, useCallback, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { Wifi, WifiOff, RefreshCw, LogOut, Smartphone, MessageSquare, Send, Paperclip } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Badge } from '@/components/ui/Badge'
import { Input } from '@/components/ui/Input'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { Page, PageHeader, PageTitle, Section } from '@/components/layout/Page'
import { ConversationsPage } from './ConversationsPage'
import { WhatsAppWebPanelPage } from './WhatsAppWebPanelPage'
import { apiClient } from '@/lib/api/client'

interface WhatsAppAccount {
  id: string
  name: string
  status: {
    state: 'disconnected' | 'connecting' | 'qr_pending' | 'connected'
    connected: boolean
    hasQr: boolean
  }
  phone: string | null
  lastConnectedAt: string | null
}

interface QRData {
  qr: string
  dataUrl: string
  svg: string
  generatedAt: string
  expiresAt: string
  expiresIn: number
}

function getStatusColor(state: string): 'success' | 'warning' | 'destructive' | 'secondary' {
  switch (state) {
    case 'connected': return 'success'
    case 'connecting':
    case 'qr_pending': return 'warning'
    case 'disconnected': return 'destructive'
    default: return 'secondary'
  }
}

function getStatusLabel(state: string): string {
  switch (state) {
    case 'connected': return 'Conectado'
    case 'connecting': return 'Conectando...'
    case 'qr_pending': return 'Aguardando QR'
    case 'disconnected': return 'Desconectado'
    default: return state
  }
}

function AccountCard({ account, onRefresh }: { account: WhatsAppAccount; onRefresh: () => void }) {
  const [qr, setQr] = useState<QRData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const fetchQR = useCallback(async () => {
    try {
      const { data } = await apiClient.get(`/whatsapp/accounts/${account.id}/qr`)
      setQr(data)
      setError(null)
    } catch {
      setQr(null)
    }
  }, [account.id])

  useEffect(() => {
    if (account.status.hasQr) fetchQR()
    else setQr(null)
  }, [account.status.hasQr, fetchQR])

  const handleStart = async () => {
    setLoading(true)
    setError(null)
    try {
      await apiClient.post(`/whatsapp/accounts/${account.id}/start`)
      onRefresh()
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
      setError(msg || 'Falha ao iniciar conexão')
    } finally {
      setLoading(false)
    }
  }

  const handleStop = async () => {
    setLoading(true)
    setError(null)
    try {
      await apiClient.post(`/whatsapp/accounts/${account.id}/stop`)
      onRefresh()
    } catch {
      setError('Falha ao parar conexão')
    } finally {
      setLoading(false)
    }
  }

  const handleLogout = async () => {
    if (!confirm(`Desconectar ${account.name}? Isso invalidará a sessão.`)) return
    setLoading(true)
    setError(null)
    try {
      await apiClient.post(`/whatsapp/accounts/${account.id}/logout`)
      setQr(null)
      onRefresh()
    } catch {
      setError('Falha ao desconectar')
    } finally {
      setLoading(false)
    }
  }

  // Só aceita dataUrl de imagem; qualquer outra coisa cai no svg codificado.
  const qrSrc = qr
    ? qr.dataUrl?.startsWith('data:image/')
      ? qr.dataUrl
      : `data:image/svg+xml;charset=utf-8,${encodeURIComponent(qr.svg)}`
    : ''

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Smartphone className="h-5 w-5" />
            <span>{account.name}</span>
          </div>
          <Badge variant={getStatusColor(account.status.state)}>
            {getStatusLabel(account.status.state)}
          </Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Account Info */}
        <div className="grid grid-cols-2 gap-4 text-sm">
          <div>
            <p className="text-muted-foreground">Conta</p>
            <p className="font-medium">{account.id}</p>
          </div>
          <div>
            <p className="text-muted-foreground">Telefone</p>
            <p className="font-medium">{account.phone || '—'}</p>
          </div>
          <div>
            <p className="text-muted-foreground">Última conexão</p>
            <p className="font-medium">
              {account.lastConnectedAt
                ? new Date(account.lastConnectedAt).toLocaleString('pt-BR')
                : '—'}
            </p>
          </div>
          <div>
            <p className="text-muted-foreground">Status</p>
            <div className="flex items-center gap-1">
              {account.status.connected ? (
                <Wifi className="h-4 w-4 text-success" />
              ) : (
                <WifiOff className="h-4 w-4 text-destructive" />
              )}
              <span className="font-medium">{getStatusLabel(account.status.state)}</span>
            </div>
          </div>
        </div>

        {/* QR Code */}
        {qr && (
          <div className="flex flex-col items-center gap-2 rounded-lg border border-border p-4">
            <p className="text-sm text-muted-foreground">Escaneie com o WhatsApp</p>
            {/* QR como <img>, nunca como HTML inline: SVG dentro de <img>
                é inerte (não executa script nem carrega recurso externo),
                mesmo que o svg vindo do backend/serviço WhatsApp seja
                adulterado. Prefere o dataUrl que a API já devolve; o
                fallback codifica o svg como data: URI. */}
            <img
              className="h-64 w-64"
              src={qrSrc}
              alt="QR Code de pareamento do WhatsApp — escaneie com o aplicativo"
            />
            <p className="text-xs text-muted-foreground">
              Expira em {qr.expiresIn}s
            </p>
          </div>
        )}

        {/* Error */}
        {error && (
          <p className="text-sm text-destructive">{error}</p>
        )}

        {/* Actions */}
        <div className="flex gap-2">
          {!account.status.connected ? (
            <Button onClick={handleStart} disabled={loading} className="flex-1">
              {loading ? <LoadingSpinner size="sm" /> : <Wifi className="h-4 w-4" />}
              Conectar
            </Button>
          ) : (
            <Button onClick={handleStop} variant="outline" disabled={loading} className="flex-1">
              {loading ? <LoadingSpinner size="sm" /> : <WifiOff className="h-4 w-4" />}
              Desconectar
            </Button>
          )}
          <Button
            onClick={onRefresh}
            variant="ghost"
            size="icon"
            aria-label={`Atualizar status de ${account.name}`}
          >
            <RefreshCw className="h-4 w-4" />
          </Button>
          {account.status.connected && (
            <Button
              onClick={handleLogout}
              variant="destructive"
              size="icon"
              aria-label={`Desconectar sessão de ${account.name}`}
            >
              <LogOut className="h-4 w-4" />
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  )
}

/**
 * Envio de mídia (imagem, áudio, documento) por uma conta conectada.
 *
 * O serviço aceita `data` (base64) + `mimetype`, ou `mediaPath` no servidor.
 * Do navegador só o base64 é possível — o arquivo é lido via FileReader.
 */
function SendMediaCard({ accounts }: { accounts: WhatsAppAccount[] }) {
  const [accountId, setAccountId] = useState('')
  const [recipient, setRecipient] = useState('')
  const [caption, setCaption] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)

  const connected = accounts.filter((a) => a.status.connected)
  const effectiveId = accountId || connected[0]?.id || ''

  const handleSend = async (file: File) => {
    if (!effectiveId || !recipient.trim()) return
    setBusy(true)
    setNotice('')
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result))
        reader.onerror = () => reject(new Error('Falha ao ler o arquivo.'))
        reader.readAsDataURL(file)
      })
      const base64 = dataUrl.slice(dataUrl.indexOf(',') + 1)
      await apiClient.post(`/whatsapp/accounts/${effectiveId}/media`, {
        recipient: recipient.trim(),
        caption: caption.trim() || undefined,
        data: base64,
        mimetype: file.type || 'application/octet-stream',
        filename: file.name,
      })
      setNotice(`Mídia "${file.name}" enviada para ${recipient.trim()}.`)
      setCaption('')
    } catch (err: unknown) {
      const d = (err as { response?: { data?: { detail?: string; error?: string } } })?.response?.data
      setNotice(d?.detail || d?.error || 'Falha ao enviar a mídia.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Paperclip className="h-5 w-5 text-primary" />
          Enviar mídia
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Conta que enviará a mídia"
            className="h-9 rounded-md border bg-transparent px-2 text-sm"
            value={effectiveId}
            onChange={(e) => setAccountId(e.target.value)}
            disabled={busy || connected.length === 0}
          >
            {connected.length === 0 && <option value="">Nenhuma conta conectada</option>}
            {connected.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
          <Input
            aria-label="Número do destinatário"
            placeholder="Número (ex.: 5591999999999)"
            value={recipient}
            onChange={(e) => setRecipient(e.target.value)}
            className="w-56"
            disabled={busy}
          />
          <Input
            aria-label="Legenda da mídia"
            placeholder="Legenda (opcional)"
            value={caption}
            onChange={(e) => setCaption(e.target.value)}
            className="w-56"
            disabled={busy}
          />
          <Button
            variant="outline"
            onClick={() => fileInput.current?.click()}
            disabled={busy || !effectiveId || !recipient.trim()}
          >
            <Send className="mr-1 h-4 w-4" />
            {busy ? 'Enviando...' : 'Enviar arquivo'}
          </Button>
        </div>

        <input
          ref={fileInput}
          type="file"
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) handleSend(file)
            e.target.value = ''
          }}
        />

        {notice && <div className="rounded-md bg-primary/10 p-3 text-sm text-foreground">{notice}</div>}
      </CardContent>
    </Card>
  )
}

export function WhatsAppAccountsPage() {
  const [accounts, setAccounts] = useState<WhatsAppAccount[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const fetchAccounts = useCallback(async () => {
    try {
      const { data } = await apiClient.get('/whatsapp/accounts')
      setAccounts(data.accounts || [])
      setError(null)
    } catch {
      setError('Serviço indisponível')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    fetchAccounts()
    const interval = setInterval(fetchAccounts, 15000)
    return () => clearInterval(interval)
  }, [fetchAccounts])

  if (loading) {
    return (
      <div className="flex items-center justify-center py-16">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (error) {
    return (
      <Page>
        <PageHeader>
          <PageTitle subtitle="Estado das contas WhatsApp do GasFlow.">Contas & Conexão</PageTitle>
        </PageHeader>
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12">
            <WifiOff className="h-12 w-12 text-destructive mb-4" />
            <h3 className="text-lg font-semibold">Serviço Indisponível</h3>
            <p className="text-sm text-muted-foreground mt-2">{error}</p>
            <Button onClick={fetchAccounts} className="mt-4">
              <RefreshCw className="h-4 w-4" />
              Tentar novamente
            </Button>
          </CardContent>
        </Card>
      </Page>
    )
  }

  return (
    <Page>
      <PageHeader>
        <PageTitle subtitle="Gerencie as contas WhatsApp conectadas ao GasFlow.">
          Contas & Conexão
        </PageTitle>
        <div className="flex items-center gap-2">
          <Button onClick={fetchAccounts} variant="outline">
            <RefreshCw className="h-4 w-4" />
            Atualizar
          </Button>
        </div>
      </PageHeader>

      {/* Stats */}
      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center gap-2">
              <Smartphone className="h-5 w-5 text-primary" />
              <div>
                <p className="text-sm text-muted-foreground">Total</p>
                <p className="text-xl font-bold">{accounts.length}</p>
              </div>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center gap-2">
              <Wifi className="h-5 w-5 text-success" />
              <div>
                <p className="text-sm text-muted-foreground">Conectadas</p>
                <p className="text-xl font-bold">
                  {accounts.filter((a) => a.status.connected).length}
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <div className="flex items-center gap-2">
              <MessageSquare className="h-5 w-5 text-info" />
              <div>
                <p className="text-sm text-muted-foreground">Aguardando QR</p>
                <p className="text-xl font-bold">
                  {accounts.filter((a) => a.status.state === 'qr_pending').length}
                </p>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Account Cards */}
      <div className="grid gap-6 md:grid-cols-2">
        {accounts.map((account) => (
          <AccountCard key={account.id} account={account} onRefresh={fetchAccounts} />
        ))}
      </div>

      {accounts.length > 0 && <SendMediaCard accounts={accounts} />}

      {accounts.length === 0 && (
        <Card>
          <CardContent className="flex flex-col items-center justify-center py-12">
            <Smartphone className="h-12 w-12 text-muted-foreground mb-4" />
            <h3 className="text-lg font-semibold">Nenhuma conta configurada</h3>
            <p className="text-sm text-muted-foreground mt-2">
              Configure as contas WhatsApp no arquivo .env do serviço
            </p>
          </CardContent>
        </Card>
      )}

      {/* WhatsApp Web — seção operacional (reorg F3): mesma flag waWebPanel.enabled; sem rota própria */}
      <Section title="WhatsApp Web">
        <WhatsAppWebPanelPage embedded />
      </Section>
    </Page>
  )
}

/**
 * Home do módulo WhatsApp — conversas + status de contas + WhatsApp Web.
 *
 * Reorg v1.1.6: tudo unificado numa única tela. O status de conexão
 * aparece como barra sutil no topo. WhatsApp Web (desktop) aparece como
 * seção colapsável quando o bridge está disponível.
 */
export function WhatsAppModulePage() {
  const navigate = useNavigate()
  const [accounts, setAccounts] = useState<WhatsAppAccount[]>([])
  const [accountsLoaded, setAccountsLoaded] = useState(false)

  const fetchAccounts = useCallback(async () => {
    try {
      const { data } = await apiClient.get('/whatsapp/accounts')
      setAccounts(data.accounts || [])
    } catch {
      // silently ignore — status bar will be hidden
    } finally {
      setAccountsLoaded(true)
    }
  }, [])

  useEffect(() => {
    fetchAccounts()
    const interval = setInterval(fetchAccounts, 15000)
    return () => clearInterval(interval)
  }, [fetchAccounts])

  const connectedCount = accounts.filter((a) => a.status.connected).length
  const totalCount = accounts.length
  const hasAccounts = totalCount > 0

  return (
    <div className="flex h-full flex-col">
      {/* Barra de status sutil — só aparece se houver contas configuradas */}
      {accountsLoaded && hasAccounts && (
        <div className="flex items-center gap-2 border-b border-border bg-muted/30 px-4 py-2 text-sm">
          <Smartphone className="h-4 w-4" />
          <span className="text-muted-foreground">
            {connectedCount === totalCount
              ? `${totalCount} conta${totalCount > 1 ? 's' : ''} conectada${totalCount > 1 ? 's' : ''}`
              : `${connectedCount}/${totalCount} contas conectadas`}
          </span>
          {connectedCount < totalCount && (
            <Badge variant="warning" className="ml-1">
              {totalCount - connectedCount} offline
            </Badge>
          )}
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate('/app/whatsapp/accounts')}
            className="ml-auto text-xs"
          >
            Gerenciar contas
          </Button>
        </div>
      )}

      {/* Conteúdo principal: conversas */}
      <div className="flex-1 overflow-hidden">
        <ConversationsPage />
      </div>

      {/* WhatsApp Web — seção discreta (só no desktop, só com bridge) */}
      <WhatsAppWebPanelPage embedded />
    </div>
  )
}
