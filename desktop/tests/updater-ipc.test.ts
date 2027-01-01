/**
 * Testes do IPC do auto-update próprio (dist/main/updater.js): o que o
 * renderer recebe nos canais update:check / update:install / update:rollback /
 * update:state / update:info.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import os from "node:os";
import Module from "node:module";
import { createRequire } from "node:module";

type Handler = (event: unknown, ...args: unknown[]) => unknown | Promise<unknown>;

const handlers = new Map<string, Handler>();
const electronStub = {
  app: { isPackaged: false, getPath: () => os.tmpdir() },
  BrowserWindow: { getAllWindows: () => [] },
  ipcMain: {
    handle: (channel: string, handler: Handler) => {
      if (handlers.has(channel)) throw new Error(`handler duplicado: ${channel}`);
      handlers.set(channel, handler);
    },
  },
};

const origRequire = Module.prototype.require;
Module.prototype.require = function (this: unknown, id: string) {
  if (id === "electron") return electronStub;
  return origRequire.apply(this, arguments as unknown as Parameters<typeof origRequire>);
};

const req = createRequire(__filename);
// eslint-disable-next-line @typescript-eslint/no-var-requires
const updater = req("../dist/main/updater.js") as typeof import("../src/main/updater.ts");

function makeStubManager(overrides: Record<string, unknown> = {}) {
  let state = { status: "idle", version: null, progress: 0, error: null };
  return {
    get: () => ({ ...state }),
    set: (patch: Record<string, unknown>) => {
      state = { ...state, ...patch };
      return { ...state };
    },
    subscribe: () => () => true,
    configure: () => undefined,
    checkForUpdates: async () => ({ ...state, status: "up-to-date" }),
    downloadUpdate: async () => state,
    installUpdate: async () => ({ ok: false, error: updater.FRIENDLY_INSTALL_FAILED }),
    rollbackToStable: async () => ({ ...state, status: "available", version: "1.4.0" }),
    currentVersion: () => "1.4.0",
    currentChannel: () => "stable",
    ...overrides,
  } as any;
}

let active = makeStubManager();
const proxy = {
  get: (...a: unknown[]) => (active.get as (...x: unknown[]) => unknown)(...a),
  set: (...a: unknown[]) => (active.set as (...x: unknown[]) => unknown)(...a),
  subscribe: (...a: unknown[]) => (active.subscribe as (...x: unknown[]) => unknown)(...a),
  configure: (...a: unknown[]) => (active.configure as (...x: unknown[]) => unknown)(...a),
  checkForUpdates: (...a: unknown[]) => (active.checkForUpdates as (...x: unknown[]) => unknown)(...a),
  downloadUpdate: (...a: unknown[]) => (active.downloadUpdate as (...x: unknown[]) => unknown)(...a),
  installUpdate: (...a: unknown[]) => (active.installUpdate as (...x: unknown[]) => unknown)(...a),
  rollbackToStable: (...a: unknown[]) => (active.rollbackToStable as (...x: unknown[]) => unknown)(...a),
  currentVersion: (...a: unknown[]) => (active.currentVersion as (...x: unknown[]) => unknown)(...a),
  currentChannel: (...a: unknown[]) => (active.currentChannel as (...x: unknown[]) => unknown)(...a),
};

async function invoke(channel: string, ...args: unknown[]) {
  const handler = handlers.get(channel);
  assert.ok(handler, `handler ${channel} deve existir`);
  return handler({}, ...args);
}

test("registerUpdateIpc registra os canais que o preload expõe", () => {
  updater.registerUpdateIpc(proxy as never);
  assert.deepEqual([...handlers.keys()].sort(), [
    "update:check",
    "update:info",
    "update:install",
    "update:rollback",
    "update:state",
  ]);
});

test("registerUpdateIpc é idempotente (segunda chamada não duplica nem lança)", () => {
  updater.registerUpdateIpc(proxy as never);
  updater.registerUpdateIpc(proxy as never);
  assert.equal(handlers.size, 5);
});

test("update:state devolve o estado inicial completo", async () => {
  active = makeStubManager();
  const state = (await invoke("update:state")) as Record<string, unknown>;
  assert.equal(state.status, "idle");
  assert.equal(state.version, null);
  assert.equal(state.progress, 0);
  assert.equal(state.error, null);
  assert.equal(state.currentVersion, "1.4.0");
  assert.equal(state.channel, "stable");
});

test("update:info devolve versão instalada + canal sem exigir atualização", async () => {
  active = makeStubManager();
  const info = (await invoke("update:info")) as Record<string, unknown>;
  assert.deepEqual(info, { currentVersion: "1.4.0", channel: "stable" });
});

test("update:check devolve { ok:true, state }", async () => {
  active = makeStubManager();
  const res = (await invoke("update:check")) as { ok: boolean; state: Record<string, unknown> };
  assert.equal(res.ok, true);
  assert.equal(res.state.status, "up-to-date");
});

test("update:check converte erro inesperado em { ok:false, error } amigável", async () => {
  active = makeStubManager({
    checkForUpdates: async () => {
      throw new Error("stack trace interna");
    },
  });
  const res = (await invoke("update:check")) as { ok: boolean; error: string };
  assert.deepEqual(res, { ok: false, error: updater.FRIENDLY_CHECK_FAILED });
  assert.ok(!res.error.includes("stack"));
});

test("update:install sem pacote pronto responde { ok:false, error } amigável", async () => {
  active = makeStubManager();
  const res = (await invoke("update:install")) as { ok: boolean; error: string };
  assert.deepEqual(res, { ok: false, error: updater.FRIENDLY_INSTALL_FAILED });
});

test("update:install propaga falha como { ok:false, error } amigável", async () => {
  active = makeStubManager({
    installUpdate: async () => {
      throw new Error("EACCES");
    },
  });
  const res = (await invoke("update:install")) as { ok: boolean; error: string };
  assert.deepEqual(res, { ok: false, error: updater.FRIENDLY_INSTALL_FAILED });
});

test("update:rollback devolve { ok:true, state } com o release estável", async () => {
  active = makeStubManager();
  const res = (await invoke("update:rollback")) as { ok: boolean; state: Record<string, unknown> };
  assert.equal(res.ok, true);
  assert.equal(res.state.status, "available");
  assert.equal(res.state.version, "1.4.0");
});
