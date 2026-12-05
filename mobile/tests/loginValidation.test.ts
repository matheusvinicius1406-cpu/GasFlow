/**
 * Validação do formulário de login (pura, sem tocar na autenticação).
 *
 * O entregador não digita endereço de servidor: o app resolve o Home Server
 * sozinho (`endpoints.ts` + `connectionManager.ts`). Aqui garantimos que o
 * formulário só chama `doLogin` com usuário e senha bem formados.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  connectionLabel,
  hasLoginErrors,
  serverHostname,
  validateLoginForm,
} from "../src/logic/loginValidation.ts";

test("formulário completo e válido não tem erros", () => {
  const errors = validateLoginForm({ username: "entregador", password: "segredo" });
  assert.deepEqual(errors, {});
  assert.equal(hasLoginErrors(errors), false);
});

test("usuário e senha obrigatórios", () => {
  const errors = validateLoginForm({ username: "", password: "" });
  assert.equal(errors.username, "Informe o usuário.");
  assert.equal(errors.password, "Informe a senha.");
  assert.equal(hasLoginErrors(errors), true);
});

test("usuário só com espaços é rejeitado", () => {
  const errors = validateLoginForm({ username: "   ", password: "x" });
  assert.match(errors.username ?? "", /usuário/i);
});

test("serverHostname extrai o host sem depender de URL global", () => {
  assert.equal(serverHostname("http://127.0.0.1:8000"), "127.0.0.1:8000");
  assert.equal(serverHostname("  https://painel.gasflow.example.com  "), "painel.gasflow.example.com");
  assert.equal(serverHostname("http://192.168.0.211/api/v1"), "192.168.0.211");
  assert.equal(serverHostname("127.0.0.1:8000"), null);
  assert.equal(serverHostname("ftp://host"), null);
  assert.equal(serverHostname(""), null);
});

test("rótulo do indicador de conexão", () => {
  assert.equal(connectionLabel("lan"), "LAN");
  assert.equal(connectionLabel("cloud"), "Nuvem");
  assert.equal(connectionLabel("offline"), "Offline");
  assert.equal(connectionLabel("checking"), "Verificando conexão");
});
