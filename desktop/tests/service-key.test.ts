/**
 * Credenciais de serviço — geração.
 *
 * O gate exige fonte criptográfica, formato estável e ausência de colisão em
 * amostra. Entropia NÃO se prova comparando duas chaves; o que se verifica
 * aqui é o contrato observável (fonte `node:crypto`, 32 bytes, 43 chars
 * base64url, unicidade) — a garantia vem do CSPRNG do sistema operacional.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import {
  SERVICE_KEY_ENTROPY_BYTES,
  SERVICE_KEY_PATTERN,
  generateServiceKey,
  isServiceKey,
} from "../src/main/service-key";

test("gera 32 bytes (256 bits) em base64url sem padding", () => {
  assert.equal(SERVICE_KEY_ENTROPY_BYTES, 32);
  const key = generateServiceKey();
  assert.equal(key.length, 43, "32 bytes em base64url = 43 caracteres");
  assert.match(key, SERVICE_KEY_PATTERN);
  assert.equal(key.includes("="), false, "sem padding");
  assert.equal(key.includes("+"), false, "base64url, não base64 padrão");
  assert.equal(key.includes("/"), false, "base64url, não base64 padrão");
  // 32 bytes decodificados — confirma o tamanho real da entropia.
  assert.equal(Buffer.from(key, "base64url").length, 32);
});

test("não reutiliza Math.random nem timestamp previsível", () => {
  const key = generateServiceKey();
  assert.equal(/^\d{13}/.test(key), false, "não começa com o timestamp em ms");
  assert.equal(key.includes(String(Date.now()).slice(0, 8)), false);
  const source = generateServiceKey.toString();
  assert.equal(source.includes("Math.random"), false);
});

test("amostra de 500 chaves não tem duplicatas", () => {
  const keys = new Set<string>();
  for (let i = 0; i < 500; i += 1) keys.add(generateServiceKey());
  assert.equal(keys.size, 500);
});

test("isServiceKey valida o formato provisionado", () => {
  assert.equal(isServiceKey(generateServiceKey()), true);
  assert.equal(isServiceKey("print-alguma-coisa"), false, "formato legado não é novo");
  assert.equal(isServiceKey("a".repeat(42)), false);
  assert.equal(isServiceKey("a".repeat(44)), false);
  assert.equal(isServiceKey("a".repeat(42) + "="), false);
  assert.equal(isServiceKey(""), false);
  assert.equal(isServiceKey(null), false);
  assert.equal(isServiceKey(123), false);
});
