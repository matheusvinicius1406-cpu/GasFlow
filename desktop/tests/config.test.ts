/**
 * Testes de config (dist/main/config.js): defaults + merge de settings.json.
 * Stub do módulo electron para rodar em node puro (userData → tmp dir).
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import fs from "node:fs";
import os from "node:os";
import Module from "node:module";
import { createRequire } from "node:module";

const origRequire = Module.prototype.require;

/** Roda `fn` com o módulo electron stubulado (app.getPath → tmp). */
function withStubbedElectron(userDataDir: string, fn: () => void) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  Module.prototype.require = function (this: unknown, id: string) {
    if (id === "electron") {
      return { app: { getPath: () => userDataDir ?? tmp, isPackaged: false } };
    }
    return origRequire.apply(this, arguments as unknown as Parameters<typeof origRequire>);
  };
  try {
    fn();
  }
  finally {
    Module.prototype.require = origRequire;
  }
}

const req = createRequire(__filename);
// eslint-disable-next-line @typescript-eslint/no-var-requires
const cfgPath = path.resolve(__dirname, "../dist/main/config.js");

test("defaults: waEnabled=true, waPort=3101 e merge com settings.json", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    const cfg = req(cfgPath);
    // Sem settings.json: defaults completos
    const s1 = cfg.loadSettings();
    assert.equal(s1.waEnabled, true, "waEnabled default deve ser true");
    assert.equal(s1.waPort, 3101);
    assert.equal((s1 as Record<string, unknown>).ollamaTextModel, undefined, "config sem resíduo Ollama");
    assert.ok(String(s1.waApiKey).startsWith("wa-"), "waApiKey gerada na 1ª execução");
    assert.ok(s1.backendAdminPassword.length > 0, "senha admin gerada na 1ª execução");
    assert.ok(fs.existsSync(path.join(tmp, "LOGIN.txt")), "LOGIN.txt escrito");

    // settings.json existente: merge respeita valores salvos (mantendo as
    // chaves geradas na 1ª execução — é o que o app grava na prática).
    fs.writeFileSync(
      path.join(tmp, "settings.json"),
      JSON.stringify({
        waPort: 3200,
        waEnabled: false,
        waApiKey: s1.waApiKey,
        backendAdminPassword: s1.backendAdminPassword,
      }),
      "utf-8",
    );
    const s2 = cfg.loadSettings();
    assert.equal(s2.waPort, 3200, "merge deve preservar waPort salvo");
    assert.equal(s2.waEnabled, false, "merge deve preservar waEnabled=false");
    // keys sensíveis persistidas entre loads
    assert.equal(s2.waApiKey, s1.waApiKey);
    assert.equal(s2.backendAdminPassword, s1.backendAdminPassword);
  });
});

test("migração remove waWebPanel/Ollama do settings.json preservando preferências", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    delete req.cache[req.resolve(cfgPath)];
    fs.writeFileSync(
      path.join(tmp, "settings.json"),
      JSON.stringify({
        waPort: 3300,
        waEnabled: false,
        waAutoReply: true,
        printerName: "Minha Impressora",
        waWebPanel: { enabled: true },
        ollamaBaseUrl: "http://localhost:11434",
        ollamaTextModel: "llama3.2",
        ollamaVisionModel: "llama3.2-vision",
        restoreSession: true,
      }),
      "utf-8",
    );
    const cfg = req(cfgPath);
    const s = cfg.loadSettings();
    assert.equal(s.waPort, 3300, "preferência preservada");
    assert.equal(s.waEnabled, false, "preferência preservada");
    assert.equal(s.waAutoReply, true, "preferência preservada");
    assert.equal(s.printerName, "Minha Impressora", "preferência preservada");
    assert.equal(s.restoreSession, true, "política de restauração preservada");
    const persisted = JSON.parse(fs.readFileSync(path.join(tmp, "settings.json"), "utf-8"));
    assert.equal("waWebPanel" in persisted, false, "waWebPanel removido");
    assert.equal("ollamaBaseUrl" in persisted, false, "ollamaBaseUrl removido");
    assert.equal("ollamaTextModel" in persisted, false, "ollamaTextModel removido");
    assert.equal("ollamaVisionModel" in persisted, false, "ollamaVisionModel removido");
    assert.equal(persisted.waPort, 3300, "arquivo migrado mantém preferências");
  });
});

test("saveSettings persiste e loadSettings relê o mesmo valor", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    const cfg = req(cfgPath);
    const s = cfg.loadSettings();
    s.waAutoReply = true;
    s.waEnabled = false;
    cfg.saveSettings(s);
    const again = cfg.loadSettings();
    assert.equal(again.waAutoReply, true);
    assert.equal(again.waEnabled, false);
  });
});

test("settings.json corrompido cai nos defaults e regenera chaves", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    // Limpa o cache: sem isso o config.js avaliado é o do teste anterior
    // (app.getPath aponta para o tmp antigo — module cache do Node).
    delete req.cache[req.resolve(cfgPath)];
    const cfg = req(cfgPath);
    // JSON inválido
    fs.writeFileSync(path.join(tmp, "settings.json"), "{invalid json!!", "utf-8");
    const s = cfg.loadSettings();
    assert.equal(s.waEnabled, true, "default waEnabled");
    assert.equal(s.waPort, 3101, "default waPort");
    assert.ok(String(s.waApiKey).startsWith("wa-"), "waApiKey regenerada");
    assert.ok(s.backendAdminPassword.length > 0, "backendAdminPassword regenerada");
    // settings.json não-objeto (ex.: string) também cai nos defaults
    fs.writeFileSync(path.join(tmp, "settings.json"), '"apenas string"', "utf-8");
    const s2 = cfg.loadSettings();
    assert.equal(s2.waPort, 3101);
  });
});

test("modo local gera credenciais de serviço com 256 bits base64url", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    delete req.cache[req.resolve(cfgPath)];
    const cfg = req(cfgPath);
    const s = cfg.loadSettings();
    assert.equal(s.mode, "local", "default é modo local");
    for (const field of ["printServiceKey", "relayServiceKey"]) {
      assert.match(String(s[field]), /^[A-Za-z0-9_-]{43}$/, `${field} deve ser base64url de 32 bytes`);
      assert.equal(String(s[field]).startsWith("print-"), false, "sem o formato antigo previsível");
    }
    assert.notEqual(s.printServiceKey, s.relayServiceKey, "credenciais independentes");
  });
});

test("modo central NÃO gera chave local de impressão/relay", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    delete req.cache[req.resolve(cfgPath)];
    fs.writeFileSync(path.join(tmp, "settings.json"), JSON.stringify({ mode: "central" }), "utf-8");
    const cfg = req(cfgPath);
    const s = cfg.loadSettings();
    assert.equal(s.mode, "central");
    // Uma chave gerada aqui não existe no Home Server: só produziria 401.
    assert.equal(s.printServiceKey, "", "nenhuma chave local gerada no modo central");
    assert.equal(s.relayServiceKey, "", "nenhuma chave local gerada no modo central");
    assert.equal(s.deviceServiceKey, "", "credencial do dispositivo vem do administrador");
  });
});

// ── generateKey() — segredos legados com fonte criptográfica ──────────────
// `waApiKey` (WHATSAPP_SERVICE_KEY/MARCOS_GAS_API_KEY) e `backendAdminPassword`
// (ADMIN_PASSWORD) são credenciais de autenticação: a geração precisa usar o
// CSPRNG do SO. Entropia não se prova comparando chaves — verifica-se o
// contrato observável (formato, origem da fonte, unicidade em amostra).

const LEGACY_KEY_HEX = /^[0-9a-f]{64}$/; // randomBytes(32) em hex

test("generateKey mantém o formato prefixo + 32 bytes em hex", () => {
  delete req.cache[req.resolve(cfgPath)];
  const cfg = req(cfgPath);
  const wa = cfg.generateKey("wa");
  const admin = cfg.generateKey("admin");
  assert.ok(wa.startsWith("wa-"), "prefixo legado wa- preservado");
  assert.ok(admin.startsWith("admin-"), "prefixo legado admin- preservado");
  assert.match(wa.slice(3), LEGACY_KEY_HEX, "32 bytes (256 bits) em hex");
  assert.match(admin.slice(6), LEGACY_KEY_HEX, "32 bytes (256 bits) em hex");
  // Hex decodificado = 32 bytes reais de entropia.
  assert.equal(Buffer.from(wa.slice(3), "hex").length, 32);
});

test("generateKey não usa Math.random nem timestamp previsível", () => {
  delete req.cache[req.resolve(cfgPath)];
  const cfg = req(cfgPath);
  const source = cfg.generateKey.toString();
  assert.equal(source.includes("Math.random"), false, "fonte não criptográfica banida");
  assert.equal(source.includes("Date.now"), false, "sufixo de tempo previsível banido");
  assert.equal(source.includes("randomBytes"), true, "CSPRNG do node:crypto");
  const key = cfg.generateKey("wa");
  assert.equal(/^\d{13}/.test(key.slice(3)), false, "sem timestamp em ms no sufixo");
  assert.equal(key.includes(String(Date.now()).slice(0, 8)), false);
});

test("generateKey: amostra de 500 chaves não tem duplicatas", () => {
  delete req.cache[req.resolve(cfgPath)];
  const cfg = req(cfgPath);
  const keys = new Set();
  for (let i = 0; i < 500; i += 1) keys.add(cfg.generateKey("wa"));
  assert.equal(keys.size, 500);
});

test("chaves geradas na 1ª execução usam o formato novo e são estáveis", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "gf-cfg-test-"));
  withStubbedElectron(tmp, () => {
    delete req.cache[req.resolve(cfgPath)];
    const cfg = req(cfgPath);
    const s = cfg.loadSettings();
    assert.match(String(s.waApiKey), /^wa-[0-9a-f]{64}$/, "waApiKey nova: formato CSPRNG");
    assert.match(String(s.backendAdminPassword), /^admin-[0-9a-f]{64}$/, "senha admin nova: formato CSPRNG");
    // Estabilidade entre loads (segredo persistido, não regenerado).
    const again = cfg.loadSettings();
    assert.equal(again.waApiKey, s.waApiKey);
    assert.equal(again.backendAdminPassword, s.backendAdminPassword);
  });
});
