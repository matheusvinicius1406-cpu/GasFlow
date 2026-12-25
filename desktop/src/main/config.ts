import { app, safeStorage } from "electron";
import fs from "node:fs";
import { randomBytes } from "node:crypto";
import path from "node:path";

import {
  LOGIN_NOTICE_TEXT,
  extractPlaintextSecrets,
  readSecrets,
  stripPlaintextSecrets,
  writeSecrets,
  type SecretCrypto,
  type SecretField,
  type SecretIo,
} from "./secrets-store";
import { generateServiceKey } from "./service-key";
import type { DesktopMode } from "./app-helpers";

export interface Settings {
  /**
   * Modo operacional (P0 §8). `central` = cliente do Home Server;
   * `local` = instalação autossuficiente (comportamento histórico).
   * Default `local` para não mudar o comportamento de instalações existentes
   * sem uma escolha explícita do operador.
   */
  mode: DesktopMode;
  /** URL do Home Server (modo central). Ex.: https://gasflow.exemplo.com */
  centralUrl: string;
  gasflowApiUrl: string;
  gasflowToken: string;
  /** Credencial de serviço do agente de integrações (X-GasFlow-Key, escopo
   * `integration.agent`). Emitida pelo administrador do Home Server; é a única
   * identidade que recebe `auth_config` pela rota dedicada do agente. */
  agentServiceKey?: string;
  /**
   * Política explícita de restauração de sessão no boot. Default false:
   * o fluxo nativo sempre mostra o login; true restaura apenas se o token
   * guardado no cofre validar contra /auth/me.
   */
  restoreSession?: boolean;
  backendAdminPassword: string;
  waEnabled: boolean;
  waPort: number;
  waApiKey: string;
  waAutoReply: boolean;
  /**
   * Credencial do agente de impressão (X-GasFlow-Key da rota
   * `printer.agent`) — INDEPENDENTE de `waApiKey`: o print-worker não herda
   * a credencial do WhatsApp. Gerada no primeiro boot e injetada no backend
   * como `PRINTER_SERVICE_KEY`.
   */
  printServiceKey?: string;
  /**
   * Credencial do relay de localização (escopo `driver.relay`) — também
   * independente de `waApiKey`. Injetada como `RELAY_SERVICE_KEY`.
   */
  relayServiceKey?: string;
  /**
   * Credencial de DISPOSITIVO (modo central). É emitida por um administrador
   * do Home Server (`POST /admin/service-credentials/devices`) e instalada
   * nesta máquina; o Desktop NUNCA a gera sozinho. Usada no lugar das chaves
   * locais quando o app é cliente do servidor central, para que uma chave
   * privilegiada global não seja distribuída a todos os computadores.
   */
  deviceServiceKey?: string;
  updateChannel?: string;
  // App do Entregador — relay na nuvem (Fase 1). Vazio = desligado.
  relayEnabled?: boolean;
  relayUrl?: string; // ex.: https://gasflow-relay.fly.dev
  relayToken?: string; // RELAY_TOKEN compartilhado
  relayTenant?: string; // identificador do depósito
  // Impressão (F10.7) — impressora instalada no Windows que recebe os
  // cupons. Vazio = worker roda e reporta NOT_CONFIGURED (a tela mostra que
  // a impressora não foi escolhida, em vez de o operador achar que imprimiu).
  printerName?: string;
  // Desliga o worker de impressão por completo (default: ligado).
  printerEnabled?: boolean;
}

const DEFAULTS: Settings = {
    mode: "local",
    centralUrl: "",
    gasflowApiUrl: "http://localhost:8000",
    gasflowToken: "",
    agentServiceKey: "",
    restoreSession: false,
    // Backend local (uvicorn) — senha do login admin/original do frontend
    backendAdminPassword: "",
    // WhatsApp local (serviço embutido no app desktop)
    // waEnabled controla se o waBridge sobe no boot (default true — comportamento
    // histórico; false pula o start do serviço WhatsApp).
    waEnabled: true,
    waPort: 3101,
    waApiKey: "",
    waAutoReply: false,
    printServiceKey: "",
    relayServiceKey: "",
    deviceServiceKey: "",
    printerName: "",
    printerEnabled: true,
};

/**
 * Chaves legadas (WhatsApp/admin) — formato `prefix-` + sufixo, mantido por
 * compatibilidade com instalações existentes.
 *
 * Estes campos SÃO segredos de autenticação: `waApiKey` vira
 * `WHATSAPP_SERVICE_KEY`/`MARCOS_GAS_API_KEY` (Bearer do gateway) e
 * `backendAdminPassword` vira `ADMIN_PASSWORD` (login admin). A geração
 * anterior usava `Math.random()` + `Date.now()` — PRNG não criptográfico de
 * ~52 bits com sufixo previsível. Agora é o CSPRNG do SO
 * (`node:crypto.randomBytes(32)` = 256 bits), mesmo padrão de `service-key.ts`.
 *
 * Hex (e não base64url) mantém o sufixo em `[0-9a-z]` — o contrato legado
 * `prefix-<base36>` — e evita `-`/`_` que confundiriam qualquer split por
 * prefixo. Chaves já persistidas NÃO são regeradas (`loadSettings` só gera
 * quando o campo está vazio): nada é rotacionado implicitamente.
 *
 * Credenciais de SERVIÇO novas usam `generateServiceKey()` (node:crypto), não
 * isto.
 */
export function generateKey(prefix: string): string {
    return `${prefix}-${randomBytes(32).toString("hex")}`;
}

function settingsPath(): string {
  return path.join(app.getPath("userData"), "settings.json");
}

// ── Cofre de segredos ───────────────────────────────────────────────
// Os segredos NÃO ficam mais em settings.json. Ver secrets-store.ts.

const secretCrypto: SecretCrypto = {
    isAvailable: () => {
        try {
            return safeStorage.isEncryptionAvailable();
        } catch {
            return false;
        }
    },
    encrypt: (plain: string) => safeStorage.encryptString(plain).toString("base64"),
    decrypt: (encoded: string) => safeStorage.decryptString(Buffer.from(encoded, "base64")),
};

const secretIo: SecretIo = {
    readText: (file) => {
        try {
            return fs.readFileSync(file, "utf-8");
        } catch {
            return null;
        }
    },
    writeText: (file, content) => {
        fs.mkdirSync(path.dirname(file), { recursive: true });
        fs.writeFileSync(file, content, { encoding: "utf-8", mode: 0o600 });
    },
    exists: (file) => fs.existsSync(file),
    remove: (file) => {
        try {
            fs.unlinkSync(file);
        } catch {
            /* já não existe */
        }
    },
};

/** `true` quando o cofre local está utilizável nesta máquina/usuário. */
export function isSecretStoreAvailable(): boolean {
    return secretCrypto.isAvailable();
}

/**
 * Lê/regrava a configuração sem os segredos em claro.
 *
 * Ordem deliberada (§8.3): primeiro lê os segredos legados, depois cifra, só
 * então regrava o settings.json sem eles. Se a cifragem não estiver disponível,
 * nada é apagado — o app continua funcionando e o operador é avisado.
 */
function migratePlaintextSecrets(userData: string, loaded: Settings): Settings {
    const legacy = extractPlaintextSecrets(loaded as unknown as Record<string, unknown>);
    const hasLegacy = Object.keys(legacy).length > 0;
    const available = secretCrypto.isAvailable();

    if (hasLegacy && available) {
        const existing = readSecrets(userData, secretCrypto, secretIo);
        // O valor em texto puro é a fonte da verdade da migração (é o que o
        // app vinha usando); só preenche o que ainda não existe no cofre.
        const merged: Partial<Record<SecretField, string>> = { ...existing, ...legacy };
        writeSecrets(userData, merged, secretCrypto, secretIo);
    }

    if (!available && hasLegacy) {
        // Não apaga o que não conseguiu proteger.
        return loaded;
    }

    const stripped = stripPlaintextSecrets(
        { ...(loaded as unknown as Record<string, unknown>) },
        available,
    );
    if (stripped.changed) {
        saveSettings({ ...(loaded as unknown as Settings), ...(stripped.settings as unknown as Settings) } as Settings);
    }
    return { ...(loaded as unknown as Settings), ...(stripped.settings as unknown as Settings) } as Settings;
}

export function loadSettings(): Settings {
  let loaded: Settings;
    let legacyCleaned = false;
    try {
    const raw = fs.readFileSync(settingsPath(), "utf-8");
    const parsed: unknown = JSON.parse(raw);
    const saved = parsed && typeof parsed === "object" ? parsed : {};
    loaded = { ...DEFAULTS, ...saved } as Settings;
    }
    catch {
    loaded = { ...DEFAULTS };
    }

    // Migração de configuração: o painel WhatsApp Web (WebView) e a IA local
    // (Ollama) foram removidos da operação. Preserva todas as demais
    // preferências do operador e só regrava se havia resíduo legado.
    const legacyRecord = loaded as unknown as Record<string, unknown>;
    for (const legacyKey of ["waWebPanel", "ollamaBaseUrl", "ollamaTextModel", "ollamaVisionModel"]) {
      if (Object.prototype.hasOwnProperty.call(legacyRecord, legacyKey)) {
        delete legacyRecord[legacyKey];
        legacyCleaned = true;
      }
    }

    const userData = app.getPath("userData");

    // Segredos vêm do cofre cifrado, quando disponível.
    const stored = readSecrets(userData, secretCrypto, secretIo);
    for (const field of ["gasflowToken", "waApiKey", "relayToken", "backendAdminPassword", "printServiceKey", "relayServiceKey", "deviceServiceKey", "agentServiceKey"] as const) {
        const value = stored[field];
        if (value) (loaded as unknown as Record<string, unknown>)[field] = value;
    }

    // Migração: tira qualquer segredo em texto puro do settings.json.
    loaded = migratePlaintextSecrets(userData, loaded);

    // Chaves sensíveis geradas na primeira execução e persistidas no cofre.
    let generated = false;
    if (!loaded.waApiKey) {
        loaded.waApiKey = generateKey("wa");
        generated = true;
    }
    // Chaves de serviço próprias (print/relay) — SOMENTE no modo local, onde
    // o backend embutido é o dono da credencial. No modo central o dispositivo
    // recebe uma credencial individual do Home Server (deviceServiceKey);
    // gerar uma chave local ali só produziria 401 — o servidor central nunca
    // a registrou — e daria a falsa impressão de um segredo válido.
    const localMode = loaded.mode !== "central";
    if (localMode && !loaded.printServiceKey) {
        loaded.printServiceKey = generateServiceKey();
        generated = true;
    }
    if (localMode && !loaded.relayServiceKey) {
        loaded.relayServiceKey = generateServiceKey();
        generated = true;
    }
    if (!loaded.backendAdminPassword) {
        loaded.backendAdminPassword = generateKey("admin");
        generated = true;
    }
    if (generated || legacyCleaned) {
        if (generated) persistSecrets(loaded);
        saveSettings(loaded);
    }

    // LOGIN.txt deixa de conter a senha (§8.3). O arquivo é reescrito com um
    // aviso de onde encontrá-la; dados operacionais do usuário não são tocados.
    try {
        const loginPath = path.join(path.dirname(settingsPath()), "LOGIN.txt");
        fs.writeFileSync(loginPath, LOGIN_NOTICE_TEXT, "utf-8");
    }
    catch {
        /* best-effort */
    }

    return loaded;
}

/** Grava os segredos no cofre cifrado (no-op quando não disponível). */
export function persistSecrets(settings: Settings): boolean {
    return writeSecrets(
        app.getPath("userData"),
        {
            gasflowToken: settings.gasflowToken,
            agentServiceKey: settings.agentServiceKey || "",
            backendAdminPassword: settings.backendAdminPassword,
            waApiKey: settings.waApiKey,
            relayToken: settings.relayToken || "",
            printServiceKey: settings.printServiceKey || "",
            relayServiceKey: settings.relayServiceKey || "",
            deviceServiceKey: settings.deviceServiceKey || "",
        },
        secretCrypto,
        secretIo,
    );
}

/**
 * Persiste a configuração.
 *
 * Segredos vão para o cofre; o JSON fica **sem** eles. Se o cofre não estiver
 * disponível, os segredos são omitidos do JSON — o operador precisará entrar de
 * novo, mas nada fica em texto puro em disco.
 */
export function saveSettings(settings: Settings): void {
    const dir = path.dirname(settingsPath());
    fs.mkdirSync(dir, { recursive: true });

    const persisted = persistSecrets(settings);
    const serializable = { ...(settings as unknown as Record<string, unknown>) };
    if (persisted) {
        for (const field of ["gasflowToken", "agentServiceKey", "backendAdminPassword", "waApiKey", "relayToken", "printServiceKey", "relayServiceKey", "deviceServiceKey"]) {
            delete serializable[field];
        }
    }

    fs.writeFileSync(settingsPath(), JSON.stringify(serializable, null, 2), "utf-8");
}
