/**
 * Importação da carteira recuperada (protótipo antigo) para o banco do
 * serviço WhatsApp.
 *
 * Regras de projeto:
 * - A fonte é aberta SOMENTE LEITURA; nada é alterado nela.
 * - Padrão é PREVIEW (dry-run): nada é gravado. Gravar exige `--apply`.
 * - Idempotente: contato já existente (por jid ou telefone normalizado) não é
 *   duplicado; no máximo o nome vazio é enriquecido.
 * - Nunca remove nem sobrescreve dados existentes.
 * - Preserva opt-in/opt-out (`contact_preferences`) e `customers`.
 * - Relatório em JSON com telefones mascarados.
 *
 * Uso:
 *   npx tsx scripts/import-wallet.ts --source "<app.db>" [--apply] [--report <arquivo>]
 */

import { DatabaseSync } from 'node:sqlite';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const args = new Map<string, string | true>();
for (let i = 2; i < process.argv.length; i += 1) {
  const a = process.argv[i];
  if (!a.startsWith('--')) continue;
  const next = process.argv[i + 1];
  if (next && !next.startsWith('--')) {
    args.set(a.slice(2), next);
    i += 1;
  } else {
    args.set(a.slice(2), true);
  }
}

const sourcePath = String(args.get('source') ?? '');
const apply = args.get('apply') === true;
if (!sourcePath || !fs.existsSync(sourcePath)) {
  console.error('Informe --source "<caminho do app.db de origem>".');
  process.exit(2);
}

const dataDir = process.env.DATA_DIR ?? path.join(here, '..', 'data');
const targetPath = path.join(dataDir, 'app.db');
if (!fs.existsSync(targetPath)) {
  console.error('Banco de destino não encontrado:', targetPath);
  process.exit(2);
}

/** Telefone só com dígitos, sem zeros à esquerda. */
function normPhone(raw: unknown): string | null {
  if (raw === null || raw === undefined) return null;
  const digits = String(raw).replace(/\D/g, '').replace(/^0+/, '');
  return digits.length >= 10 && digits.length <= 15 ? digits : null;
}

function mask(phone: string | null): string {
  if (!phone) return '(vazio)';
  return `${phone.slice(0, 2)}${'*'.repeat(Math.max(0, phone.length - 6))}${phone.slice(-4)}`;
}

const src = new DatabaseSync(sourcePath, { readOnly: true });
const srcContacts = src
  .prepare('SELECT id, phone, jid, name, push_name, business_name, is_business, is_group FROM contacts')
  .all() as Array<Record<string, any>>;
const srcLists = src.prepare('SELECT id, name, description FROM lists').all() as Array<Record<string, any>>;
const srcMemberships = src.prepare('SELECT list_id, contact_id FROM list_contacts').all() as Array<Record<string, any>>;
const srcCustomers = src.prepare('SELECT id, contact_id, customer_status FROM customers').all() as Array<Record<string, any>>;
const srcPrefs = src.prepare('SELECT customer_id, marketing_status, source FROM contact_preferences').all() as Array<Record<string, any>>;

const tgt = new DatabaseSync(targetPath, { readOnly: !apply });
tgt.exec('PRAGMA busy_timeout = 5000;');

const existingContacts = tgt.prepare('SELECT id, jid, phone, name FROM contacts').all() as Array<Record<string, any>>;
const existingByJid = new Map<string, Record<string, any>>();
const existingByPhone = new Map<string, Record<string, any>>();
for (const row of existingContacts) {
  existingByJid.set(String(row.jid), row);
  const p = normPhone(row.phone);
  if (p) existingByPhone.set(p, row);
}
const existingLists = tgt.prepare('SELECT id, name FROM lists').all() as Array<Record<string, any>>;
const listIdByName = new Map(existingLists.map((l) => [String(l.name), Number(l.id)]));
const existingCustomerContactIds = new Set(
  (tgt.prepare('SELECT contact_id FROM customers').all() as Array<Record<string, any>>).map((r) => Number(r.contact_id)),
);

type Planned = {
  sourceId: number;
  jid: string;
  phone: string | null;
  name: string | null;
  pushName: string | null;
  businessName: string | null;
  isBusiness: number;
  isGroup: number;
  action: 'insert' | 'skip_existing' | 'enrich_name';
  targetId?: number;
};

const plan: Planned[] = [];
const skipped: Array<{ reason: string; masked: string; jid?: string }> = [];
const seenPhones = new Map<string, number>();
const seenJids = new Set<string>();

for (const row of srcContacts) {
  const sourceId = Number(row.id);
  const phone = normPhone(row.phone);
  let jid = String(row.jid ?? '').trim();
  const isGroup = Number(row.is_group) === 1 || jid.endsWith('@g.us');
  const isBroadcast = jid.endsWith('@broadcast');

  if (isBroadcast) {
    skipped.push({ reason: 'broadcast', masked: mask(phone) });
    continue;
  }
  // @lid sem telefone não é endereçável: não serve para CRM nem para envio.
  if (jid.endsWith('@lid') && !phone) {
    skipped.push({ reason: 'lid_sem_telefone', masked: mask(phone), jid: jid.slice(-6) });
    continue;
  }
  if (jid.endsWith('@lid') && phone) jid = `${phone}@c.us`;
  if (!isGroup && !phone) {
    skipped.push({ reason: 'sem_telefone', masked: mask(phone) });
    continue;
  }
  if (!jid) jid = phone ? `${phone}@c.us` : '';
  if (!jid) {
    skipped.push({ reason: 'sem_jid', masked: mask(phone) });
    continue;
  }

  // Duplicidade dentro da própria carteira: mantém a primeira ocorrência com nome.
  const key = isGroup ? jid : (phone as string);
  const first = isGroup ? (seenJids.has(jid) ? 1 : undefined) : seenPhones.get(key);
  if (first !== undefined) {
    skipped.push({ reason: 'duplicado_na_fonte', masked: mask(phone) });
    continue;
  }
  if (isGroup) seenJids.add(jid);
  else seenPhones.set(key, sourceId);

  const existing = existingByJid.get(jid) ?? (phone ? existingByPhone.get(phone) : undefined);
  if (existing) {
    const targetName = String(existing.name ?? '').trim();
    const sourceName = String(row.name ?? '').trim();
    plan.push({
      sourceId, jid, phone,
      name: sourceName || null,
      pushName: (row.push_name as string) ?? null,
      businessName: (row.business_name as string) ?? null,
      isBusiness: Number(row.is_business) || 0,
      isGroup: isGroup ? 1 : 0,
      action: !targetName && sourceName ? 'enrich_name' : 'skip_existing',
      targetId: Number(existing.id),
    });
  } else {
    plan.push({
      sourceId, jid, phone,
      name: String(row.name ?? '').trim() || null,
      pushName: (row.push_name as string) ?? null,
      businessName: (row.business_name as string) ?? null,
      isBusiness: Number(row.is_business) || 0,
      isGroup: isGroup ? 1 : 0,
      action: 'insert',
    });
  }
}

const listsToCreate = srcLists.filter((l) => !listIdByName.has(String(l.name)));
const contactIdMap = new Map<number, number>();
for (const p of plan) if (p.targetId) contactIdMap.set(p.sourceId, p.targetId);

let insertedContacts = 0;
let enrichedContacts = 0;
let createdLists = 0;
let insertedMemberships = 0;
let createdCustomers = 0;
let createdPrefs = 0;
let membershipSkipped = 0;

if (apply) {
  tgt.exec('BEGIN IMMEDIATE');
  try {
    const insertContact = tgt.prepare(
      `INSERT INTO contacts (phone, jid, name, push_name, business_name, is_business, is_group)
       VALUES (?, ?, ?, ?, ?, ?, ?)`,
    );
    const enrich = tgt.prepare(
      `UPDATE contacts SET name = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
       WHERE id = ? AND (name IS NULL OR TRIM(name) = '')`,
    );
    for (const p of plan) {
      if (p.action === 'insert') {
        const info = insertContact.run(p.phone, p.jid, p.name, p.pushName, p.businessName, p.isBusiness, p.isGroup);
        contactIdMap.set(p.sourceId, Number(info.lastInsertRowid));
        insertedContacts += 1;
      } else if (p.action === 'enrich_name' && p.targetId) {
        enrich.run(p.name, p.targetId);
        enrichedContacts += 1;
      }
    }

    const insertList = tgt.prepare('INSERT INTO lists (name, description) VALUES (?, ?)');
    for (const l of listsToCreate) {
      const info = insertList.run(String(l.name), (l.description as string) ?? null);
      listIdByName.set(String(l.name), Number(info.lastInsertRowid));
      createdLists += 1;
    }

    const addMembership = tgt.prepare(
      'INSERT OR IGNORE INTO list_contacts (list_id, contact_id) VALUES (?, ?)',
    );
    for (const m of srcMemberships) {
      const listId = listIdByName.get(String(srcLists.find((l) => Number(l.id) === Number(m.list_id))?.name ?? ''));
      const contactId = contactIdMap.get(Number(m.contact_id));
      if (!listId || !contactId) {
        membershipSkipped += 1;
        continue;
      }
      const info = addMembership.run(listId, contactId);
      if (Number(info.changes) > 0) insertedMemberships += 1;
    }

    const insertCustomer = tgt.prepare('INSERT INTO customers (contact_id, customer_status) VALUES (?, ?)');
    const insertPref = tgt.prepare(
      'INSERT INTO contact_preferences (customer_id, marketing_status, source) VALUES (?, ?, ?)',
    );
    const customerIdMap = new Map<number, number>();
    for (const c of srcCustomers) {
      const contactId = contactIdMap.get(Number(c.contact_id));
      if (!contactId || existingCustomerContactIds.has(contactId)) continue;
      const info = insertCustomer.run(contactId, String(c.customer_status));
      customerIdMap.set(Number(c.id), Number(info.lastInsertRowid));
      createdCustomers += 1;
    }
    for (const pref of srcPrefs) {
      const cid = customerIdMap.get(Number(pref.customer_id));
      if (!cid) continue;
      insertPref.run(cid, String(pref.marketing_status), (pref.source as string) ?? 'import-wallet');
      createdPrefs += 1;
    }

    tgt.exec('COMMIT');
  } catch (err) {
    tgt.exec('ROLLBACK');
    throw err;
  }
}

const inserts = plan.filter((p) => p.action === 'insert');

const report = {
  generatedAt: new Date().toISOString(),
  mode: apply ? 'APPLIED' : 'PREVIEW (dry-run)',
  source: { path: sourcePath, contacts: srcContacts.length, lists: srcLists.length, memberships: srcMemberships.length, customers: srcCustomers.length, preferences: srcPrefs.length },
  target: { path: targetPath, contactsBefore: existingContacts.length, listsBefore: existingLists.length },
  plan: {
    contactsToInsert: inserts.length,
    contactsAlreadyPresent: plan.filter((p) => p.action === 'skip_existing').length,
    contactsToEnrichName: plan.filter((p) => p.action === 'enrich_name').length,
    contactsWithPhone: inserts.filter((p) => p.phone).length,
    groups: inserts.filter((p) => p.isGroup === 1).length,
    business: inserts.filter((p) => p.isBusiness === 1).length,
    listsToCreate: listsToCreate.length,
    memberships: srcMemberships.length,
    customersToCreate: srcCustomers.length,
    preferencesToCreate: srcPrefs.length,
    skipped: skipped.reduce<Record<string, number>>((acc, s) => ((acc[s.reason] = (acc[s.reason] ?? 0) + 1), acc), {}),
  },
  applied: apply
    ? { insertedContacts, enrichedContacts, createdLists, insertedMemberships, createdCustomers, createdPrefs, membershipSkipped }
    : null,
  sample: inserts.slice(0, 5).map((p) => ({ phone: mask(p.phone), name: p.name ? `${p.name.slice(0, 3)}***` : null, group: p.isGroup === 1 })),
};

const reportPath = String(args.get('report') ?? path.join(dataDir, '..', 'export', `wallet-import-${apply ? 'applied' : 'preview'}-${Date.now()}.json`));
fs.mkdirSync(path.dirname(reportPath), { recursive: true });
fs.writeFileSync(reportPath, JSON.stringify(report, null, 2));
console.log(JSON.stringify(report, null, 2));
console.log('report:', reportPath);

src.close();
tgt.close();
