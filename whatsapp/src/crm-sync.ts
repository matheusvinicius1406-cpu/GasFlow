/**
 * CRM Sync — empurra contatos do WhatsApp para o CRM do backend.
 *
 * Origem dos contatos: catálogo 1:1 do engine (getJids no Baileys;
 * getContacts do Baileys, já normalizado pelo provider-manager).
 * Destino: POST {GASFLOW_BACKEND_URL}/whatsapp/contacts/sync-batch com
 * `X-GasFlow-Account` + `X-GasFlow-Key` da conta de origem.
 *
 * P0 multiempresa: a credencial é POR CONTA. Antes, uma chave global fazia o
 * backend gravar todos os contatos em `tenant_id="default"` — em deploy
 * multiempresa isso punha contatos da empresa B no CRM da empresa A. Agora o
 * tenant vem da conta resolvida pelo backend.
 *
 * Tolerante a falhas: erro de rede nunca derruba o serviço; lotes de 100.
 */

import { providerManager } from './provider/provider-manager.js';
import { hasServiceCredential, serviceHeaders } from './service-credentials.js';
import { logger } from './log.js';

const BACKEND_URL = (process.env.GASFLOW_BACKEND_URL || '').replace(/\/+$/, '');

const BATCH_SIZE = Number(process.env.BATCH_SYNC_SIZE || 100);
const TIMEOUT_MS = 15_000;

export interface CrmSyncResult {
  sent: number;
  batches: number;
  ok: boolean;
  error?: string;
}

/** Coleta contatos 1:1 da conta (formato provider-neutral) e empurra ao CRM. */
export async function syncAccountToCrm(accountId: string): Promise<CrmSyncResult> {
  if (!BACKEND_URL) {
    return { sent: 0, batches: 0, ok: false, error: 'GASFLOW_BACKEND_URL não configurado' };
  }
  const account = providerManager.getAccount(accountId);
  if (!account || !account.isConnected()) {
    return { sent: 0, batches: 0, ok: false, error: `Conta ${accountId} não conectada` };
  }

  // Sem credencial própria o backend recusaria (401) — falha explícita e cedo,
  // em vez de mandar lotes que serão descartados um a um.
  if (!hasServiceCredential(accountId)) {
    logger.warn('crm-sync.no_credential', { account: accountId });
    return { sent: 0, batches: 0, ok: false, error: `Credencial de serviço ausente para ${accountId}` };
  }

  const contacts = await account.getContacts();
  const oneToOne = contacts.filter((c) => !c.isGroup && c.phone);
  const payload = oneToOne.map((c) => ({
    telefone: c.phone,
    nome: c.name || c.pushName || null,
    is_whatsapp: true,
  }));

  let sent = 0;
  let batches = 0;
  for (let i = 0; i < payload.length; i += BATCH_SIZE) {
    const batch = payload.slice(i, i + BATCH_SIZE);
    try {
      const res = await fetch(`${BACKEND_URL}/whatsapp/contacts/sync-batch`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...serviceHeaders(accountId),
        },
        body: JSON.stringify({ contacts: batch }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      });
      if (!res.ok) {
        logger.warn('crm-sync.batch.rejected', { account: accountId, status: res.status, batch: batch.length });
        continue;
      }
      sent += batch.length;
      batches += 1;
    } catch (err) {
      logger.warn('crm-sync.batch.failed', {
        account: accountId,
        error: err instanceof Error ? err.message : String(err),
      });
    }
  }

  logger.info('crm-sync.done', { account: accountId, contacts: payload.length, sent, batches });
  return { sent, batches, ok: batches > 0 || payload.length === 0 };
}

/** Sync de todas as contas conectadas (chamado no boot e pela rota manual). */
export async function syncAllToCrm(): Promise<Record<string, CrmSyncResult>> {
  const results: Record<string, CrmSyncResult> = {};
  for (const accountId of providerManager.getAccountIds()) {
    const account = providerManager.getAccount(accountId);
    if (account?.isConnected()) {
      results[accountId] = await syncAccountToCrm(accountId);
    }
  }
  return results;
}
