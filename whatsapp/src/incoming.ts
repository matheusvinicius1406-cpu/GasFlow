/**
 * Incoming Message Bridge — whatsapp → backend (GasFlow).
 *
 * Encaminha mensagens RECEBIDAS no WhatsApp para o backend
 * (`POST /whatsapp/incoming`), que roda o pipeline de IA do GasFlow.
 * Se o backend responder com `outbound_text` + `outbound_to`, a resposta
 * é enviada de volta pelo mesmo número/account (loop fechado: bot responde).
 *
 * Config (env):
 * - GASFLOW_BACKEND_URL — base do backend (ex.: http://backend:8000). Vazio = bridge desligado.
 * - Credenciais por conta (ver `service-credentials.ts`): a mensagem é encaminhada
 *   com `X-GasFlow-Account` + `X-GasFlow-Key` da conta que a recebeu. O backend
 *   resolve o tenant PELA CONTA — é isso que impede a mensagem da empresa A de
 *   cair no CRM da empresa B.
 *
 * O forwarder é tolerante a falhas: nunca derruba o serviço WhatsApp.
 */

import { normalizePhone } from './normalize.js';
import { providerManager } from './provider/provider-manager.js';
import { serviceHeaders } from './service-credentials.js';
import { logger } from './log.js';

const BACKEND_URL = (process.env.GASFLOW_BACKEND_URL || '').replace(/\/+$/, '');

const MAX_FORWARD_ATTEMPTS = 3;
const FORWARD_BASE_DELAY_MS = 1_000;

/** Forma mínima da mensagem bruta normalizada do Baileys que o bridge consome. */
export interface RawIncomingMessage {
  id?: { _serialized?: string } | string;
  from?: string;
  fromMe?: boolean;
  /** Mensagens de grupo vêm com author preenchido — ignoramos ruído de grupo. */
  author?: string;
  body?: string;
  type?: string;
  timestamp?: number;
  /** Nome do contato no WhatsApp (pushName/notifyName do Baileys). */
  pushName?: string;
  notifyName?: string;
}

export interface IncomingForwardOptions {
  backendUrl: string;
  /**
   * Resolve os cabeçalhos de autenticação de uma conta.
   * É o caminho recomendado (`service-credentials.ts` → `serviceHeaders`).
   */
  getCredentials?: (accountId: string) => Record<string, string>;
  /**
   * Chave única aplicada a **todas** as contas.
   * @deprecated Use `getCredentials`. Mantida para os testes e para quem injeta
   * um forwarder com uma conta só.
   */
  serviceKey?: string;
  maxAttempts?: number;
  /** Injeta o envio de resposta (default: providerManager.sendMessage). */
  sendReply?: (accountId: string, to: string, text: string) => Promise<unknown>;
  /** Injeta o transporte HTTP (default: global fetch). */
  fetchImpl?: typeof fetch;
}

export function createIncomingForwarder(opts: IncomingForwardOptions) {
  const maxAttempts = opts.maxAttempts ?? MAX_FORWARD_ATTEMPTS;
  const sendReply = opts.sendReply ?? ((accountId: string, to: string, text: string) => {
    const account = providerManager.getAccount(accountId);
    if (!account) return Promise.resolve({ success: false, error: 'ACCOUNT_NOT_FOUND' });
    return account.sendMessage(to, { text });
  });
  const fetchImpl = opts.fetchImpl ?? fetch;
  const url = opts.backendUrl.replace(/\/+$/, '');

  /**
   * Cabeçalhos de autenticação da conta.
   *
   * Precedência: credencial explícita da conta → mapa de contas → chave única
   * legada. Sem nenhuma delas devolve `{}`, e o backend responde 401 (visível
   * no log) em vez de gravar no tenant errado.
   */
  function authHeaders(accountId: string): Record<string, string> {
    if (opts.getCredentials) {
      // Sem credencial para esta conta → `{}` (e o backend recusa 401). Nunca
      // cai para a chave legada: uma conta nova herdaria a credencial de outra.
      return opts.getCredentials(accountId) || {};
    }
    if (opts.serviceKey) {
      return { 'X-GasFlow-Key': opts.serviceKey, 'X-GasFlow-Account': accountId };
    }
    return {};
  }

  if (!url) {
    logger.warn('incoming.bridge.disabled', { reason: 'GASFLOW_BACKEND_URL não configurado' });
  }

  /** Converte a mensagem bruta para o contrato IncomingMessageRequest do backend.
   *
   * sender_phone: apenas dígitos (8–20 chars) — o schema do backend rejeita
   * JIDs. Cobre os sufixos dos 3 engines: @s.whatsapp.net (Baileys),
   * @s.whatsapp.net (contatos 1:1) e @g.us (grupos, filtrados antes).
   */
  function buildPayload(accountId: string, raw: RawIncomingMessage) {
    const from = raw.from ?? '';
    const senderPhone = normalizePhone(from);
    const messageId =
      (typeof raw.id === 'object' && raw.id ? raw.id._serialized : raw.id as string) || `local-${Date.now()}`;
    if (!senderPhone) {
      logger.warn('incoming.forward.invalid_sender', { account: accountId, from });
    }
    return {
      account_id: accountId,
      sender_phone: senderPhone ?? '',
      provider_message_id: messageId,
      text: raw.body ?? '',
      message_type: raw.type ? String(raw.type).toUpperCase() : 'TEXT',
      from_me: false,
      // Nome do contato no celular de quem recebe (pushName) — o backend usa
      // para auto-cadastro/upgrade do cliente no CRM.
      sender_name: (raw.pushName ?? raw.notifyName ?? '').trim() || undefined,
      timestamp: raw.timestamp ? new Date(Number(raw.timestamp) * 1000).toISOString() : undefined,
    };
  }

  async function attemptForward(accountId: string, payload: ReturnType<typeof buildPayload>): Promise<boolean> {
    let lastError = '';
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      try {
        const res = await fetchImpl(`${url}/whatsapp/incoming`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...authHeaders(accountId),
          },
          body: JSON.stringify(payload),
        });
        if (res.ok) {
          const data = (await res.json().catch(() => null)) as {
            outbound_text?: string | null;
            outbound_to?: string | null;
          } | null;
          if (data?.outbound_text && data?.outbound_to) {
            await sendReply(accountId, data.outbound_to, data.outbound_text);
            logger.info('incoming.reply.sent', { account: accountId, to: data.outbound_to });
          }
          return true;
        }
        lastError = `HTTP ${res.status}`;
        if (res.status >= 400 && res.status < 500) {
          // Erro de contrato/auth — retentar não ajuda.
          logger.warn('incoming.forward.rejected', { account: accountId, status: res.status });
          return false;
        }
      } catch (err) {
        lastError = err instanceof Error ? err.message : String(err);
      }
      if (attempt < maxAttempts) {
        await new Promise((r) => setTimeout(r, FORWARD_BASE_DELAY_MS * 2 ** (attempt - 1)));
      }
    }
    logger.warn('incoming.forward.failed', { account: accountId, error: lastError, attempts: maxAttempts });
    return false;
  }

  /** Ponto de entrada usado pelos listeners do provider-manager. */
  return async function forward(accountId: string, raw: RawIncomingMessage): Promise<void> {
    if (!url) return;
    if (!raw || raw.fromMe) return;
    // Mensagens de grupo (author presente) — fora do escopo do bot 1:1.
    if (raw.author) return;
    const from = raw.from ?? '';
    if (!from || !from.includes('@')) return;
    // Era LID: JIDs @lid e canais/status não são telefones — não criar conversa.
    // (O Baileys 7 fornece remoteJidAlt com o PN real; o engine já normaliza.)
    if (from.endsWith('@lid') || from.endsWith('@broadcast') || from.endsWith('@newsletter')) return;

    const payload = buildPayload(accountId, raw);
    // Sem telefone utilizável (8–20 dígitos) o backend rejeitaria (422) —
    // não adianta retentar; desiste silenciosamente.
    if (!payload.sender_phone) return;
    await attemptForward(accountId, payload);
  };
}

/** Forwarder padrão (config de ambiente): credencial por conta. */
export const forwardIncomingMessage = createIncomingForwarder({
  backendUrl: BACKEND_URL,
  getCredentials: serviceHeaders,
});
