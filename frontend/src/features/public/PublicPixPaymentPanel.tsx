import { useState, type FormEvent } from 'react'
import { AlertCircle, CheckCircle2, Copy, ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { formatCurrency } from '@/lib/utils'
import {
  declarePublicPix,
  type PublicPixInfo,
  type PublicPixDeclarationResult,
} from './publicApi'
import { publicErrorMessage } from './publicUi'

interface PublicPixPaymentPanelProps {
  orderCodigo: string
  trackingToken: string
  pix: PublicPixInfo
}

function formatAmountInput(value: number): string {
  return Number.isFinite(value) ? value.toFixed(2) : ''
}

export function PublicPixPaymentPanel({
  orderCodigo,
  trackingToken,
  pix,
}: PublicPixPaymentPanelProps) {
  const [copied, setCopied] = useState(false)
  const [senderName, setSenderName] = useState('')
  const [bank, setBank] = useState('')
  const [reference, setReference] = useState('')
  const [declaredAmount, setDeclaredAmount] = useState(formatAmountInput(pix.amount))
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [declaration, setDeclaration] = useState<PublicPixDeclarationResult | null>(null)

  const handleCopy = async () => {
    if (!pix.copy_paste) return
    try {
      if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(pix.copy_paste)
      }
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2500)
    } catch {
      setError('Não foi possível copiar automaticamente. Selecione e copie o código abaixo.')
    }
  }

  const handleDeclare = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (senderName.trim().length < 2) {
      setError('Informe o nome completo do titular que fez o PIX.')
      return
    }
    const amountNumber = Number(declaredAmount.replace(',', '.'))
    if (declaredAmount.trim() && (!Number.isFinite(amountNumber) || amountNumber <= 0)) {
      setError('Informe um valor declarado válido.')
      return
    }
    setError('')
    setSubmitting(true)
    try {
      const result = await declarePublicPix(orderCodigo, {
        trackingToken,
        declaredSenderName: senderName.trim(),
        ...(bank.trim() ? { declaredOriginBank: bank.trim() } : {}),
        ...(reference.trim() ? { declaredReference: reference.trim() } : {}),
        ...(declaredAmount.trim() ? { declaredAmount: amountNumber } : {}),
        website: '',
      })
      setDeclaration(result)
    } catch (err) {
      setError(
        publicErrorMessage(err, 'Não foi possível enviar a declaração. Tente novamente.'),
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section
      aria-labelledby="pix-payment-title"
      className="space-y-4 rounded-lg border border-primary/30 bg-primary/5 p-4"
    >
      <div className="flex items-start gap-2">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
        <div>
          <h2 id="pix-payment-title" className="font-display text-lg font-bold text-foreground">
            Pagamento via PIX
          </h2>
          <p className="text-sm text-muted-foreground">
            Valor exato a pagar: <strong className="text-foreground">{formatCurrency(pix.amount)}</strong>
          </p>
        </div>
      </div>

      {pix.notice && (
        <p className="flex items-start gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-foreground">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
          <span>{pix.notice}</span>
        </p>
      )}

      {pix.copy_paste ? (
        <div className="space-y-3">
          {pix.qr_code && (
            <div className="flex justify-center">
              <img
                src={pix.qr_code}
                alt="QR Code para pagamento via PIX"
                className="h-48 w-48 rounded-md border border-border bg-white p-2"
              />
            </div>
          )}
          <div className="space-y-1.5">
            <label htmlFor="pix-copy-paste" className="text-sm font-medium text-foreground">
              PIX copia e cola
            </label>
            <textarea
              id="pix-copy-paste"
              readOnly
              value={pix.copy_paste}
              rows={3}
              className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs text-foreground break-all"
            />
            <Button type="button" variant="outline" size="sm" onClick={() => void handleCopy()}>
              <Copy className="h-4 w-4" />
              {copied ? 'Código copiado' : 'Copiar código PIX'}
            </Button>
          </div>
        </div>
      ) : (
        <p className="text-sm text-destructive">
          O código PIX ainda não está disponível. Fale com a loja antes de pagar.
        </p>
      )}

      {declaration ? (
        <div
          role="status"
          className="flex items-start gap-2 rounded-md border border-success/40 bg-success/10 p-3 text-sm text-foreground"
        >
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-success" aria-hidden="true" />
          <span>
            {declaration.message} Status da conferência: aguardando análise manual.
          </span>
        </div>
      ) : (
        <form onSubmit={(e) => void handleDeclare(e)} noValidate className="space-y-3 border-t border-border pt-3">
          <p className="text-sm text-muted-foreground">
            Depois de pagar o valor exato, informe os dados abaixo para a loja conferir o PIX.
            O pedido não é confirmado automaticamente.
          </p>
          {error && (
            <p
              role="alert"
              className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </p>
          )}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5 sm:col-span-2">
              <label htmlFor="pix-declare-name" className="text-sm font-medium text-foreground">
                Nome de quem pagou o PIX
              </label>
              <Input
                id="pix-declare-name"
                value={senderName}
                onChange={(e) => setSenderName(e.target.value)}
                required
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="pix-declare-bank" className="text-sm font-medium text-foreground">
                Banco de origem (opcional)
              </label>
              <Input id="pix-declare-bank" value={bank} onChange={(e) => setBank(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="pix-declare-amount" className="text-sm font-medium text-foreground">
                Valor pago (R$)
              </label>
              <Input
                id="pix-declare-amount"
                inputMode="decimal"
                value={declaredAmount}
                onChange={(e) => setDeclaredAmount(e.target.value)}
              />
            </div>
            <div className="space-y-1.5 sm:col-span-2">
              <label htmlFor="pix-declare-reference" className="text-sm font-medium text-foreground">
                Referência/identificador da transferência (opcional)
              </label>
              <Input
                id="pix-declare-reference"
                value={reference}
                onChange={(e) => setReference(e.target.value)}
              />
            </div>
          </div>
          <Button type="submit" disabled={submitting || !pix.copy_paste}>
            {submitting ? 'Enviando declaração...' : 'Informar pagamento PIX'}
          </Button>
        </form>
      )}
    </section>
  )
}
