import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import {
  Banner,
  Button,
  Card,
  Field,
  Input,
  KeyValue,
  SectionHeader,
  Skeleton,
  StatusBadge,
} from '../components/ui'
import {
  bridge,
  type CredentialStatus,
  type ServerConfig,
} from '../lib/bridge'

function sourceLabel(source: CredentialStatus['source']): string {
  if (source === 'environment') return 'Variável de ambiente (homologação)'
  if (source === 'safeStorage') return 'Cofre do sistema operacional'
  return 'Nenhuma credencial'
}

export function SettingsPage({ onAuthChange }: { onAuthChange?: () => void }) {
  const [hasBridge] = useState(() => bridge() !== null)
  const [config, setConfig] = useState<ServerConfig>({ baseUrl: '' })
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  const [pendingSave, setPendingSave] = useState(false)

  const [auth, setAuth] = useState<CredentialStatus | null>(null)
  const [authLoaded, setAuthLoaded] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [authBusy, setAuthBusy] = useState(false)
  const [authError, setAuthError] = useState<string | null>(null)
  const [authMessage, setAuthMessage] = useState<string | null>(null)

  useEffect(() => {
    const api = bridge()
    if (!api) {
      setError('Ponte do Electron indisponível. Abra o aplicativo desktop para ler e salvar a configuração.')
      setLoaded(true)
      setAuthLoaded(true)
      return
    }
    api
      .getConfig()
      .then((cfg) => {
        setConfig(cfg)
        setLoaded(true)
      })
      .catch(() => {
        setError('Não foi possível ler a configuração.')
        setLoaded(true)
      })
    api
      .getAuthStatus()
      .then((status) => {
        setAuth(status)
        setAuthLoaded(true)
      })
      .catch(() => {
        setAuthError('Não foi possível ler o estado da credencial.')
        setAuthLoaded(true)
      })
  }, [])

  async function save() {
    const api = bridge()
    if (!api) {
      setError('Ponte do Electron indisponível.')
      return
    }
    setError(null)
    setSaved(false)
    setPendingSave(false)
    try {
      const result = await api.setConfig(config)
      setConfig(result.config)
      setSaved(true)
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : 'Falha ao salvar.')
    }
  }

  async function connectAdmin(event: FormEvent) {
    event.preventDefault()
    const api = bridge()
    if (!api) return

    setAuthBusy(true)
    setAuthError(null)
    setAuthMessage(null)
    try {
      const result = await api.login({ username, password })
      setAuth(result.credential)
      if (result.ok) {
        // A senha só existiu para esta chamada; nunca é persistida.
        setPassword('')
        setAuthMessage('Credencial administrativa protegida pelo sistema operacional.')
        // O overview autenticado muda no mesmo instante: sem este refresh a
        // visão consolidada ficaria até 30 s exibindo o 401 anterior.
        onAuthChange?.()
      } else {
        setAuthError(result.error ?? 'Falha ao autenticar.')
      }
    } catch (exception) {
      setAuthError(
        exception instanceof Error ? exception.message : 'Falha ao autenticar.',
      )
    } finally {
      setAuthBusy(false)
    }
  }

  async function disconnectAdmin() {
    const api = bridge()
    if (!api) return

    setAuthBusy(true)
    setAuthError(null)
    setAuthMessage(null)
    try {
      const status = await api.logout()
      setAuth(status)
      setAuthMessage('Credencial removida do cofre do sistema operacional.')
      // Sem credencial o overview volta a 401: reflete na hora, sem esperar o ciclo.
      onAuthChange?.()
    } catch (exception) {
      setAuthError(
        exception instanceof Error ? exception.message : 'Falha ao remover a credencial.',
      )
    } finally {
      setAuthBusy(false)
    }
  }

  return (
    <div className="grid">
      <SectionHeader
        title="Configurações"
        description="Endereço do Home Server e política de segurança aplicada pelo processo principal."
      />

      <Card
        title="Conexão com o Home Server"
        subtitle="O endereço alimenta o probe HTTP e a consulta da visão consolidada."
      >
        <div className="stack">
          {error !== null ? (
            <Banner tone="danger" title="Não foi possível concluir">
              {error}
            </Banner>
          ) : null}
          {saved ? (
            <Banner tone="success" title="Configuração salva">
              O novo endereço já é usado nas próximas consultas.
            </Banner>
          ) : null}

          {!loaded ? (
            <Skeleton lines={3} />
          ) : (
            <>
              <Field
                label="Endereço do Home Server"
                htmlFor="baseUrl"
                hint="A validação TLS permanece sempre ativa. Endereços HTTP só são aceitos para loopback."
              >
                <Input
                  id="baseUrl"
                  type="text"
                  value={config.baseUrl}
                  onChange={(event) => {
                    setSaved(false)
                    setPendingSave(false)
                    setConfig({ ...config, baseUrl: event.target.value })
                  }}
                  placeholder="https://gasflow.home"
                  disabled={!hasBridge}
                />
              </Field>
              {pendingSave ? (
                <Banner tone="warning" title="Confirmar alteração do endereço">
                  <div className="stack">
                    <span>
                      Novo endereço: <span className="mono">{config.baseUrl}</span>. A validação TLS
                      permanece estrita e a alteração será registrada na auditoria local.
                    </span>
                    <div className="row">
                      <Button variant="primary" onClick={() => void save()} disabled={!hasBridge}>
                        Confirmar gravação
                      </Button>
                      <Button variant="ghost" onClick={() => setPendingSave(false)}>
                        Cancelar
                      </Button>
                    </div>
                  </div>
                </Banner>
              ) : null}
              <div className="row">
                <Button
                  variant="primary"
                  onClick={() => {
                    setError(null)
                    setSaved(false)
                    setPendingSave(true)
                  }}
                  disabled={!hasBridge || pendingSave}
                >
                  Salvar
                </Button>
                {!hasBridge ? <span className="muted">Disponível apenas no aplicativo desktop.</span> : null}
              </div>
            </>
          )}
        </div>
      </Card>

      <Card
        title="Credencial administrativa"
        subtitle="Login do backend existente. Os tokens ficam cifrados pelo safeStorage do sistema operacional e nunca chegam ao renderer."
      >
        <div className="stack">
          {authError !== null ? (
            <Banner tone="danger" title="Falha na credencial">
              {authError}
            </Banner>
          ) : null}
          {authMessage !== null ? (
            <Banner tone="success" title="Credencial atualizada">
              {authMessage}
            </Banner>
          ) : null}

          {!authLoaded ? (
            <Skeleton lines={2} />
          ) : auth !== null ? (
            <>
              <KeyValue
                items={[
                  {
                    term: 'Armazenamento seguro',
                    value: (
                      <StatusBadge
                        state={auth.available ? 'healthy' : 'down'}
                        label={auth.available ? 'Disponível' : 'Indisponível'}
                      />
                    ),
                  },
                  {
                    term: 'Credencial',
                    value: (
                      <StatusBadge
                        state={auth.configured ? 'healthy' : 'unknown'}
                        label={auth.configured ? 'Configurada' : 'Não configurada'}
                      />
                    ),
                  },
                  {
                    term: 'Origem',
                    value: <span className="mono">{sourceLabel(auth.source)}</span>,
                  },
                ]}
              />

              {!auth.available ? (
                <Banner tone="danger" title="Armazenamento seguro indisponível">
                  O sistema operacional não oferece o cofre usado pelo Electron. Por segurança, nenhuma
                  credencial será gravada em texto puro; a leitura seguirá apenas com o token de ambiente,
                  quando presente.
                </Banner>
              ) : null}

              {auth.source === 'environment' ? (
                <Banner tone="neutral" title="Token de homologação ativo">
                  A variável <span className="mono">GASFLOW_SERVER_ADMIN_TOKEN</span> tem precedência sobre o
                  cofre. Remova-a para validar o fluxo normal do aplicativo.
                </Banner>
              ) : null}

              <form className="stack" onSubmit={(event) => void connectAdmin(event)}>
                <Field
                  label="Usuário administrativo"
                  htmlFor="adminUser"
                  hint="O mesmo usuário do backend. A senha é usada uma única vez para obter os tokens."
                >
                  <Input
                    id="adminUser"
                    type="text"
                    value={username}
                    onChange={(event) => setUsername(event.target.value)}
                    autoComplete="username"
                    disabled={!auth.available || authBusy}
                  />
                </Field>
                <Field label="Senha" htmlFor="adminPassword">
                  <Input
                    id="adminPassword"
                    type="password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    autoComplete="current-password"
                    disabled={!auth.available || authBusy}
                  />
                </Field>
                <div className="row">
                  <Button
                    type="submit"
                    variant="primary"
                    disabled={!auth.available || authBusy || username.trim() === '' || password === ''}
                  >
                    {authBusy ? 'Conectando…' : 'Conectar'}
                  </Button>
                  {auth.configured ? (
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => void disconnectAdmin()}
                      disabled={authBusy}
                    >
                      Remover credencial
                    </Button>
                  ) : null}
                </div>
              </form>
            </>
          ) : null}
        </div>
      </Card>

      <Card title="Segurança" subtitle="Política fixa do processo principal — não configurável pela interface.">
        <KeyValue
          items={[
            {
              term: 'Validação TLS',
              value: <StatusBadge state="healthy" label="Sempre ativa" />,
            },
            {
              term: 'Confiar na CA interna do Caddy',
              value: (
                <span className="badge badge--neutral">
                  CA aditiva via GASFLOW_SERVER_CA_PATH (sem bypass)
                </span>
              ),
            },
            {
              term: 'Trilha de auditoria local',
              value: (
                <StatusBadge state="healthy" label="Append-only, sem segredos" showDot={false} />
              ),
            },
            {
              term: 'Armazenamento de credenciais no renderer',
              value: <StatusBadge state="healthy" label="Nenhuma" showDot={false} />,
            },
            {
              term: 'Credencial administrativa',
              value: (
                <StatusBadge
                  state={auth?.configured ? 'healthy' : 'unknown'}
                  label={auth?.configured ? 'Cifrada pelo SO' : 'Não armazenada'}
                  showDot={false}
                />
              ),
            },
          ]}
        />
      </Card>

      <Banner tone="neutral" title="Onde a configuração é gravada">
        A configuração fica em <span className="mono">%APPDATA%/gasflow-server/server-config.json</span> e é usada apenas
        por este aplicativo. A credencial administrativa, quando informada, é gravada cifrada em{' '}
        <span className="mono">admin-credential.bin</span> pelo <span className="mono">safeStorage</span>; o token nunca
        é exposto ao renderer nem ao <span className="mono">server-config.json</span>. A validação TLS permanece sempre
        ativa; para confiar na CA interna do Caddy, aponte <span className="mono">GASFLOW_SERVER_CA_PATH</span> para o
        certificado raiz público — ele é somado às raízes do sistema e a verificação nunca é desligada. Login, logout e
        alterações de endereço são registrados em <span className="mono">audit-log.jsonl</span>, sem tokens ou senhas.
      </Banner>
    </div>
  )
}
