/**
 * Testes do preload (dist/preload/index.js): window.gasflow e window.gasflowUpdater
 * expostos via contextBridge — com electron stubulado.
 *
 * A superfície é intencionalmente enxuta: só o que o renderer vivo (React,
 * servido pelo FastAPI) consome. O guard `backend/tests/test_app_integrity.py`
 * garante que nenhuma ponte fique sem consumidor.
 */
import { test } from "node:test";
import assert from "node:assert/strict";
import path from "node:path";
import Module from "node:module";
import { createRequire } from "node:module";

const origRequire = Module.prototype.require;

const exposed: Record<string, unknown> = {};
const registered: { channel: string; cb: (...a: unknown[]) => void }[] = [];

Module.prototype.require = function (this: unknown, id: string) {
  if (id === "electron") {
    return {
      contextBridge: {
        exposeInMainWorld: (key: string, api: unknown) => {
          exposed[key] = api;
        },
      },
      ipcRenderer: {
        invoke: (channel: string) => {
          registered.push({ channel, cb: () => undefined });
          return Promise.resolve({ channel });
        },
        on: (channel: string, cb: (...a: unknown[]) => void) => {
          registered.push({ channel, cb });
        },
        removeListener: () => undefined,
      },
    };
  }
  return origRequire.apply(this, arguments as unknown as Parameters<typeof origRequire>);
};

const req = createRequire(__filename);
// eslint-disable-next-line @typescript-eslint/no-var-requires
req(path.resolve(__dirname, "../dist/preload/index.js"));

test("contextBridge expõe window.gasflow com a API esperada", () => {
  const api = exposed["gasflow"] as Record<string, () => unknown> | undefined;
  assert.ok(api, "window.gasflow deve existir");
  for (const fn of [
    "exportPdf",
    "exportCurrentViewPdf",
    "printerList",
    "printerSetName",
    "printerStatus",
    "printerTest",
    "reportSessionToken",
    "notifySessionChanged",
    "getSessionToken",
    "desktopRefreshSession",
    "desktopLogout",
  ]) {
    assert.equal(typeof api?.[fn], "function", `gasflow.${fn} deve ser função`);
  }
  assert.equal((api as unknown as Record<string, unknown>).desktopSession, true);
});

test("gasflowShell expõe só o fluxo nativo (estado, retry, login, quit, onState)", () => {
  const shell = exposed["gasflowShell"] as Record<string, unknown> | undefined;
  assert.ok(shell, "window.gasflowShell deve existir");
  for (const fn of ["getState", "retry", "login", "quit", "onState"]) {
    assert.equal(typeof shell?.[fn], "function", `gasflowShell.${fn} deve ser função`);
  }
  for (const banned of ["exec", "shell", "spawn", "eval", "readFile", "writeFile"]) {
    assert.equal(shell?.[banned], undefined, `gasflowShell.${banned} não deve existir`);
  }
});

test("contextBridge expõe window.gasflowUpdater (check/install/getState/onStateChange)", () => {
  const api = exposed["gasflowUpdater"] as Record<string, () => unknown> | undefined;
  assert.ok(api, "window.gasflowUpdater deve existir");
  assert.equal(typeof api?.check, "function");
  assert.equal(typeof api?.install, "function");
  assert.equal(typeof api?.getState, "function");
  assert.equal(typeof api?.onStateChange, "function");
});

test("painel WhatsApp Web (WebView) não é exposto no preload", () => {
  const api = exposed["gasflow"] as Record<string, unknown>;
  for (const fn of ["waWebStatuses", "waWebShow", "waWebBounds", "waWebHide", "waWebRePair", "waWebClose", "onWaWebStatus"]) {
    assert.equal(api[fn], undefined, `gasflow.${fn} não deve existir`);
  }
});

test("gasflowUpdater usa os canais update:check/install/state corretos (B4)", () => {
  const api = exposed["gasflowUpdater"] as {
    check: () => unknown;
    install: () => unknown;
    getState: () => unknown;
    onStateChange: (cb: () => void) => () => void;
  };
  const before = registered.length;
  api.check();
  assert.equal(registered[before].channel, "update:check");
  api.install();
  assert.equal(registered[before + 1].channel, "update:install");
  api.getState();
  assert.equal(registered[before + 2].channel, "update:state");
  const off = api.onStateChange(() => undefined);
  assert.equal(registered[before + 3].channel, "update:state");
  assert.equal(typeof off, "function");
});
