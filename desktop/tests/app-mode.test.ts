/**
 * Modo operacional do Desktop (§8): Home Server (central) x instalação local.
 *
 * O bug original: `backendUrl()` fazia `http://127.0.0.1:${porta}` a partir de
 * `gasflowApiUrl` — **descartava o host**. Era impossível apontar o app para o
 * Home Server, e o Desktop operava sempre contra o SQLite local.
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";

import {
  backendUrl,
  isLoopbackHost,
  normalizeServerUrl,
  planServicesForMode,
  resolveServer,
} from "../src/main/app-helpers";

describe("normalizeServerUrl", () => {
  it("aceita HTTPS remoto", () => {
    const r = normalizeServerUrl("https://gasflow.exemplo.com");
    assert.equal(r.error, undefined);
    assert.equal(r.baseUrl, "https://gasflow.exemplo.com");
    assert.equal(r.isRemote, true);
  });

  it("remove barra final e preserva subcaminho", () => {
    assert.equal(normalizeServerUrl("https://gasflow.exemplo.com/app/").baseUrl, "https://gasflow.exemplo.com/app");
  });

  it("preserva porta", () => {
    assert.equal(normalizeServerUrl("https://gasflow.exemplo.com:8443").baseUrl, "https://gasflow.exemplo.com:8443");
  });

  it("exige HTTPS para host remoto", () => {
    const r = normalizeServerUrl("http://gasflow.exemplo.com");
    assert.equal(r.baseUrl, "");
    assert.match(String(r.error), /HTTPS/);
  });

  it("permite HTTP em loopback (desenvolvimento)", () => {
    assert.equal(normalizeServerUrl("http://localhost:8000").error, undefined);
    assert.equal(normalizeServerUrl("http://127.0.0.1:8000").error, undefined);
  });

  it("recusa protocolo não HTTP", () => {
    for (const raw of ["file:///c:/etc/passwd", "javascript:alert(1)", "data:text/html,oi", "ftp://x/y"]) {
      assert.equal(normalizeServerUrl(raw).baseUrl, "", `deveria recusar ${raw}`);
    }
  });

  it("recusa credenciais embutidas na URL", () => {
    const r = normalizeServerUrl("https://user:senha@gasflow.exemplo.com");
    assert.equal(r.baseUrl, "");
    assert.match(String(r.error), /credenciais/);
  });

  it("recusa query string e fragmento", () => {
    assert.equal(normalizeServerUrl("https://gasflow.exemplo.com?a=1").baseUrl, "");
    assert.equal(normalizeServerUrl("https://gasflow.exemplo.com#x").baseUrl, "");
  });

  it("recusa URL vazia ou inválida", () => {
    assert.equal(normalizeServerUrl("").baseUrl, "");
    assert.equal(normalizeServerUrl("   ").baseUrl, "");
    assert.equal(normalizeServerUrl("nao-e-url").baseUrl, "");
  });
});

describe("isLoopbackHost", () => {
  it("reconhece loopback", () => {
    for (const h of ["localhost", "127.0.0.1", "::1", "[::1]", "LOCALHOST"]) {
      assert.equal(isLoopbackHost(h), true, h);
    }
  });

  it("não confunde host remoto com loopback", () => {
    for (const h of ["gasflow.exemplo.com", "192.168.0.10", "10.0.0.1", "127.0.0.1.evil.com"]) {
      assert.equal(isLoopbackHost(h), false, h);
    }
  });
});

describe("resolveServer", () => {
  it("modo local mantém o comportamento histórico (loopback)", () => {
    const r = resolveServer("local", "http://localhost:8000", "");
    assert.equal(r.mode, "local");
    assert.equal(r.baseUrl, "http://127.0.0.1:8000");
    assert.equal(r.isRemote, false);
    assert.equal(r.runLocalServices, true);
  });

  it("modo central usa a URL do Home Server", () => {
    const r = resolveServer("central", "http://localhost:8000", "https://gasflow.exemplo.com");
    assert.equal(r.baseUrl, "https://gasflow.exemplo.com");
    assert.equal(r.isRemote, true);
    // Não sobe backend local: evita segundo banco.
    assert.equal(r.runLocalServices, false);
    assert.equal(r.error, undefined);
  });

  it("modo central sem URL é fail-closed (não cai para loopback)", () => {
    const r = resolveServer("central", "http://localhost:8000", "");
    assert.equal(r.runLocalServices, false);
    assert.equal(r.baseUrl, "");
    assert.ok(r.error, "deveria reportar erro de configuração");
  });

  it("modo central com URL HTTP remota recusa", () => {
    const r = resolveServer("central", "http://localhost:8000", "http://gasflow.exemplo.com");
    assert.equal(r.baseUrl, "");
    assert.ok(r.error);
  });

  it("modo central aceita Home Server na LAN por HTTPS", () => {
    const r = resolveServer("central", "", "https://192.168.0.10");
    assert.equal(r.baseUrl, "https://192.168.0.10");
    assert.equal(r.isRemote, true);
  });

  it("modo central aceita loopback por HTTP (homologação local)", () => {
    const r = resolveServer("central", "", "http://127.0.0.1:8088");
    assert.equal(r.baseUrl, "http://127.0.0.1:8088");
    assert.equal(r.isRemote, false);
    assert.equal(r.runLocalServices, false);
  });

  it("modo desconhecido é tratado como local", () => {
    const r = resolveServer(undefined as never, "http://localhost:9000", "");
    assert.equal(r.mode, "local");
    assert.equal(r.baseUrl, "http://127.0.0.1:9000");
  });
});

describe("planServicesForMode", () => {
  it("modo local mantém o plano histórico", () => {
    const plan = planServicesForMode({ waEnabled: true, waAutoReply: true, printerEnabled: true }, true);
    assert.equal(plan.whatsapp, true);
    assert.equal(plan.assistant, true);
    assert.equal(plan.printer, true);
  });

  it("modo central não sobe gateway WhatsApp nem assistente locais", () => {
    const plan = planServicesForMode({ waEnabled: true, waAutoReply: true, printerEnabled: true }, false);
    assert.equal(plan.whatsapp, false);
    assert.equal(plan.assistant, false);
    // Impressão continua local por natureza (a impressora está na máquina).
    assert.equal(plan.printer, true);
  });
});

describe("regressão: backendUrl local", () => {
  it("continua derivando a porta e forçando loopback", () => {
    assert.equal(backendUrl("http://localhost:8123"), "http://127.0.0.1:8123");
    assert.equal(backendUrl(""), "http://127.0.0.1:8000");
  });
});
