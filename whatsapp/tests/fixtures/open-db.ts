/**
 * Fixture de integração: abre o banco real do serviço WhatsApp pelo `db.ts`.
 * Usada pelos testes de seleção segura de banco (processo separado, porque o
 * módulo abre a conexão no import).
 */
import { db } from '../../src/db.js';

const row = db.prepare('SELECT COUNT(*) AS c FROM contacts').get() as { c: number };
const tables = db
  .prepare("SELECT COUNT(*) AS c FROM sqlite_master WHERE type = 'table' AND name IN ('contacts','customers','campaigns')")
  .get() as { c: number };
console.log(`OPENED contacts=${Number(row.c)} core_tables=${Number(tables.c)}`);
db.close();
