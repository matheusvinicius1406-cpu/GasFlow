/**
 * Testes do auto-update próprio do Desktop (dist/main/updater.js).
 *
 * Não há electron-updater nem GitHub Releases: o updater consulta
 * `/api/v1/system/updates/check` no servidor GasFlow, baixa o instalador,
 * valida tamanho/SHA-256/assinatura e só então instala. Cobre os cenários
 * obrigatórios: offline, disponível, já atualizado, manifesto ausente,
 * download interrompido, hash inválido, falha de instalação e rollback.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import Module from "node:module";
import { createRequire } from "node:module";

const origRequire = Module.prototype.require;
Module.prototype.require = function (this: unknown, id: string) {
  if (id === "electron") {
    return {
      app: { isPackaged: false, getPath: () => os.tmpdir(), getVersion: () => "1.4.0", quit: () => undefined },
      BrowserWindow: { getAllWindows: () => [] },
      ipcMain: { handle: () => undefined },
    };
  }
  return origRequire.apply(this, arguments as unknown as Parameters<typeof origRequire>);
};

const req = createRequire(__filename);
// eslint-disable-next-line @typescript-eslint/no-var-requires
const updater = req("../dist/main/updater.js") as typeof import("../src/main/updater.ts");

const {
  createUpdateManager,
  compareSemver,
  FRIENDLY_CHECK_FAILED,
  FRIENDLY_DOWNLOAD_FAILED,
  FRIENDLY_INCOMPATIBLE,
  FRIENDLY_INSTALL_FAILED,
  FRIENDLY_INTEGRITY_FAILED,
  FRIENDLY_INVALID_PACKAGE,
} = updater;

const BASE_URL = "https://updates.test";
const PACKAGE_BODY = Buffer.from("instalador-gasflow-desktop-1.4.1");
const PACKAGE_SHA = createHash("sha256").update(PACKAGE_BODY).digest("hex");

function release(overrides: Record<string, unknown> = {}) {
  return {
    component: "desktop",
    channel: "stable",
    version: "1.4.1",
    build_id: "1.4.1+test",
    release_date: "2027-01-01",
    published_at: "2027-01-01T00:00:00.000Z",
    status: "published",
    mandatory: false,
    minimum_supported_version: "1.4.0",
    platforms: [process.platform],
    sha256: PACKAGE_SHA,
    size_bytes: PACKAGE_BODY.length,
    url: `${BASE_URL}/updates/releases/stable/GasFlow-Desktop-Setup-1.4.1.exe`,
    notes: ["Correções da versão."],
    rollout: { percentage: 100 },
    ...overrides,
  };
}

function checkPayload(status: string, extra: Record<string, unknown> = {}) {
  return {
    status,
    component: "desktop",
    channel: "stable",
    current_version: "1.4.0",
    latest_version: "1.4.1",
    mandatory: status === "mandatory_update",
    reason: status === "update_available" ? "new_version" : status,
    message: "Mensagem",
    release: status === "up_to_date" ? null : release(),
    checked_at: "2027-01-01T00:00:00.000Z",
    ...extra,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function tempPaths() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gasflow-updater-"));
  return {
    dir,
    cacheFile: path.join(dir, "cache.json"),
    downloadDir: path.join(dir, "downloads"),
  };
}

function makeManager(options: {
  checkFetch?: (url: string, init?: RequestInit) => Promise<Response>;
  downloadFetch?: (url: string, init?: RequestInit) => Promise<Response>;
  extra?: Partial<Parameters<typeof createUpdateManager>[0]>;
} = {}) {
  const paths = tempPaths();
  const calls: string[] = [];
  const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push(url);
    if (url.includes("/api/v1/system/updates/check")) {
      if (options.checkFetch) return options.checkFetch(url, init);
      return jsonResponse(checkPayload("update_available"));
    }
    if (options.downloadFetch) return options.downloadFetch(url, init);
    return new Response(PACKAGE_BODY, { status: 200 });
  }) as typeof fetch;
  const manager = createUpdateManager({
    appVersion: () => "1.4.0",
    channel: () => "stable",
    baseUrl: () => BASE_URL,
    clientId: "cliente-teste",
    fetchFn,
    cacheFile: paths.cacheFile,
    downloadDir: paths.downloadDir,
    timeoutMs: 500,
    maxCheckAttempts: 2,
    retryBaseDelayMs: 0,
    sleep: async () => undefined,
    log: () => undefined,
    ...options.extra,
  });
  return { manager, calls, paths };
}

test("estado inicial é idle e comparação de versões funciona", () => {
  const { manager } = makeManager();
  const state = manager.get();
  assert.equal(state.status, "idle");
  assert.equal(state.version, null);
  assert.equal(state.progress, 0);
  assert.equal(state.error, null);
  assert.equal(compareSemver("1.4.1", "1.4.0"), 1);
  assert.equal(compareSemver("1.4.1", "1.4.1"), 0);
  assert.equal(compareSemver("1.4.0", "1.4.1"), -1);
});

test("sem servidor configurado não bloqueia: erro amigável e código técnico", async () => {
  const { manager } = makeManager({ extra: { baseUrl: () => null } });
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_CHECK_FAILED);
  assert.equal(state.errorCode, "base_url_unavailable");
});

test("servidor indisponível: retry/backoff e mensagem amigável (sem expor erro técnico)", async () => {
  let attempts = 0;
  const sleeps: number[] = [];
  const { manager } = makeManager({
    checkFetch: async () => {
      attempts += 1;
      throw new Error("ECONNREFUSED 10.0.0.1:443");
    },
    extra: {
      sleep: async (ms: number) => {
        sleeps.push(ms);
      },
      maxCheckAttempts: 3,
      retryBaseDelayMs: 100,
    },
  });
  const state = await manager.checkForUpdates();
  assert.equal(attempts, 3);
  assert.deepEqual(sleeps, [100, 200]);
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_CHECK_FAILED);
  assert.equal(state.errorCode, "network_error");
  assert.ok(!state.error?.includes("ECONNREFUSED"));
});

test("timeout de consulta vira erro amigável", async () => {
  const { manager } = makeManager({
    checkFetch: (_url, init) =>
      new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () =>
          reject(new DOMException("Aborted", "AbortError")),
        );
      }),
    extra: { timeoutMs: 20, maxCheckAttempts: 1 },
  });
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "error");
  assert.equal(state.errorCode, "timeout");
  assert.equal(state.error, FRIENDLY_CHECK_FAILED);
});

test("já atualizado: up-to-date sem download", async () => {
  const { manager } = makeManager({
    checkFetch: async () => jsonResponse(checkPayload("up_to_date", { latest_version: "1.4.0" })),
  });
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "up-to-date");
  assert.equal(state.version, "1.4.0");
  assert.equal(state.release, null);
  assert.equal(state.error, null);
});

test("atualização disponível: expõe versão, notas e release", async () => {
  const { manager, calls } = makeManager();
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "available");
  assert.equal(state.version, "1.4.1");
  assert.deepEqual(state.notes, ["Correções da versão."]);
  assert.equal(state.release?.sha256, PACKAGE_SHA);
  assert.equal(state.mandatory, false);
  const url = new URL(calls[0]);
  assert.equal(url.pathname, "/api/v1/system/updates/check");
  assert.equal(url.searchParams.get("component"), "desktop");
  assert.equal(url.searchParams.get("channel"), "stable");
  assert.equal(url.searchParams.get("current_version"), "1.4.0");
  assert.equal(url.searchParams.get("client_id"), "cliente-teste");
});

test("atualização obrigatória é sinalizada", async () => {
  const { manager } = makeManager({
    checkFetch: async () => jsonResponse(checkPayload("mandatory_update")),
  });
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "available");
  assert.equal(state.mandatory, true);
});

test("manifesto inexistente (unavailable) e pacote inválido não quebram o app", async () => {
  const missing = makeManager({
    checkFetch: async () =>
      jsonResponse(checkPayload("unavailable", { release: null, reason: "manifest_not_found" })),
  });
  const missingState = await missing.manager.checkForUpdates();
  assert.equal(missingState.status, "error");
  assert.equal(missingState.error, FRIENDLY_CHECK_FAILED);
  assert.equal(missingState.errorCode, "manifest_not_found");

  const invalid = makeManager({
    checkFetch: async () =>
      jsonResponse(checkPayload("invalid_package", { reason: "package_invalid", release: null })),
  });
  const invalidState = await invalid.manager.checkForUpdates();
  assert.equal(invalidState.status, "error");
  assert.equal(invalidState.error, FRIENDLY_INVALID_PACKAGE);
  assert.equal(invalidState.errorCode, "invalid_package");
});

test("atualização incompatível mostra mensagem específica", async () => {
  const { manager } = makeManager({
    checkFetch: async () =>
      jsonResponse(checkPayload("incompatible", { reason: "platform_unsupported", release: null })),
  });
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "incompatible");
  assert.equal(state.error, FRIENDLY_INCOMPATIBLE);
  assert.equal(state.reason, "platform_unsupported");
});

test("cache da última resposta válida é usado quando o servidor fica indisponível", async () => {
  let online = true;
  const { manager } = makeManager({
    checkFetch: async () => {
      if (!online) throw new Error("offline");
      return jsonResponse(checkPayload("update_available"));
    },
  });
  const first = await manager.checkForUpdates();
  assert.equal(first.status, "available");
  assert.equal(first.fromCache, false);

  online = false;
  const second = await manager.checkForUpdates();
  assert.equal(second.status, "available");
  assert.equal(second.fromCache, true);
  assert.equal(second.version, "1.4.1");
  assert.equal(second.release?.sha256, PACKAGE_SHA);
});

test("sem internet e sem cache: não foi possível verificar", async () => {
  const { manager } = makeManager({
    checkFetch: async () => {
      throw new Error("getaddrinfo ENOTFOUND updates.test");
    },
  });
  const state = await manager.checkForUpdates();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_CHECK_FAILED);
  assert.equal(state.fromCache, false);
});

test("download completo: downloading → verifying → preparing → ready", async () => {
  const { manager, paths } = makeManager();
  await manager.checkForUpdates();
  const seen: string[] = [];
  manager.subscribe((s: { status: string }) => {
    if (seen[seen.length - 1] !== s.status) seen.push(s.status);
  });
  const state = await manager.downloadUpdate();
  assert.equal(state.status, "ready");
  assert.equal(state.progress, 100);
  assert.equal(state.error, null);
  assert.ok(seen.includes("downloading"));
  assert.ok(seen.includes("verifying"));
  assert.ok(seen.includes("preparing"));
  assert.ok(seen.includes("ready"));
  const files = fs.readdirSync(paths.downloadDir);
  assert.equal(files.length, 1);
  assert.ok(files[0].endsWith(".exe"));
});

test("download interrompido: erro amigável e arquivo parcial removido", async () => {
  const { manager, paths } = makeManager({
    downloadFetch: async () => {
      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(PACKAGE_BODY.subarray(0, 8));
          controller.error(new Error("socket closed"));
        },
      });
      return new Response(stream, { status: 200 });
    },
  });
  await manager.checkForUpdates();
  const state = await manager.downloadUpdate();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_DOWNLOAD_FAILED);
  assert.equal(state.errorCode, "download_interrupted");
  assert.deepEqual(fs.readdirSync(paths.downloadDir), []);
});

test("hash inválido: verificação de integridade falha e pacote é descartado", async () => {
  const { manager, paths } = makeManager({
    checkFetch: async () =>
      jsonResponse(checkPayload("update_available", { release: release({ sha256: "a".repeat(64) }) })),
  });
  await manager.checkForUpdates();
  const state = await manager.downloadUpdate();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_INTEGRITY_FAILED);
  assert.equal(state.errorCode, "hash_mismatch");
  assert.deepEqual(fs.readdirSync(paths.downloadDir), []);
});

test("tamanho divergente: download corrompido é rejeitado", async () => {
  const { manager } = makeManager({
    checkFetch: async () =>
      jsonResponse(
        checkPayload("update_available", {
          release: release({ size_bytes: PACKAGE_BODY.length + 10 }),
        }),
      ),
  });
  await manager.checkForUpdates();
  const state = await manager.downloadUpdate();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_DOWNLOAD_FAILED);
  assert.equal(state.errorCode, "download_interrupted");
});

test("URL de pacote fora de HTTPS é recusada antes do download", async () => {
  const { manager, calls } = makeManager({
    checkFetch: async () =>
      jsonResponse(
        checkPayload("update_available", {
          release: release({ url: "http://insecure.example/GasFlow.exe" }),
        }),
      ),
  });
  await manager.checkForUpdates();
  const before = calls.length;
  const state = await manager.downloadUpdate();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_INVALID_PACKAGE);
  assert.equal(state.errorCode, "package_url_invalid");
  assert.equal(calls.length, before);
});

test("instalação: executa instalador com o arquivo verificado e encerra o app", async () => {
  let launched: string | null = null;
  let quit = false;
  const { manager } = makeManager({
    extra: {
      verifyAuthenticode: async () => ({ ok: true, publisher: "CN=GasFlow" }),
      launchInstaller: async (installerPath: string) => {
        launched = installerPath;
      },
      quit: () => {
        quit = true;
      },
    },
  });
  await manager.checkForUpdates();
  await manager.downloadUpdate();
  const result = await manager.installUpdate();
  assert.deepEqual(result, { ok: true });
  assert.ok(launched && fs.existsSync(launched));
  assert.equal(quit, true);
});

test("falha de instalação: app continua funcionando e mostra mensagem amigável", async () => {
  const { manager } = makeManager({
    extra: {
      verifyAuthenticode: async () => ({ ok: true, publisher: "CN=GasFlow" }),
      launchInstaller: async () => {
        throw new Error("EACCES");
      },
    },
  });
  await manager.checkForUpdates();
  await manager.downloadUpdate();
  const result = await manager.installUpdate();
  assert.deepEqual(result, { ok: false, error: FRIENDLY_INSTALL_FAILED });
  const state = manager.get();
  assert.equal(state.status, "error");
  assert.equal(state.error, FRIENDLY_INSTALL_FAILED);
  assert.equal(state.errorCode, "install_failed");
});

test("Authenticode inválido ou publisher divergente bloqueia a instalação", async () => {
  let launched = false;
  const { manager } = makeManager({
    extra: {
      verifyAuthenticode: async () => ({ ok: false, reason: "authenticode_publisher_mismatch" }),
      launchInstaller: async () => {
        launched = true;
      },
    },
  });
  await manager.checkForUpdates();
  await manager.downloadUpdate();
  const result = await manager.installUpdate();
  assert.deepEqual(result, { ok: false, error: FRIENDLY_INSTALL_FAILED });
  assert.equal(launched, false);
  const state = manager.get();
  assert.equal(state.status, "error");
  assert.equal(state.errorCode, "install_failed");
  assert.equal(state.reason, "authenticode_publisher_mismatch");
});

test("verificador Authenticode padrão falha fechado para arquivo não assinado", async () => {
  const paths = tempPaths();
  fs.mkdirSync(paths.dir, { recursive: true });
  const fake = path.join(paths.dir, "fake-installer.exe");
  fs.writeFileSync(fake, "nao-e-um-instalador-assinado");
  const result = await updater.defaultVerifyAuthenticode(fake, ["GasFlow"]);
  assert.equal(result.ok, false);
  if (process.platform === "win32") {
    assert.ok(
      ["authenticode_invalid", "authenticode_check_failed"].includes(result.reason ?? ""),
      `motivo inesperado: ${result.reason}`,
    );
  } else {
    assert.equal(result.reason, "authenticode_platform_unsupported");
  }
});

test("instalar sem pacote verificado devolve falha amigável", async () => {
  const { manager } = makeManager();
  await manager.checkForUpdates();
  const result = await manager.installUpdate();
  assert.deepEqual(result, { ok: false, error: FRIENDLY_INSTALL_FAILED });
});

test("rollback para o canal estável consulta allow_downgrade=true", async () => {
  const urls: string[] = [];
  const { manager } = makeManager({
    checkFetch: async (url) => {
      urls.push(url);
      return jsonResponse(
        checkPayload("update_available", {
          latest_version: "1.4.0",
          reason: "rollback",
          release: release({
            version: "1.4.0",
            url: `${BASE_URL}/updates/releases/stable/GasFlow-Desktop-Setup-1.4.0.exe`,
          }),
        }),
      );
    },
  });
  const state = await manager.rollbackToStable();
  assert.equal(state.status, "available");
  assert.equal(state.version, "1.4.0");
  assert.equal(state.reason, "rollback");
  const last = new URL(urls[urls.length - 1]);
  assert.equal(last.searchParams.get("channel"), "stable");
  assert.equal(last.searchParams.get("allow_downgrade"), "true");
});

test("download já existente e íntegro não é baixado novamente (reinício do app)", async () => {
  const shared = tempPaths();
  let downloads = 0;
  const fetchFn = (async (input: RequestInfo | URL) => {
    if (String(input).includes("/check")) return jsonResponse(checkPayload("update_available"));
    downloads += 1;
    return new Response(PACKAGE_BODY, { status: 200 });
  }) as typeof fetch;
  const options = {
    appVersion: () => "1.4.0",
    channel: () => "stable",
    baseUrl: () => BASE_URL,
    fetchFn,
    downloadDir: shared.downloadDir,
    cacheFile: shared.cacheFile,
    sleep: async () => undefined,
    log: () => undefined,
  };
  const first = createUpdateManager(options);
  await first.checkForUpdates();
  await first.downloadUpdate();
  assert.equal(downloads, 1);

  // Reinício do app: mesmo diretório, arquivo completo e íntegro já em disco.
  const restarted = createUpdateManager(options);
  await restarted.checkForUpdates();
  const state = await restarted.downloadUpdate();
  assert.equal(state.status, "ready");
  assert.equal(downloads, 1, "não deve baixar de novo");
});

test("listener que lança não derruba o updater", () => {
  const { manager } = makeManager();
  manager.subscribe(() => {
    throw new Error("listener quebrado");
  });
  const state = manager.set({ status: "checking" });
  assert.equal(state.status, "checking");
});

test("subscribe recebe mudanças e unsubscribe para notificações", () => {
  const { manager } = makeManager();
  const seen: string[] = [];
  const off = manager.subscribe((s: { status: string }) => seen.push(s.status));
  manager.set({ status: "checking" });
  manager.set({ status: "available" });
  off();
  manager.set({ status: "error" });
  assert.deepEqual(seen, ["checking", "available"]);
});

// ── registerUpdateIpc idempotência + setupAutoUpdate guard (dev) ──

test("registerUpdateIpc é idempotente: segunda chamada não duplica handlers", () => {
  const handled: string[] = [];
  Module.prototype.require = function (this: unknown, id: string) {
    if (id === "electron") {
      return {
        app: { isPackaged: false },
        BrowserWindow: { getAllWindows: () => [] },
        ipcMain: {
          handle: (channel: string) => {
            handled.push(channel);
          },
        },
      };
    }
    return origRequire.apply(this, arguments as unknown as Parameters<typeof origRequire>);
  };
  const updaterPath = req.resolve("../dist/main/updater.js");
  delete req.cache[updaterPath];
  const fresh = req("../dist/main/updater.js") as {
    registerUpdateIpc: () => void;
  };
  fresh.registerUpdateIpc();
  const firstCount = handled.length;
  assert.ok(firstCount >= 5, "update:check/install/rollback/state/info registrados");
  fresh.registerUpdateIpc();
  assert.equal(handled.length, firstCount, "segunda chamada não registra de novo");
  Module.prototype.require = origRequire;
  delete req.cache[updaterPath];
});

test("setupAutoUpdate: app não empacotado (dev) não configura nada", () => {
  Module.prototype.require = function (this: unknown, id: string) {
    if (id === "electron") {
      return {
        app: { isPackaged: false },
        BrowserWindow: { getAllWindows: () => [] },
        ipcMain: { handle: () => undefined },
      };
    }
    return origRequire.apply(this, arguments as unknown as Parameters<typeof origRequire>);
  };
  const updaterPath = req.resolve("../dist/main/updater.js");
  delete req.cache[updaterPath];
  const fresh = req("../dist/main/updater.js") as {
    setupAutoUpdate: (getChannel?: () => string, getBaseUrl?: () => string | undefined) => void;
  };
  assert.doesNotThrow(() => fresh.setupAutoUpdate(() => "stable", () => BASE_URL));
  Module.prototype.require = origRequire;
  delete req.cache[updaterPath];
});
