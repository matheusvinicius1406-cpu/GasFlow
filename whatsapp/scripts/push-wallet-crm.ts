/**
 * Push único da carteira já importada (banco do gateway) para o CRM do backend.
 *
 * Por que existe: o `crm-sync.ts` normal só empurra contatos de uma conta
 * CONECTADA (getContacts vem do engine). O pareamento está adiado por decisão
 * operacional, mas a carteira recuperada precisa estar no CRM para homologação.
 * Este script usa o MESMO contrato (`POST /whatsapp/contacts/sync-batch`,
 * X-GasFlow-Account + X-GasFlow-Key) e o MESMO banco — não é um gateway
 * paralelo, é um backfill manual e idempotente (upsert por telefone).
 *
 * Uso:
 *   npx tsx scripts/push-wallet-crm.ts            # prévia (não envia)
 *   npx tsx scripts/push-wallet-crm.ts --apply    # envia em lotes de 100
 */

import 'dotenv/config';
import { DatabaseSync } from 'node:sqlite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  PRIMARY_ACCOUNT_ID,
  hasServiceCredential,
  serviceHeaders,
} from '../src/service-credentials.js';

const here = path.dirname(fileURLToPath(import.meta.url));
const apply = process.argv.includes('--apply');
const batchArg = process.argv.find((a) => a.startsWith('--batch='));
const BATCH_SIZE = Math.min(Math.max(Number(batchArg?.split('=')[1] ?? 100) || 100, 1), 500);
const limitArg = process.argv.find((a) => a.startsWith('--limit='));
const LIMIT = limitArg ? Math.max(Number(limitArg.split('=')[1]) || 0, 0) : 0;
const offsetArg = process.argv.find((a) => a.startsWith('--offset='));
const OFFSET = offsetArg ? Math.max(Number(offsetArg.split('=')[1]) || 0, 0) : 0;
const BACKEND = (process.env.GASFLOW_BACKEND_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
const ACCOUNT = process.env.GASFLOW_PRIMARY_ACCOUNT_ID || PRIMARY_ACCOUNT_ID;

const dataDir = process.env.DATA_DIR ?? path.join(here, '..', 'data');
const dbPath = path.join(dataDir, 'app.db');

if (!hasServiceCredential(ACCOUNT)) {
  console.error(`Credencial de serviço ausente para a conta "${ACCOUNT}" (GASFLOW_ACCOUNT_KEYS/env).`);
  process.exit(2);
}

const db = new DatabaseSync(dbPath, { readOnly: true });

type Row = {
  phone: string;
  name: string | null;
  push_name: string | null;
  is_group: number;
  marketing_status: string | null;
};

const rows = db
  .prepare(
    `SELECT c.phone AS phone,
            c.name AS name,
            c.push_name AS push_name,
            c.is_group AS is_group,
            cp.marketing_status AS marketing_status
       FROM contacts c
       LEFT JOIN customers cu ON cu.contact_id = c.id
       LEFT JOIN contact_preferences cp ON cp.customer_id = cu.id
      WHERE c.is_group = 0 AND COALESCE(c.phone, '') <> ''`,
  )
  .all() as Row[];
db.close();

const byPhone = new Map<string, Row>();
for (const r of rows) {
  const phone = String(r.phone).replace(/\D/g, '').replace(/^0+/, '');
  if (phone.length < 10 || phone.length > 15) continue;
  const prev = byPhone.get(phone);
  // Mantém o registro com nome e, na dúvida, o status de marketing mais restritivo.
  const priority = (s: string | null | undefined) =>
    s === 'BLOCKED' ? 4 : s === 'OPTED_OUT' ? 3 : s === 'SUPPRESSED' ? 2 : s === 'OPTED_IN' ? 1 : 0;
  if (!prev || (!prev.name && r.name) || priority(r.marketing_status) > priority(prev.marketing_status)) {
    byPhone.set(phone, { ...r, phone });
  } else if (r.name && !prev.name) {
    prev.name = r.name;
  }
}

const contacts = [...byPhone.values()].sort((a, b) => a.phone.localeCompare(b.phone));
const slice = contacts.slice(OFFSET, LIMIT > 0 ? OFFSET + LIMIT : undefined);
const optedOut = slice.filter((c) => c.marketing_status === 'OPTED_OUT').length;
console.log(
  JSON.stringify(
    {
      mode: apply ? 'APPLIED' : 'PREVIEW',
      backend: BACKEND,
      account: ACCOUNT,
      db: dbPath,
      totalContacts: contacts.length,
      window: { offset: OFFSET, limit: LIMIT || 'rest' },
      contacts: slice.length,
      optedOut,
      batches: Math.ceil(slice.length / BATCH_SIZE),
    },
    null,
    2,
  ),
);

if (!apply) {
  console.log('Prévia apenas. Use --apply para enviar ao CRM.');
  process.exit(0);
}

let sent = 0;
let created = 0;
let updated = 0;
let errors = 0;
let failedBatches = 0;

for (let i = 0; i < slice.length; i += BATCH_SIZE) {
  const batch = slice.slice(i, i + BATCH_SIZE).map((c) => ({
    telefone: c.phone,
    nome: c.name || c.push_name || null,
    is_whatsapp: true,
    ...(c.marketing_status && c.marketing_status !== 'UNKNOWN'
      ? { marketing_status: c.marketing_status }
      : {}),
  }));

  try {
    const res = await fetch(`${BACKEND}/whatsapp/contacts/sync-batch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...serviceHeaders(ACCOUNT) },
      body: JSON.stringify({ contacts: batch }),
      signal: AbortSignal.timeout(60_000),
    });
    if (!res.ok) {
      failedBatches += 1;
      console.error(`lote ${i / BATCH_SIZE + 1}: HTTP ${res.status}`);
      continue;
    }
    const data = (await res.json()) as {
      created?: number;
      updated?: number;
      errors?: number;
      total?: number;
    };
    sent += data.total ?? batch.length;
    created += data.created ?? 0;
    updated += data.updated ?? 0;
    errors += data.errors ?? 0;
    const done = Math.min(i + BATCH_SIZE, slice.length);
    console.log(
      `lote ${i / BATCH_SIZE + 1}: +${data.created ?? 0} novos, ${data.updated ?? 0} atualizados, ${data.errors ?? 0} erros (${done}/${slice.length})`,
    );
  } catch (err) {
    failedBatches += 1;
    console.error(`lote ${i / BATCH_SIZE + 1}: ${err instanceof Error ? err.message : String(err)}`);
  }
}

console.log(
  JSON.stringify({ applied: { sent, created, updated, errors, failedBatches } }, null, 2),
);
if (failedBatches > 0 || errors > 0) process.exitCode = 1;
