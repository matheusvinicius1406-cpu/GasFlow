/**
 * Credenciais de serviço por conta WhatsApp (P0 multiempresa).
 *
 * Antes, o gateway autenticava no backend com UMA chave global
 * (`MARCOS_GAS_API_KEY`), e o backend a traduzia em `tenant_id="default"`. Com
 * mais de uma empresa no deploy, contatos e conversas de todas caíam no CRM do
 * tenant de bootstrap.
 *
 * Agora o backend exige o par:
 *
 *     X-GasFlow-Account: <account_id>
 *     X-GasFlow-Key:     <segredo da conta>
 *
 * e resolve o tenant a partir da CONTA em `whatsapp_accounts`. Este módulo é o
 * lado do gateway dessa mudança: escolhe a chave da conta que está enviando.
 *
 * Configuração
 * ------------
 * - `GASFLOW_ACCOUNT_KEYS` — JSON `{"primary":"<segredo>","secundaria":"..."}`.
 *   É a forma recomendada e a única que serve multiempresa.
 *
 * - `GASFLOW_SERVICE_KEY` / `MARCOS_GAS_API_KEY` (legado) — chave única, aplicada
 *   **somente** à conta `GASFLOW_PRIMARY_ACCOUNT_ID` (default `primary`). Mantém
 *   a instalação atual funcionando após a migração
 *   (`b7d3e1f9a2c4_whatsapp_account_tenants`), que mapeou essa conta para o
 *   tenant de bootstrap. Não é fallback silencioso: a conta precisa existir no
 *   banco e a chave precisa bater com o hash gravado.
 *
 * Nenhuma chave é logada. O log informa apenas quais contas ficaram SEM
 * credencial (por id), que é a informação necessária para o operador agir.
 */

import { logger } from './log.js';

type Env = Record<string, string | undefined>;

/**
 * Cria o resolvedor de credenciais a partir de um ambiente.
 *
 * Fábrica (em vez de ler `process.env` direto no módulo) para permitir testar
 * cada configuração sem depender da ordem de importação dos módulos.
 */
export function createServiceCredentials(env: Env = process.env) {
  const LEGACY_KEY = env.GASFLOW_SERVICE_KEY || env.MARCOS_GAS_API_KEY || '';
  const LEGACY_ACCOUNT = env.GASFLOW_PRIMARY_ACCOUNT_ID || 'primary';

  const parseAccountKeys = (): Record<string, string> => {
    const raw = env.GASFLOW_ACCOUNT_KEYS;
    if (!raw) return {};
    try {
      const parsed = JSON.parse(raw) as unknown;
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        logger.error('service-credentials.invalid_format', {
          reason: 'GASFLOW_ACCOUNT_KEYS deve ser um objeto JSON',
        });
        return {};
      }
      const out: Record<string, string> = {};
      for (const [accountId, key] of Object.entries(parsed as Record<string, unknown>)) {
        if (typeof key === 'string' && key.length > 0) out[accountId] = key;
      }
      return out;
    } catch {
      // Nunca imprime o valor — só o fato de ter falhado.
      logger.error('service-credentials.invalid_json', { var: 'GASFLOW_ACCOUNT_KEYS' });
      return {};
    }
  };

  const accountKeys: Record<string, string> = (() => {
    const map = parseAccountKeys();
    // Compatibilidade com o deploy single-tenant: a chave legada vale para a
    // conta primária, e só para ela.
    if (LEGACY_KEY && !map[LEGACY_ACCOUNT]) {
      map[LEGACY_ACCOUNT] = LEGACY_KEY;
    }
    return map;
  })();

  /**
   * Cabeçalhos de serviço para uma conta.
   *
   * Devolve `{}` quando a conta não tem credencial configurada. Nesse caso o
   * backend recusa a chamada (401) — o que é o comportamento desejado: melhor
   * falhar de forma visível do que enviar sem autenticação de conta.
   */
  const serviceHeaders = (accountId: string): Record<string, string> => {
    const key = accountKeys[accountId];
    if (!key) return {};
    return { 'X-GasFlow-Key': key, 'X-GasFlow-Account': accountId };
  };

  const hasServiceCredential = (accountId: string): boolean => Boolean(accountKeys[accountId]);

  const configuredAccountIds = (): string[] => Object.keys(accountKeys);

  const warnMissingCredentials = (accountIds: string[]): void => {
    const missing = accountIds.filter((id) => !hasServiceCredential(id));
    if (missing.length > 0) {
      logger.warn('service-credentials.missing', { accounts: missing });
    }
  };

  return {
    primaryAccountId: LEGACY_ACCOUNT,
    serviceHeaders,
    hasServiceCredential,
    configuredAccountIds,
    warnMissingCredentials,
  };
}

/** Instância ligada a `process.env` (uso normal em runtime). */
export const {
  primaryAccountId: PRIMARY_ACCOUNT_ID,
  serviceHeaders,
  hasServiceCredential,
  configuredAccountIds,
  warnMissingCredentials,
} = createServiceCredentials();
