/**
 * Validação do formulário de login (pura, sem tocar na autenticação).
 *
 * A autenticação em si continua em `wired.tsx` e não foi alterada; aqui
 * garantimos que o formulário só chama `doLogin` com dados bem formados.
 */
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  connectionLabel,
  hasLoginErrors,
  validateLoginForm,
} from "../src/logic/loginValidation.ts";

test("formulário completo e válido não tem erros", () => {
  const errors = validateLoginForm({
    server: "http://192.168.1.10",
    username: "entregador",
    password: "segredo",
  });
  assert.deepEqual(errors, {});
  assert.equal(hasLoginErrors(errors), false);
});

test("HTTPS também é aceito", () => {
  const errors = validateLoginForm({
    server: "https://gasflow.example.com",
    username: "entregador",
    password: "segredo",
  });
  assert.deepEqual(errors, {});
});

test("usuário e senha obrigatórios", () => {
  const errors = validateLoginForm({ server: "http://10.0.2.2:8000", username: "", password: "" });
  assert.equal(errors.username, "Informe o usuário.");
  assert.equal(errors.password, "Informe a senha.");
  assert.equal(hasLoginErrors(errors), true);
});

test("servidor vazio", () => {
  const errors = validateLoginForm({ server: "   ", username: "a", password: "b" });
  assert.match(errors.server ?? "", /endereço do servidor/i);
});

test("servidor sem protocolo é rejeitado com dica clara", () => {
  const errors = validateLoginForm({ server: "192.168.1.10", username: "a", password: "b" });
  assert.match(errors.server ?? "", /http:\/\/IP_DO_SERVIDOR/);
});

test("protocolo não suportado e espaços são rejeitados", () => {
  assert.match(
    validateLoginForm({ server: "ftp://host", username: "a", password: "b" }).server ?? "",
    /http/,
  );
  assert.match(
    validateLoginForm({ server: "http://host com espaço", username: "a", password: "b" }).server ??
      "",
    /espaços/,
  );
});

test("rótulo do indicador de conexão", () => {
  assert.equal(connectionLabel("lan"), "LAN");
  assert.equal(connectionLabel("cloud"), "Nuvem");
  assert.equal(connectionLabel("offline"), "Offline");
  assert.equal(connectionLabel("checking"), "Verificando conexão");
});
