"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.generateKey = generateKey;
exports.isSecretStoreAvailable = isSecretStoreAvailable;
exports.loadSettings = loadSettings;
exports.persistSecrets = persistSecrets;
exports.saveSettings = saveSettings;
const electron_1 = require("electron");
const node_fs_1 = __importDefault(require("node:fs"));
const node_crypto_1 = require("node:crypto");
const node_path_1 = __importDefault(require("node:path"));
const secrets_store_1 = require("./secrets-store");
const service_key_1 = require("./service-key");
const DEFAULTS = {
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
function generateKey(prefix) {
    return `${prefix}-${(0, node_crypto_1.randomBytes)(32).toString("hex")}`;
}
function settingsPath() {
    return node_path_1.default.join(electron_1.app.getPath("userData"), "settings.json");
}
// ── Cofre de segredos ───────────────────────────────────────────────
// Os segredos NÃO ficam mais em settings.json. Ver secrets-store.ts.
const secretCrypto = {
    isAvailable: () => {
        try {
            return electron_1.safeStorage.isEncryptionAvailable();
        }
        catch {
            return false;
        }
    },
    encrypt: (plain) => electron_1.safeStorage.encryptString(plain).toString("base64"),
    decrypt: (encoded) => electron_1.safeStorage.decryptString(Buffer.from(encoded, "base64")),
};
const secretIo = {
    readText: (file) => {
        try {
            return node_fs_1.default.readFileSync(file, "utf-8");
        }
        catch {
            return null;
        }
    },
    writeText: (file, content) => {
        node_fs_1.default.mkdirSync(node_path_1.default.dirname(file), { recursive: true });
        node_fs_1.default.writeFileSync(file, content, { encoding: "utf-8", mode: 0o600 });
    },
    exists: (file) => node_fs_1.default.existsSync(file),
    remove: (file) => {
        try {
            node_fs_1.default.unlinkSync(file);
        }
        catch {
            /* já não existe */
        }
    },
};
/** `true` quando o cofre local está utilizável nesta máquina/usuário. */
function isSecretStoreAvailable() {
    return secretCrypto.isAvailable();
}
/**
 * Lê/regrava a configuração sem os segredos em claro.
 *
 * Ordem deliberada (§8.3): primeiro lê os segredos legados, depois cifra, só
 * então regrava o settings.json sem eles. Se a cifragem não estiver disponível,
 * nada é apagado — o app continua funcionando e o operador é avisado.
 */
function migratePlaintextSecrets(userData, loaded) {
    const legacy = (0, secrets_store_1.extractPlaintextSecrets)(loaded);
    const hasLegacy = Object.keys(legacy).length > 0;
    const available = secretCrypto.isAvailable();
    if (hasLegacy && available) {
        const existing = (0, secrets_store_1.readSecrets)(userData, secretCrypto, secretIo);
        // O valor em texto puro é a fonte da verdade da migração (é o que o
        // app vinha usando); só preenche o que ainda não existe no cofre.
        const merged = { ...existing, ...legacy };
        (0, secrets_store_1.writeSecrets)(userData, merged, secretCrypto, secretIo);
    }
    if (!available && hasLegacy) {
        // Não apaga o que não conseguiu proteger.
        return loaded;
    }
    const stripped = (0, secrets_store_1.stripPlaintextSecrets)({ ...loaded }, available);
    if (stripped.changed) {
        saveSettings({ ...loaded, ...stripped.settings });
    }
    return { ...loaded, ...stripped.settings };
}
function loadSettings() {
    let loaded;
    let legacyCleaned = false;
    try {
        const raw = node_fs_1.default.readFileSync(settingsPath(), "utf-8");
        const parsed = JSON.parse(raw);
        const saved = parsed && typeof parsed === "object" ? parsed : {};
        loaded = { ...DEFAULTS, ...saved };
    }
    catch {
        loaded = { ...DEFAULTS };
    }
    // Migração de configuração: o painel WhatsApp Web (WebView) e a IA local
    // (Ollama) foram removidos da operação. Preserva todas as demais
    // preferências do operador e só regrava se havia resíduo legado.
    const legacyRecord = loaded;
    for (const legacyKey of ["waWebPanel", "ollamaBaseUrl", "ollamaTextModel", "ollamaVisionModel"]) {
        if (Object.prototype.hasOwnProperty.call(legacyRecord, legacyKey)) {
            delete legacyRecord[legacyKey];
            legacyCleaned = true;
        }
    }
    const userData = electron_1.app.getPath("userData");
    // Segredos vêm do cofre cifrado, quando disponível.
    const stored = (0, secrets_store_1.readSecrets)(userData, secretCrypto, secretIo);
    for (const field of ["gasflowToken", "waApiKey", "relayToken", "backendAdminPassword", "printServiceKey", "relayServiceKey", "deviceServiceKey", "agentServiceKey"]) {
        const value = stored[field];
        if (value)
            loaded[field] = value;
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
        loaded.printServiceKey = (0, service_key_1.generateServiceKey)();
        generated = true;
    }
    if (localMode && !loaded.relayServiceKey) {
        loaded.relayServiceKey = (0, service_key_1.generateServiceKey)();
        generated = true;
    }
    if (!loaded.backendAdminPassword) {
        loaded.backendAdminPassword = generateKey("admin");
        generated = true;
    }
    if (generated || legacyCleaned) {
        if (generated)
            persistSecrets(loaded);
        saveSettings(loaded);
    }
    // LOGIN.txt deixa de conter a senha (§8.3). O arquivo é reescrito com um
    // aviso de onde encontrá-la; dados operacionais do usuário não são tocados.
    try {
        const loginPath = node_path_1.default.join(node_path_1.default.dirname(settingsPath()), "LOGIN.txt");
        node_fs_1.default.writeFileSync(loginPath, secrets_store_1.LOGIN_NOTICE_TEXT, "utf-8");
    }
    catch {
        /* best-effort */
    }
    return loaded;
}
/** Grava os segredos no cofre cifrado (no-op quando não disponível). */
function persistSecrets(settings) {
    return (0, secrets_store_1.writeSecrets)(electron_1.app.getPath("userData"), {
        gasflowToken: settings.gasflowToken,
        agentServiceKey: settings.agentServiceKey || "",
        backendAdminPassword: settings.backendAdminPassword,
        waApiKey: settings.waApiKey,
        relayToken: settings.relayToken || "",
        printServiceKey: settings.printServiceKey || "",
        relayServiceKey: settings.relayServiceKey || "",
        deviceServiceKey: settings.deviceServiceKey || "",
    }, secretCrypto, secretIo);
}
/**
 * Persiste a configuração.
 *
 * Segredos vão para o cofre; o JSON fica **sem** eles. Se o cofre não estiver
 * disponível, os segredos são omitidos do JSON — o operador precisará entrar de
 * novo, mas nada fica em texto puro em disco.
 */
function saveSettings(settings) {
    const dir = node_path_1.default.dirname(settingsPath());
    node_fs_1.default.mkdirSync(dir, { recursive: true });
    const persisted = persistSecrets(settings);
    const serializable = { ...settings };
    if (persisted) {
        for (const field of ["gasflowToken", "agentServiceKey", "backendAdminPassword", "waApiKey", "relayToken", "printServiceKey", "relayServiceKey", "deviceServiceKey"]) {
            delete serializable[field];
        }
    }
    node_fs_1.default.writeFileSync(settingsPath(), JSON.stringify(serializable, null, 2), "utf-8");
}
//# sourceMappingURL=config.js.map