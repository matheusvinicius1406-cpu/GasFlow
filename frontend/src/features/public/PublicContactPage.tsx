import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, CheckCircle2, MessageCircle, Send } from 'lucide-react'
import { Button } from '@/components/ui/Button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import {
  fetchPublicContactInfo,
  PublicApiError,
  submitPublicContact,
  type PublicContactInfo,
  type PublicContactResult,
} from './publicApi'
import { publicErrorMessage } from './publicUi'
import { usePageTitle } from './usePageTitle'

interface ContactForm {
  name: string
  email: string
  phone: string
  message: string
  lgpdConsent: boolean
  website: string
}

const EMPTY_FORM: ContactForm = {
  name: '',
  email: '',
  phone: '',
  message: '',
  lgpdConsent: false,
  website: '',
}

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/

function validateForm(form: ContactForm): string | null {
  if (form.name.trim().length < 2) return 'Informe seu nome.'
  if (!EMAIL_RE.test(form.email.trim())) return 'Informe um e-mail válido.'
  if (form.message.trim().length < 5) return 'Escreva sua mensagem com pelo menos 5 caracteres.'
  if (!form.lgpdConsent) return 'É necessário declarar ciência do Aviso de Privacidade.'
  return null
}

/** Só aceita link https vindo do backend; nunca inventa número nem canal. */
function isSafeWhatsAppUrl(value: string | null | undefined): value is string {
  return typeof value === 'string' && value.toLowerCase().startsWith('https://')
}

export function PublicContactPage() {
  usePageTitle('Atendimento')

  const [info, setInfo] = useState<PublicContactInfo | null>(null)
  const [infoLoading, setInfoLoading] = useState(true)
  const [form, setForm] = useState<ContactForm>(EMPTY_FORM)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<PublicContactResult | null>(null)

  const loadInfo = useCallback(async () => {
    setInfoLoading(true)
    try {
      const data = await fetchPublicContactInfo()
      setInfo(data)
    } catch {
      // Canal opcional: falha na informação não impede o formulário.
      setInfo(null)
    } finally {
      setInfoLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadInfo()
  }, [loadInfo])

  const update = <K extends keyof ContactForm>(field: K, value: ContactForm[K]) => {
    setForm((prev) => ({ ...prev, [field]: value }))
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const validation = validateForm(form)
    if (validation) {
      setError(validation)
      return
    }
    setError('')

    setSubmitting(true)
    try {
      const response = await submitPublicContact({
        name: form.name.trim(),
        email: form.email.trim(),
        ...(form.phone.trim() ? { phone: form.phone.trim() } : {}),
        message: form.message.trim(),
        lgpdConsent: form.lgpdConsent,
        website: form.website,
      })
      setResult(response)
    } catch (err) {
      if (err instanceof PublicApiError && err.status === 400) {
        setError('Não foi possível enviar a mensagem. Revise os dados e tente novamente.')
      } else {
        setError(publicErrorMessage(err, 'Não foi possível enviar a mensagem. Tente novamente.'))
      }
    } finally {
      setSubmitting(false)
    }
  }

  const resetForm = () => {
    setForm(EMPTY_FORM)
    setError('')
    setResult(null)
  }

  const whatsappUrl = isSafeWhatsAppUrl(info?.whatsapp_url) ? info.whatsapp_url : null
  const noticeVersion = info?.privacy_notice_version

  return (
    <div className="mx-auto w-full max-w-2xl px-4 py-10 md:py-14">
      <div className="mb-8">
        <h1 className="font-display text-3xl font-bold text-foreground md:text-4xl">
          Atendimento
        </h1>
        <p className="mt-2 text-sm text-muted-foreground md:text-base">
          Envie sua dúvida, sugestão ou solicitação. Registramos sua mensagem e retornamos pelo
          e-mail informado.
        </p>
      </div>

      {infoLoading && (
        <div
          role="status"
          aria-live="polite"
          className="mb-4 flex items-center gap-2 text-sm text-muted-foreground"
        >
          <LoadingSpinner size="sm" />
          Carregando canais de atendimento...
        </div>
      )}

      {whatsappUrl && (
        <div className="mb-6">
          <a
            href={whatsappUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-11 items-center gap-2 rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <MessageCircle className="h-4 w-4" aria-hidden="true" />
            Falar pelo WhatsApp
          </a>
        </div>
      )}

      {result ? (
        <Card>
          <CardHeader>
            <div className="mb-2 flex items-center gap-2 text-success">
              <CheckCircle2 className="h-6 w-6" aria-hidden="true" />
              <span className="text-sm font-medium">Mensagem enviada</span>
            </div>
            <CardTitle>Recebemos sua mensagem</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p role="status" className="text-sm text-muted-foreground">
              {result.message}
            </p>
            <Button type="button" variant="outline" onClick={resetForm}>
              Enviar outra mensagem
            </Button>
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Formulário de contato</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
              {error && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{error}</span>
                </div>
              )}

              <div className="space-y-1.5">
                <label htmlFor="contact-name" className="text-sm font-medium text-foreground">
                  Nome
                </label>
                <Input
                  id="contact-name"
                  value={form.name}
                  onChange={(e) => update('name', e.target.value)}
                  autoComplete="name"
                  maxLength={120}
                  required
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label htmlFor="contact-email" className="text-sm font-medium text-foreground">
                    E-mail
                  </label>
                  <Input
                    id="contact-email"
                    type="email"
                    value={form.email}
                    onChange={(e) => update('email', e.target.value)}
                    autoComplete="email"
                    maxLength={255}
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <label htmlFor="contact-phone" className="text-sm font-medium text-foreground">
                    Telefone (opcional)
                  </label>
                  <Input
                    id="contact-phone"
                    type="tel"
                    value={form.phone}
                    onChange={(e) => update('phone', e.target.value)}
                    autoComplete="tel"
                    maxLength={40}
                    placeholder="(11) 99999-9999"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label htmlFor="contact-message" className="text-sm font-medium text-foreground">
                  Mensagem
                </label>
                <textarea
                  id="contact-message"
                  value={form.message}
                  onChange={(e) => update('message', e.target.value)}
                  rows={5}
                  minLength={5}
                  maxLength={2000}
                  required
                  className="flex min-h-[120px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                />
              </div>

              <div className="hidden" aria-hidden="true">
                <label htmlFor="contact-website">Não preencha este campo</label>
                <input
                  id="contact-website"
                  name="website"
                  type="text"
                  tabIndex={-1}
                  autoComplete="off"
                  value={form.website}
                  onChange={(e) => update('website', e.target.value)}
                />
              </div>

              <div className="flex items-start gap-2 text-sm">
                <input
                  id="contact-consent"
                  type="checkbox"
                  checked={form.lgpdConsent}
                  onChange={(e) => update('lgpdConsent', e.target.checked)}
                  className="mt-1 h-4 w-4 shrink-0 rounded border-input accent-[var(--primary)]"
                  required
                />
                <label htmlFor="contact-consent" className="text-muted-foreground">
                  Declaro que li e estou ciente do Aviso de Privacidade
                  {noticeVersion ? ` (versão ${noticeVersion})` : ''} e autorizo o uso dos meus
                  dados para responder a esta solicitação.
                </label>
              </div>

              <Button type="submit" disabled={submitting}>
                <Send className="h-4 w-4" aria-hidden="true" />
                {submitting ? 'Enviando...' : 'Enviar mensagem'}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
