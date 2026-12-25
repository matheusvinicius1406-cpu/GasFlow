/** Testes do cofre da sessão nativa do Desktop (sem Electron). */
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const req = createRequire(__filename);
const store = req(path.resolve(__dirname, "../dist/main/desktop-session-store.js"));

const io = {
  readText: (file: string) => {
    try {
      return fs.readFileSync(file, "utf-8");
    } catch {
      return null;
    }
  },
  writeText: (file: string, content: string) => {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, content, "utf-8");
  },
  exists: (file: string) => fs.existsSync(file),
  remove: (file: string) => fs.rmSync(file, { force: true }),
};

const fakeCrypto = {
  isAvailable: () => true,
  encrypt: (plain: string) => Buffer.from(`enc:${plain}`, "utf-8").toString("base64"),
  decrypt: (encoded: string) => {
    const raw = Buffer.from(encoded, "base64").toString("utf-8");
    if (!raw.startsWith("enc:")) throw new Error("bad");
    return raw.slice(4);
  },
};

test("sessão é gravada cifrada (sem token em claro) e lida de volta", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gf-session-"));
  const ok = store.writeDesktopSession(dir, { token: "tok-secreto", refreshToken: "ref-secreto" }, fakeCrypto, io);
  assert.equal(ok, true);
  const file = store.desktopSessionPath(dir);
  const raw = fs.readFileSync(file, "utf-8");
  assert.equal(raw.includes("tok-secreto"), false, "token nunca em texto puro");
  assert.equal(raw.includes("ref-secreto"), false, "refresh nunca em texto puro");
  assert.deepEqual(store.readDesktopSession(dir, fakeCrypto, io), {
    token: "tok-secreto",
    refreshToken: "ref-secreto",
  });
});

test("clear remove o arquivo e nada é lido depois", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gf-session-"));
  store.writeDesktopSession(dir, { token: "tok", refreshToken: "" }, fakeCrypto, io);
  store.clearDesktopSession(dir, io);
  assert.equal(fs.existsSync(store.desktopSessionPath(dir)), false);
  assert.equal(store.readDesktopSession(dir, fakeCrypto, io), null);
});

test("sem cofre disponível nada é persistido nem lido", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gf-session-"));
  const unavailable = { ...fakeCrypto, isAvailable: () => false };
  assert.equal(store.writeDesktopSession(dir, { token: "tok", refreshToken: "" }, unavailable, io), false);
  assert.equal(fs.existsSync(store.desktopSessionPath(dir)), false);
  assert.equal(store.readDesktopSession(dir, unavailable, io), null);
});

test("arquivo corrompido/sem token retorna null sem lançar", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "gf-session-"));
  fs.writeFileSync(store.desktopSessionPath(dir), "{invalido", "utf-8");
  assert.equal(store.readDesktopSession(dir, fakeCrypto, io), null);
  fs.writeFileSync(store.desktopSessionPath(dir), JSON.stringify({ refreshToken: "x" }), "utf-8");
  assert.equal(store.readDesktopSession(dir, fakeCrypto, io), null);
});
