/**
 * Estados e textos do Dashboard derivados de `DiagnosticsState`.
 *
 * Módulo puro (sem React) para que as regras de apresentação sejam testáveis:
 * - `loading` nunca vira `down` e uma falha nunca volta para `unknown`;
 * - indisponibilidade de rede e erro HTTP são classes distintas: um HTTP 500,
 *   401, 404 ou uma resposta incompatível nunca viram "O servidor não respondeu";
 * - o estado conectado continua sendo derivado apenas das respostas reais;
 * - textos de falha usam o motivo já sanitizado por `parseDiagnostics`.
 */
import {
  aggregateHealth,
  type DiagnosticsFailure,
  type DiagnosticsFailureKind,
  type DiagnosticsState,
} from './diagnostics'
import type { HealthState } from './types'

export const OVERALL_LABEL: Record<HealthState, string> = {
  healthy: 'Operacional',
  degraded: 'Atenção',
  down: 'Sem conexão',
  unknown: 'Não determinado',
}

/** Título curto por classe de falha. Não diz "Sem conexão" para erro HTTP. */
export const FAILURE_LABEL: Record<DiagnosticsFailureKind, string> = {
  network: 'Sem conexão',
  gateway: 'Origem indisponível',
  server: 'Falha do servidor',
  auth: 'Acesso não autorizado',
  endpoint: 'Endpoint não encontrado',
  invalid: 'Resposta incompatível',
  http: 'Resposta inesperada',
  internal: 'Diagnóstico indisponível',
}

const KPI_TONE: Record<HealthState, 'success' | 'warning' | 'error' | 'unknown'> = {
  healthy: 'success',
  degraded: 'warning',
  down: 'error',
  unknown: 'unknown',
}

export function kpiTone(state: HealthState): 'success' | 'warning' | 'error' | 'unknown' {
  return KPI_TONE[state]
}

export function failureLabel(failure: DiagnosticsFailure): string {
  return FAILURE_LABEL[failure.kind]
}

/** Fecha a frase sem duplicar ponto final. */
function sentence(text: string): string {
  const trimmed = text.trim().replace(/\.+$/, '')
  return `${trimmed}.`
}

/**
 * Frase do Hero para uma falha. Cada classe tem um texto próprio: somente a
 * falha de rede afirma que o servidor não respondeu.
 */
export function failureSentence(failure: DiagnosticsFailure): string {
  const http = failure.status === null ? null : `HTTP ${failure.status}`
  switch (failure.kind) {
    case 'network':
      return `O servidor não respondeu: ${sentence(failure.reason)}`
    case 'gateway':
      if (http === null) return 'O gateway não conseguiu alcançar a origem.'
      return failure.status !== null && failure.status >= 520
        ? `O proxy/gateway respondeu ${http}: erro de origem.`
        : `O gateway respondeu ${http}: a origem não está disponível.`
    case 'server':
      return `O servidor respondeu com erro interno${http ? ` (${http})` : ''}.`
    case 'auth':
      return `O servidor respondeu ${http ?? 'sem status HTTP'}: acesso não autorizado.`
    case 'endpoint':
      return `O servidor respondeu ${http ?? 'sem status HTTP'}: endpoint de diagnóstico não encontrado.`
    case 'invalid':
      return http
        ? `O servidor respondeu ${http} com conteúdo incompatível com a API de saúde.`
        : 'A resposta do servidor não contém dados de saúde compatíveis com a API.'
    case 'http':
      return `O servidor respondeu ${http ?? 'sem status HTTP'} fora do esperado para as sondagens de saúde.`
    case 'internal':
      return `Falha local na ponte do aplicativo: ${sentence(failure.reason)}`
  }
}

/** Texto curto para o hint do KPI Backend. */
export function failureHint(failure: DiagnosticsFailure): string {
  if (failure.kind === 'network') return failure.reason
  const code = failure.status === null ? null : `HTTP ${failure.status}`
  const detail: Record<DiagnosticsFailureKind, string> = {
    network: '',
    gateway: 'origem indisponível',
    server: 'erro interno do servidor',
    auth: 'acesso não autorizado',
    endpoint: 'endpoint de diagnóstico não encontrado',
    invalid: 'resposta incompatível com a API',
    http: 'resposta inesperada',
    internal: 'falha local na ponte',
  }
  return code ? `${code} · ${detail[failure.kind]}` : detail[failure.kind]
}

/** Estado geral: carregamento é desconhecido; falha de sondagem é `down`. */
export function overallState(diagnostics: DiagnosticsState): HealthState {
  if (diagnostics.kind === 'loading') return 'unknown'
  if (diagnostics.kind === 'error') return 'down'
  const states: HealthState[] = [
    diagnostics.data.backend.state,
    ...diagnostics.data.checks.map((check) => check.state),
  ]
  // Readiness degradada, não reportada ou ilegível impede "Operacional":
  // sem ela o conjunto de serviços está incompleto.
  if (
    diagnostics.data.readiness === 'degraded' ||
    diagnostics.data.readiness === 'unknown' ||
    diagnostics.data.readinessFailure !== null
  ) {
    states.push('degraded')
  }
  return aggregateHealth(states)
}

/**
 * Título do Hero. Falha de sondagem usa o rótulo da classe (Sem conexão,
 * Origem indisponível, Falha do servidor…). Falha de serviço com backend
 * respondendo continua sendo "Serviço em falha" — são coisas diferentes.
 */
export function overallLabel(state: HealthState, diagnostics: DiagnosticsState): string {
  if (diagnostics.kind === 'loading') return 'Verificando'
  if (diagnostics.kind === 'error') return failureLabel(diagnostics.failure)
  if (state === 'down') {
    if (diagnostics.data.backend.failure) return failureLabel(diagnostics.data.backend.failure)
    if (diagnostics.data.backend.state === 'healthy') return 'Serviço em falha'
  }
  return OVERALL_LABEL[state]
}

/** Frase do Hero. Em erro, descreve a classe real da falha. */
export function overallSentence(state: HealthState, diagnostics: DiagnosticsState): string {
  if (diagnostics.kind === 'loading') return 'Sondando o servidor…'
  if (diagnostics.kind === 'error') return failureSentence(diagnostics.failure)

  const view = diagnostics.data
  if (state === 'healthy') {
    return 'Backend, banco de dados e serviços monitorados responderam dentro do esperado.'
  }
  if (state === 'degraded') {
    if (view.readinessFailure) {
      const code =
        view.readinessFailure.status === null
          ? 'sem resposta HTTP'
          : `HTTP ${view.readinessFailure.status}`
      return `O backend respondeu, mas a readiness não pôde ser lida em GET /ready (${code}).`
    }
    if (view.readiness === 'unknown') {
      return 'O backend respondeu, mas a readiness não foi reportada em GET /ready.'
    }
    return 'O servidor respondeu, mas ao menos um serviço monitorado está degradado.'
  }
  if (state === 'down') {
    if (view.backend.failure) return failureSentence(view.backend.failure)
    if (view.backend.state === 'healthy') {
      return 'Um ou mais serviços monitorados estão fora do ar; o backend continua respondendo.'
    }
    return sentence(view.reason ?? 'O servidor não respondeu às sondagens deste ciclo')
  }
  return 'Parte dos serviços não foi reportada nesta leitura.'
}

export interface BackendKpiView {
  state: HealthState
  /** Rótulo explícito do badge; `null` usa o rótulo padrão do estado. */
  label: string | null
  hint: string
}

/** KPI Backend. Falha de rede é "Sem conexão"; erro HTTP usa sua classe. */
export function backendKpi(diagnostics: DiagnosticsState): BackendKpiView {
  if (diagnostics.kind === 'loading') {
    return { state: 'unknown', label: 'Verificando', hint: 'Aguardando a primeira sondagem' }
  }
  if (diagnostics.kind === 'error') {
    return {
      state: 'down',
      label: failureLabel(diagnostics.failure),
      hint: failureHint(diagnostics.failure),
    }
  }
  const { backend } = diagnostics.data
  if (backend.failure) {
    return {
      state: 'down',
      label: failureLabel(backend.failure),
      hint: failureHint(backend.failure),
    }
  }
  return { state: backend.state, label: null, hint: 'HTTP 200 · resposta de GET /health' }
}

export type ServicesEmptyVariant = 'loading' | 'error' | 'empty'

export interface ServicesEmptyView {
  variant: ServicesEmptyVariant
  title: string
  detail: string
}

/**
 * Estado vazio do card de serviços. Carregamento e falha têm textos e
 * aparência diferentes: falha nunca reutiliza a mensagem de espera.
 */
export function servicesEmptyView(diagnostics: DiagnosticsState): ServicesEmptyView {
  if (diagnostics.kind === 'loading') {
    return {
      variant: 'loading',
      title: 'Aguardando a primeira sondagem de saúde.',
      detail: 'Os serviços aparecem assim que GET /health e GET /ready responderem.',
    }
  }
  if (diagnostics.kind === 'error') {
    return {
      variant: 'error',
      title:
        diagnostics.failure.kind === 'network'
          ? 'Não foi possível consultar os serviços'
          : 'Serviços não disponíveis nesta leitura',
      detail: failureSentence(diagnostics.failure),
    }
  }
  return {
    variant: 'empty',
    title: 'Nenhum serviço reportado',
    detail: 'O servidor respondeu a GET /ready sem listar checks de serviço nesta leitura.',
  }
}

/** Texto do gráfico de latência. Sem medições reais não há gráfico. */
export function latencyEmptyView(samples: number): { title: string; description: string } {
  if (samples === 0) {
    return {
      title: 'Nenhuma medição concluída',
      description:
        'O gráfico aparece após duas medições reais de latência. Nenhum valor é estimado ou desenhado por antecipação.',
    }
  }
  return {
    title: 'Amostra insuficiente',
    description:
      'A primeira medição real foi registrada. A série começa a ser desenhada na segunda leitura (30 s).',
  }
}
