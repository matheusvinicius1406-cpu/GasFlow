import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { DatabaseSync } from 'node:sqlite';

import {
  CANONICAL_DB_FILENAME,
  DbPathError,
  LEGACY_DB_FILENAME,
  resolveDbPath,
} from '../src/dbPath.js';

const FIXTURE = path.resolve('tests/fixtures/open-db.ts');

function tempDir(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'gasflow-wa-db-'));
}

function openViaService(dataDir: string, extraEnv: Record<string, string> = {}) {
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    DATA_DIR: dataDir,
    ...extraEnv,
  };
  delete env.WA_DB_PATH;
  if ('WA_DB_PATH' in extraEnv) env.WA_DB_PATH = extraEnv.WA_DB_PATH;
  return spawnSync(process.execPath, ['--import', 'tsx', FIXTURE], {
    cwd: path.resolve('.'),
    env,
    encoding: 'utf8',
  });
}

function seedDb(filePath: string, contactPhone: string): void {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const db = new DatabaseSync(filePath);
  db.exec(`
    CREATE TABLE IF NOT EXISTS contacts (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      phone TEXT,
      jid TEXT NOT NULL UNIQUE,
      name TEXT,
      push_name TEXT,
      business_name TEXT,
      is_business INTEGER NOT NULL DEFAULT 0,
      is_group INTEGER NOT NULL DEFAULT 0,
      last_seen_at TEXT NOT NULL DEFAULT 'x',
      created_at TEXT NOT NULL DEFAULT 'x',
      updated_at TEXT NOT NULL DEFAULT 'x'
    );
  `);
  db.prepare('INSERT OR IGNORE INTO contacts (phone, jid) VALUES (?, ?)').run(
    contactPhone,
    `${contactPhone}@s.whatsapp.net`,
  );
  db.close();
}

function countContacts(filePath: string): number {
  const db = new DatabaseSync(filePath, { readOnly: true });
  try {
    return Number((db.prepare('SELECT COUNT(*) AS c FROM contacts').get() as { c: number }).c);
  } finally {
    db.close();
  }
}

test('1. nenhum banco existe: cria o canonico em instalacao nova', () => {
  const dir = tempDir();
  const res = openViaService(dir);
  assert.equal(res.status, 0, res.stderr);
  assert.ok(fs.existsSync(path.join(dir, CANONICAL_DB_FILENAME)));
  assert.ok(!fs.existsSync(path.join(dir, LEGACY_DB_FILENAME)));
  assert.match(res.stdout, /OPENED contacts=0 core_tables=3/);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('2. somente app.db legado: mantem compatibilidade e nao cria canonico', () => {
  const dir = tempDir();
  seedDb(path.join(dir, LEGACY_DB_FILENAME), '11999990001');
  const res = openViaService(dir);
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /OPENED contacts=1/);
  assert.ok(!fs.existsSync(path.join(dir, CANONICAL_DB_FILENAME)));
  assert.equal(countContacts(path.join(dir, LEGACY_DB_FILENAME)), 1);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('3. somente banco canonico: inicializa normalmente e preserva contatos', () => {
  const dir = tempDir();
  seedDb(path.join(dir, CANONICAL_DB_FILENAME), '11999990002');
  const res = openViaService(dir);
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /OPENED contacts=1/);
  assert.equal(countContacts(path.join(dir, CANONICAL_DB_FILENAME)), 1);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('4. ambos existem com conteudos diferentes: para com erro seguro', () => {
  const dir = tempDir();
  const legacy = path.join(dir, LEGACY_DB_FILENAME);
  const canonical = path.join(dir, CANONICAL_DB_FILENAME);
  seedDb(legacy, '11999990003');
  seedDb(canonical, '11999990004');
  const res = openViaService(dir);
  assert.notEqual(res.status, 0);
  assert.match(res.stderr + res.stdout, /Ambiguidade de banco/);
  // Nao mescla nem apaga: cada arquivo mantem seu contato original.
  assert.equal(countContacts(legacy), 1);
  assert.equal(countContacts(canonical), 1);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('4b. ambos existem identicos: usa canonico sem erro', () => {
  const dir = tempDir();
  const legacy = path.join(dir, LEGACY_DB_FILENAME);
  const canonical = path.join(dir, CANONICAL_DB_FILENAME);
  seedDb(legacy, '11999990005');
  fs.copyFileSync(legacy, canonical);
  const res = openViaService(dir);
  assert.equal(res.status, 0, res.stderr);
  assert.match(res.stdout, /OPENED contacts=1/);
  assert.match(res.stdout, /"source":"canonical"/);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('5. WA_DB_PATH inexistente: erro claro e nenhum banco criado', () => {
  const dir = tempDir();
  const missing = path.join(dir, 'nao-existe', 'x.sqlite3');
  const res = openViaService(dir, { WA_DB_PATH: missing });
  assert.notEqual(res.status, 0);
  assert.match(res.stderr + res.stdout, /WA_DB_PATH/);
  assert.ok(!fs.existsSync(missing));
  assert.ok(!fs.existsSync(path.join(dir, CANONICAL_DB_FILENAME)));
  fs.rmSync(dir, { recursive: true, force: true });
});

test('5b. WA_DB_PATH aponta para diretorio: erro claro', () => {
  const dir = tempDir();
  const res = openViaService(dir, { WA_DB_PATH: dir });
  assert.notEqual(res.status, 0);
  assert.match(res.stderr + res.stdout, /nao aponta para um arquivo/);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('6. banco existente corrompido: falha sem criar base vazia por cima', () => {
  const dir = tempDir();
  const legacy = path.join(dir, LEGACY_DB_FILENAME);
  const garbage = Buffer.from('isto-nao-e-um-banco-sqlite-valido'.repeat(200));
  fs.writeFileSync(legacy, garbage);
  const before = fs.readFileSync(legacy);
  const res = openViaService(dir);
  assert.notEqual(res.status, 0);
  assert.match(res.stderr + res.stdout, /integrity_check|corromp|not a database/i);
  assert.deepEqual(fs.readFileSync(legacy), before);
  assert.ok(!fs.existsSync(path.join(dir, CANONICAL_DB_FILENAME)));
  fs.rmSync(dir, { recursive: true, force: true });
});

test('7. reexecucao e idempotente', () => {
  const dir = tempDir();
  const first = openViaService(dir);
  assert.equal(first.status, 0, first.stderr);
  const canonical = path.join(dir, CANONICAL_DB_FILENAME);
  seedDb(canonical, '11999990006');
  const second = openViaService(dir);
  assert.equal(second.status, 0, second.stderr);
  assert.match(second.stdout, /OPENED contacts=1/);
  assert.equal(countContacts(canonical), 1);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('8. backup VACUUM INTO e restauracao preservam os contatos', () => {
  const dir = tempDir();
  const canonical = path.join(dir, CANONICAL_DB_FILENAME);
  seedDb(canonical, '11999990007');
  const ok = openViaService(dir);
  assert.equal(ok.status, 0, ok.stderr);

  const backup = path.join(dir, 'backup.sqlite3');
  const src = new DatabaseSync(canonical);
  src.exec(`VACUUM INTO '${backup.replace(/'/g, "''")}'`);
  src.close();

  assert.equal(countContacts(backup), 1);
  const restoredDir = tempDir();
  fs.copyFileSync(backup, path.join(restoredDir, CANONICAL_DB_FILENAME));
  const restored = openViaService(restoredDir);
  assert.equal(restored.status, 0, restored.stderr);
  assert.match(restored.stdout, /OPENED contacts=1/);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.rmSync(restoredDir, { recursive: true, force: true });
});

test('resolveDbPath puro: diretorio sem permissao de escrita falha de forma controlada', () => {
  const dir = tempDir();
  const blocker = path.join(dir, 'arquivo-no-lugar-do-dir');
  fs.writeFileSync(blocker, 'x');
  // DATA_DIR aponta para um caminho cujo pai eh um arquivo: mkdir falha.
  assert.throws(
    () => resolveDbPath({ env: { DATA_DIR: path.join(blocker, 'data') }, cwd: dir }),
    (err: unknown) => err instanceof DbPathError && err.code === 'DATA_DIR_UNWRITABLE',
  );
  fs.rmSync(dir, { recursive: true, force: true });
});
