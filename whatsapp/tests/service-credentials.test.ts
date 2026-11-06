/**
 * Testes da credencial de serviço POR CONTA (P0 multiempresa).
 *
 * O ponto crítico: uma conta sem credencial própria NÃO pode herdar a chave de
 * outra. Antes, uma chave global autenticava todas as contas e o backend
 * resolvia tudo para `tenant_id="default"`.
 */

import { describe, it } from 'node:test';
import assert from 'node:assert/strict';

import { createServiceCredentials } from '../src/service-credentials';

describe('service-credentials — mapa por conta', () => {
  it('resolve a chave da conta correta', () => {
    const creds = createServiceCredentials({
      GASFLOW_ACCOUNT_KEYS: JSON.stringify({ primary: 'k-primary', secundaria: 'k-sec' }),
    });
    assert.deepEqual(creds.serviceHeaders('primary'), {
      'X-GasFlow-Key': 'k-primary',
      'X-GasFlow-Account': 'primary',
    });
    assert.deepEqual(creds.serviceHeaders('secundaria'), {
      'X-GasFlow-Key': 'k-sec',
      'X-GasFlow-Account': 'secundaria',
    });
  });

  it('conta sem entrada no mapa não recebe credencial nenhuma', () => {
    const creds = createServiceCredentials({
      GASFLOW_ACCOUNT_KEYS: JSON.stringify({ primary: 'k-primary' }),
    });
    assert.deepEqual(creds.serviceHeaders('conta_nova'), {});
    assert.equal(creds.hasServiceCredential('conta_nova'), false);
  });

  it('não usa a chave legada quando o mapa por conta existe', () => {
    const creds = createServiceCredentials({
      GASFLOW_ACCOUNT_KEYS: JSON.stringify({ primary: 'k-primary' }),
      MARCOS_GAS_API_KEY: 'chave-legada-global',
    });
    // `secundaria` não está no mapa e NÃO herda a chave legada.
    assert.deepEqual(creds.serviceHeaders('secundaria'), {});
    // A conta primária usa a chave do mapa, não a legada.
    assert.equal(creds.serviceHeaders('primary')['X-GasFlow-Key'], 'k-primary');
  });

  it('JSON inválido cai para vazio (fail-closed), sem vazar conteúdo', () => {
    const creds = createServiceCredentials({ GASFLOW_ACCOUNT_KEYS: '{nao-e-json' });
    assert.deepEqual(creds.serviceHeaders('primary'), {});
    assert.deepEqual(creds.configuredAccountIds(), []);
  });

  it('formato não-objeto é recusado', () => {
    const creds = createServiceCredentials({ GASFLOW_ACCOUNT_KEYS: '["a","b"]' });
    assert.deepEqual(creds.configuredAccountIds(), []);
  });

  it('ignora entradas com valor não-string ou vazio', () => {
    const creds = createServiceCredentials({
      GASFLOW_ACCOUNT_KEYS: JSON.stringify({ a: '', b: 42, c: 'ok' }),
    });
    assert.deepEqual(creds.configuredAccountIds(), ['c']);
  });
});

describe('service-credentials — compatibilidade single-tenant', () => {
  it('chave legada vale somente para a conta primária', () => {
    const creds = createServiceCredentials({ MARCOS_GAS_API_KEY: 'chave-legada' });
    assert.equal(creds.primaryAccountId, 'primary');
    assert.deepEqual(creds.serviceHeaders('primary'), {
      'X-GasFlow-Key': 'chave-legada',
      'X-GasFlow-Account': 'primary',
    });
    assert.deepEqual(creds.serviceHeaders('secundaria'), {});
  });

  it('GASFLOW_SERVICE_KEY tem precedência sobre MARCOS_GAS_API_KEY', () => {
    const creds = createServiceCredentials({
      GASFLOW_SERVICE_KEY: 'nova',
      MARCOS_GAS_API_KEY: 'antiga',
    });
    assert.equal(creds.serviceHeaders('primary')['X-GasFlow-Key'], 'nova');
  });

  it('conta primária configurável', () => {
    const creds = createServiceCredentials({
      MARCOS_GAS_API_KEY: 'k',
      GASFLOW_PRIMARY_ACCOUNT_ID: 'conta-marcos',
    });
    assert.equal(creds.primaryAccountId, 'conta-marcos');
    assert.deepEqual(creds.serviceHeaders('conta-marcos'), {
      'X-GasFlow-Key': 'k',
      'X-GasFlow-Account': 'conta-marcos',
    });
  });

  it('sem nenhuma configuração não emite cabeçalho', () => {
    const creds = createServiceCredentials({});
    assert.deepEqual(creds.serviceHeaders('primary'), {});
  });

  it('expõe apenas os IDs, nunca as chaves', () => {
    const creds = createServiceCredentials({
      GASFLOW_ACCOUNT_KEYS: JSON.stringify({ a: 'segredo-a' }),
    });
    assert.deepEqual(creds.configuredAccountIds(), ['a']);
    assert.equal(creds.configuredAccountIds().includes('segredo-a'), false);
  });
});
