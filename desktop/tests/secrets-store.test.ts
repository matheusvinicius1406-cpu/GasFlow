/**
 * Proteção das credenciais do Desktop (§8.3).
 *
 * Antes: `settings.json` em texto puro (`gasflowToken`, `backendAdminPassword`,
 * `waApiKey`, `relayToken`) + senha do admin em `LOGIN.txt`.
 */

import { describe, it } from "node:test";
import assert from "node:assert/strict";

import {
  LOGIN_NOTICE_TEXT,
  SECRETS_FILENAME,
  SECRET_FIELDS,
  extractPlaintextSecrets,
  readSecrets,
  secretsPath,
  stripPlaintextSecrets,
  writeSecrets,
  type SecretCrypto,
  type SecretIo,
} from "../src/main/secrets-store";

/** Criptografia de teste: "cifra" invertendo a string em base64. */
function fakeCrypto(available = true): SecretCrypto {
  return {
    isAvailable: () => available,
    encrypt: (plain) => `enc:${Buffer.from(plain, "utf-8").toString("base64")}`,
    decrypt: (encoded) => {
      if (!encoded.startsWith("enc:")) throw new Error("formato inválido");
      return Buffer.from(encoded.slice(4), "base64").toString("utf-8");
    },
  };
}

function fakeIo(initial: Record<string, string> = {}): SecretIo & { files: Record<string, string> } {
  const files: Record<string, string> = { ...initial };
  return {
    files,
    readText: (f) => (f in files ? files[f] : null),
    writeText: (f, c) => {
      files[f] = c;
    },
    exists: (f) => f in files,
    remove: (f) => {
      delete files[f];
    },
  };
}

describe("secrets-store — gravação e leitura", () => {
  it("grava cifrado e recupera em claro", () => {
    const io = fakeIo();
    const crypto = fakeCrypto();
    assert.equal(writeSecrets("C:/ud", { gasflowToken: "tok-123", waApiKey: "wa-abc" }, crypto, io), true);

    const file = secretsPath("C:/ud");
    assert.ok(io.files[file], "arquivo de segredos não foi criado");
    assert.equal(
      io.files[file].includes("tok-123"),
      false,
      "o token apareceu em claro no arquivo de segredos",
    );

    const read = readSecrets("C:/ud", crypto, io);
    assert.equal(read.gasflowToken, "tok-123");
    assert.equal(read.waApiKey, "wa-abc");
  });

  it("não grava campos vazios", () => {
    const io = fakeIo();
    writeSecrets("C:/ud", { gasflowToken: "", waApiKey: "x" }, fakeCrypto(), io);
    const parsed = JSON.parse(io.files[secretsPath("C:/ud")]);
    assert.deepEqual(Object.keys(parsed), ["waApiKey"]);
  });

  it("sem armazenamento seguro não grava nada", () => {
    const io = fakeIo();
    assert.equal(writeSecrets("C:/ud", { gasflowToken: "t" }, fakeCrypto(false), io), false);
    assert.deepEqual(io.files, {});
  });

  it("sem armazenamento seguro não lê nada", () => {
    const io = fakeIo({ [secretsPath("C:/ud")]: JSON.stringify({ gasflowToken: "enc:eA==" }) });
    assert.deepEqual(readSecrets("C:/ud", fakeCrypto(false), io), {});
  });

  it("arquivo inexistente devolve vazio", () => {
    assert.deepEqual(readSecrets("C:/ud", fakeCrypto(), fakeIo()), {});
  });

  it("arquivo corrompido não derruba o boot", () => {
    const io = fakeIo({ [secretsPath("C:/ud")]: "{ nao e json" });
    assert.deepEqual(readSecrets("C:/ud", fakeCrypto(), io), {});
  });

  it("segredo ilegível (DPAPI de outro usuário) é descartado só ele", () => {
    const io = fakeIo({
      [secretsPath("C:/ud")]: JSON.stringify({ gasflowToken: "lixo", waApiKey: "enc:d2E=" }),
    });
    const read = readSecrets("C:/ud", fakeCrypto(), io);
    assert.equal(read.gasflowToken, undefined);
    assert.equal(read.waApiKey, "wa");
  });

  it("nome do arquivo é estável", () => {
    assert.equal(SECRETS_FILENAME, "secrets.bin");
    assert.equal(secretsPath("C:/ud").endsWith("secrets.bin"), true);
  });
});

describe("secrets-store — migração do texto puro", () => {
  it("extrai apenas os campos sensíveis", () => {
    const secrets = extractPlaintextSecrets({
      gasflowToken: "tok",
      backendAdminPassword: "admin",
      printerName: "EPSON",
      waPort: 3101,
    });
    assert.deepEqual(Object.keys(secrets).sort(), ["backendAdminPassword", "gasflowToken"]);
  });

  it("remove segredos do settings quando o cofre está disponível", () => {
    const { settings, changed, blocked } = stripPlaintextSecrets(
      { gasflowToken: "tok", waApiKey: "wa", mode: "local" },
      true,
    );
    assert.equal(changed, true);
    assert.equal(blocked, false);
    assert.equal("gasflowToken" in settings, false);
    assert.equal("waApiKey" in settings, false);
    assert.equal(settings.mode, "local", "campos não-sensíveis devem permanecer");
  });

  it("NÃO apaga segredo quando o cofre não está disponível", () => {
    const { settings, changed, blocked } = stripPlaintextSecrets({ gasflowToken: "tok" }, false);
    assert.equal(changed, false);
    assert.equal(blocked, true);
    assert.equal(settings.gasflowToken, "tok", "apagar sem cifrar deixaria o usuário sem acesso");
  });

  it("settings sem segredos não muda", () => {
    const { changed, blocked } = stripPlaintextSecrets({ mode: "central" }, true);
    assert.equal(changed, false);
    assert.equal(blocked, false);
  });

  it("campos vazios não contam como segredo pendente", () => {
    const { changed, blocked } = stripPlaintextSecrets({ gasflowToken: "" }, true);
    assert.equal(changed, false);
    assert.equal(blocked, false);
  });

  it("todos os campos sensíveis são tratados", () => {
    assert.deepEqual(
      [...SECRET_FIELDS].sort(),
      [
        "agentServiceKey",
        "backendAdminPassword",
        "deviceServiceKey",
        "gasflowToken",
        "printServiceKey",
        "relayServiceKey",
        "relayToken",
        "waApiKey",
      ],
    );
  });
});

describe("secrets-store — LOGIN.txt", () => {
  it("não contém senha nem nome de usuário com credencial", () => {
    assert.equal(/senha\s*:/i.test(LOGIN_NOTICE_TEXT), false);
    assert.equal(LOGIN_NOTICE_TEXT.includes("Usuário: admin"), false);
    assert.match(LOGIN_NOTICE_TEXT, /não é mais gravada em disco/);
  });
});
