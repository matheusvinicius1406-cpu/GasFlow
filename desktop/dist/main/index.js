// @ts-nocheck
"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
/**
 * GasFlow Desktop — main process (container do frontend original).
 *
 * Arquitetura: o Electron NÃO tem interface própria. Ele:
 *   1. sobe o backend FastAPI (uvicorn), que serve o frontend React
 *      original + as APIs (/api);
 *   2. sobe o serviço WhatsApp (Baileys) e o agente de integração;
 *   3. abre uma janela carregando http://127.0.0.1:<porta> — a mesma
 *      experiência do navegador, com tudo rodando local.
 *
 * O assistente IA (auto-resposta via backend multi-provedor) continua no main
 * process, controlado por settings.waAutoReply (settings.json).
 */
var __createBinding = (this && this.__createBinding) || (Object.create ? (function (o, m, k, k2) {
    if (k2 === undefined)
        k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
        desc = { enumerable: true, get: function () { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function (o, m, k, k2) {
    if (k2 === undefined)
        k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function (o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function (o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function (o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o)
                if (Object.prototype.hasOwnProperty.call(o, k))
                    ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule)
            return mod;
        var result = {};
        if (mod != null)
            for (var k = ownKeys(mod), i = 0; i < k.length; i++)
                if (k[i] !== "default")
                    __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
const electron_1 = require("electron");
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const path_1 = __importStar(require("node:path"));
const agent_bridge_1 = require("./agent-bridge");
const assistant_1 = require("./assistant");
const backend_bridge_1 = require("./backend-bridge");
const config_1 = require("./config");
const gasflow_1 = require("./gasflow");
const logger_1 = require("./logger");
const relay_client_1 = require("./relay-client");
const wa_bridge_1 = require("./wa-bridge");
// Protótipo WhatsApp Web (pairing/status apenas — envio segue no Baileys).
const updater_1 = require("./updater");
// Helpers puros (testáveis sem Electron) — porta/URLs, resolução de paths,
// flags de boot e nomes de arquivo.
const app_helpers_1 = require("./app-helpers");
// P0 3.6 — gate de permissão para handlers IPC nativos (defesa em profundidade).
const ipc_permissions_1 = require("./ipc-permissions");
// Onda 3 — fluxo nativo splash → health/readiness → login/sessão segura.
const desktop_flow_1 = require("./desktop-flow");
const desktop_session_store_1 = require("./desktop-session-store");
const shell_page_1 = require("./shell-page");
let mainWindow = null;
let settings = (0, config_1.loadSettings)();
let sessionState = { token: null, refreshToken: null };
let shellState = { phase: "splash", message: "Verificando serviços do GasFlow..." };
let desktopBootInProgress = false;
let pendingDeepLink = null;
let updaterRegistered = false;
let backend;
let bridge;
let waBridge;
let assistant = null;
let relayClient = null;
const relay_ingest_1 = require("./relay-ingest");
// F10.3 — orquestrador: mantém os serviços vivos enquanto o app estiver aberto.
const { ServiceOrchestrator } = require("./orchestrator");
const { PrintWorker } = require("./print-worker");
const { printRawBytes } = require("./print-transport");
let orchestrator = null;
let printWorker = null;
// ── Helpers ──────────────────────────────────────────────────────────
// P0 §8: o Desktop tem dois modos explícitos.
//   central → cliente do Home Server (HTTPS + PostgreSQL central). NÃO sobe
//             backend local: um segundo banco (SQLite) na mesma máquina faria
//             o operador ver dados divergentes do painel web.
//   local   → comportamento histórico (uvicorn + SQLite no userData).
// `resolveServer` (app-helpers, testado sem GUI) decide a base URL e se os
// serviços locais sobem.
function resolvedServer() {
    return (0, app_helpers_1.resolveServer)(settings.mode || "local", settings.gasflowApiUrl, settings.centralUrl);
}
function runLocalServices() {
    return resolvedServer().runLocalServices;
}
function backendPort() {
    return (0, app_helpers_1.backendPort)(settings.gasflowApiUrl);
}
function backendUrl() {
    const resolved = resolvedServer();
    return resolved.baseUrl || (0, app_helpers_1.backendUrl)(settings.gasflowApiUrl);
}
function waBaseUrl() {
    return (0, app_helpers_1.waBaseUrl)(settings.waPort);
}
// ── Credenciais de serviço (print/relay) ────────────────────────────
// Modo local: chave GERADA nesta máquina e registrada pelo backend embutido.
// Modo central: chave de DISPOSITIVO emitida pelo administrador do Home Server
// (`deviceServiceKey`) — uma por computador, revogável, com escopo mínimo.
// NUNCA se envia uma chave global do Home Server para todos os desktops.
function printCredential() {
    return runLocalServices() ? (settings.printServiceKey || "") : (settings.deviceServiceKey || "");
}
function relayCredential() {
    return runLocalServices() ? (settings.relayServiceKey || "") : (settings.deviceServiceKey || "");
}
// ── Sessão nativa (cofre do SO; nunca localStorage em fluxo Desktop) ──
const desktopSessionCrypto = {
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
const desktopSessionIo = {
    readText: (file) => {
        try {
            return fs.readFileSync(file, "utf-8");
        }
        catch {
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
        }
        catch { /* já removido */ }
    },
};
function loadStoredDesktopSession() {
    const stored = desktop_session_store_1.readDesktopSession(electron_1.app.getPath("userData"), desktopSessionCrypto, desktopSessionIo);
    if (stored && stored.token) {
        sessionState = { token: stored.token, refreshToken: stored.refreshToken || "" };
    }
}
function persistDesktopSession() {
    const userData = electron_1.app.getPath("userData");
    // Default é não persistir sessão (mostrar login no próximo boot). Só grava
    // no cofre quando a política explícita restoreSession está ligada.
    if (sessionState.token && settings.restoreSession === true) {
        desktop_session_store_1.writeDesktopSession(userData, { token: sessionState.token, refreshToken: sessionState.refreshToken || "" }, desktopSessionCrypto, desktopSessionIo);
    }
    else {
        desktop_session_store_1.clearDesktopSession(userData, desktopSessionIo);
    }
}
function clearDesktopSessionState() {
    sessionState = { token: null, refreshToken: null };
    persistDesktopSession();
    (0, ipc_permissions_1.registerTokenProvider)(() => null);
    (0, ipc_permissions_1.clearPermissionCache)();
}
function shellPageUrl() {
    return "data:text/html;charset=utf-8," + encodeURIComponent(shell_page_1.SHELL_HTML);
}
function isShellSender(event) {
    if (!event || !mainWindow || event.sender !== mainWindow.webContents)
        return false;
    try {
        return String(event.sender.getURL() || "").startsWith("data:text/html");
    }
    catch {
        return false;
    }
}
function isTrustedAppSender(event) {
    if (!event || !mainWindow || event.sender !== mainWindow.webContents)
        return false;
    try {
        return (0, desktop_flow_1.isInternalAppUrl)(String(event.sender.getURL() || ""), backendUrl());
    }
    catch {
        return false;
    }
}
function setShellState(phase, message) {
    shellState = { phase, message };
    try {
        if (mainWindow && !mainWindow.isDestroyed())
            mainWindow.webContents.send("shell:state-changed", shellState);
    }
    catch { /* janela fechando */ }
}
function showShell(phase, message) {
    setShellState(phase, message);
    try {
        if (!mainWindow || mainWindow.isDestroyed())
            return;
        const current = String(mainWindow.webContents.getURL() || "");
        if (current.startsWith("data:text/html"))
            return;
        void mainWindow.loadURL(shellPageUrl()).catch((e) => logger_1.logger.error("app", `falha ao carregar shell: ${e?.message ?? e}`));
    }
    catch { /* best-effort */ }
}
function enterApp(route) {
    const target = (0, desktop_flow_1.safeInternalRoute)(route || pendingDeepLink || "/app", backendUrl());
    pendingDeepLink = null;
    if (!mainWindow || mainWindow.isDestroyed())
        return;
    const url = `${backendUrl().replace(/\/+$/, "")}${target}`;
    void mainWindow.loadURL(url).catch((e) => logger_1.logger.error("app", `falha ao abrir rota interna: ${e?.message ?? e}`));
}
function notify(title, body) {
    try {
        if (mainWindow?.isFocused())
            return;
        if (!electron_1.Notification.isSupported())
            return;
        new electron_1.Notification({ title, body, silent: false }).show();
    }
    catch {
        /* best-effort */
    }
}
function resolveFrontendDist() {
    const devDist = path.join(__dirname, "..", "..", "..", "frontend", "dist");
    return (0, app_helpers_1.resolveFrontendDist)({
        isPackaged: electron_1.app.isPackaged,
        resourcesPath: process.resourcesPath,
        devDist,
        exists: (p) => fs.existsSync(p),
    });
}
/** Python do backend: prefere venv local, senão python do PATH. */
function resolvePython() {
    const backendDir = electron_1.app.isPackaged
        ? path.join(process.resourcesPath, "backend")
        : path.join(__dirname, "..", "..", "..", "backend");
    return (0, app_helpers_1.resolvePython)({
        isPackaged: electron_1.app.isPackaged,
        resourcesPath: process.resourcesPath,
        backendDir,
        exists: (p) => fs.existsSync(p),
        cwd: process.cwd(),
    });
}
// ── Serviços ─────────────────────────────────────────────────────────
function ensureBackend() {
    if (backend)
        return backend;
    // Guarda de modo: em modo central não existe backend local, e subir um por
    // engano criaria o segundo banco que o modo central existe para evitar.
    if (!runLocalServices()) {
        throw new Error("Modo central: o backend local não é iniciado (use o Home Server).");
    }
    const { command, args, cwd } = resolvePython();
    const userData = electron_1.app.getPath("userData");
    const sqliteUrl = (0, app_helpers_1.sqliteDatabaseUrl)(userData);
    backend = new backend_bridge_1.BackendBridge({
        command,
        args: [...args, "--host", "127.0.0.1", "--port", String(backendPort())],
        cwd,
        healthUrl: `${backendUrl()}/health`,
        env: {
            DATABASE_URL: sqliteUrl,
            ADMIN_PASSWORD: settings.backendAdminPassword,
            FRONTEND_DIST: resolveFrontendDist(),
            WHATSAPP_SERVICE_URL: waBaseUrl(),
            WHATSAPP_SERVICE_KEY: settings.waApiKey,
            MARCOS_GAS_API_KEY: settings.waApiKey,
            // Credenciais de serviço INDEPENDENTES (§2): o print-worker e o
            // relay não herdam a chave do WhatsApp. O backend registra as
            // identidades no boot a partir destas envs (fail-closed: ausente
            // não cria credencial).
            PRINTER_SERVICE_KEY: settings.printServiceKey || "",
            RELAY_SERVICE_KEY: settings.relayServiceKey || "",
            // Tenant registrado nas credenciais de serviço — configuração do
            // servidor (coerente com relayTenant do modo local).
            SERVICE_CREDENTIAL_TENANT: settings.relayTenant || "default",
            // IA sem Ollama: o backend local usa o orquestrador de custo zero.
            AI_PROVIDER: "multi",
            ENVIRONMENT: "production",
        },
    }, (level, scope, message) => logger_1.logger[level](scope, message));
    return backend;
}
function ensureWaBridge() {
    if (waBridge)
        return waBridge;
    const waDist = path.join(__dirname, "..", "..", "..", "whatsapp", "dist", "server.js");
    const useDist = electron_1.app.isPackaged || fs.existsSync(waDist);
    const command = useDist ? process.execPath : "npx";
    const args = useDist
        ? [electron_1.app.isPackaged ? path.join("whatsapp", "dist", "server.js") : waDist]
        : ["tsx", "src/server.ts"];
    const userData = electron_1.app.getPath("userData");
    waBridge = new wa_bridge_1.WhatsAppBridge({
        command,
        args,
        cwd: useDist ? (electron_1.app.isPackaged ? process.resourcesPath : undefined) : path.join(__dirname, "..", "..", "..", "whatsapp"),
        env: {
            PORT: String(settings.waPort),
            DATA_DIR: path.join(userData, "whatsapp-data"),
            BAILEYS_AUTH_DIR: path.join(userData, "baileys_auth"),
            MARCOS_GAS_API_KEY: settings.waApiKey,
            GASFLOW_SERVICE_KEY: settings.waApiKey,
            GASFLOW_BACKEND_URL: backendUrl(),
            ...(useDist ? { ELECTRON_RUN_AS_NODE: "1" } : { WA_DEV: "1" }),
        },
        baseUrl: waBaseUrl(),
        apiKey: settings.waApiKey,
    });
    waBridge.on("log", ({ level, scope, message }) => logger_1.logger[level === "warn" ? "warn" : level](scope, message));
    waBridge.on("status", (s) => notify(s.running ? "💬 WhatsApp iniciado" : "💬 WhatsApp parado", `Serviço em ${settings.waPort}`));
    return waBridge;
}
function ensureAgentBridge() {
    if (bridge)
        return bridge;
    const agentDist = path.join(__dirname, "..", "..", "..", "agent", "dist", "index.js");
    const useDist = electron_1.app.isPackaged || fs.existsSync(agentDist);
    bridge = new agent_bridge_1.AgentBridge({
        command: useDist ? process.execPath : "npx",
        args: useDist
            ? [electron_1.app.isPackaged ? path.join("agent", "dist", "index.js") : agentDist, "--ipc"]
            : ["tsx", "src/index.ts", "--ipc"],
        cwd: useDist ? (electron_1.app.isPackaged ? process.resourcesPath : undefined) : path.join(__dirname, "..", "..", "..", "agent"),
        env: useDist ? { ELECTRON_RUN_AS_NODE: "1" } : { AGENT_DEV: "1" },
        getCredentials: () => ({
            apiUrl: backendUrl(),
            token: settings.gasflowToken,
            serviceKey: settings.agentServiceKey || "",
        }),
    });
    bridge.on("log", ({ level, scope, message }) => logger_1.logger[level === "warn" ? "warn" : level](scope, message));
    bridge.on("outcome", (outcome) => {
        logger_1.logger.info("agent", `[${outcome.integrationName}] ${outcome.message}`);
        notify(outcome.ok ? "✅ Sincronização concluída" : "❌ Falha na sincronização", `[${outcome.integrationName}] ${outcome.message}`);
    });
    bridge.on("status", (s) => {
        notify(s.running ? "🔄 Agente iniciado" : "🔄 Agente parado", "");
    });
    return bridge;
}
// ── F10.3 — Orquestrador de serviços ─────────────────────────────────
// Desired-state: cada serviço tem health check periódico e restart com
// backoff. Enquanto o app estiver aberto, um serviço que cai volta sozinho;
// após muitas falhas consecutivas o restart pausa (com notificação) em vez
// de ficar em crash-loop eterno. Estado de saúde persiste em userData.
function ensureOrchestrator() {
    if (orchestrator)
        return orchestrator;
    orchestrator = new ServiceOrchestrator();
    const userData = electron_1.app.getPath("userData");
    orchestrator.setPersistence(path.join(userData, "health-state.json"));
    const onEvent = (event) => {
        logger_1.logger.info("orchestrator", `${event.service}: ${event.type} — ${event.detail} (tentativa=${event.attempts})`);
        if (event.type === "paused") {
            notify("GasFlow — serviço pausado", `${event.service}: várias falhas seguidas. Abra Configurações para retomar.`);
        }
    };
    // Backend (API + frontend servido). Só existe em modo local: em modo
    // central o processo é do Home Server, e "reiniciar" aqui não faria
    // sentido (o app não é dono do processo).
    if (runLocalServices()) {
        orchestrator.register({
            name: "backend",
            start: () => ensureBackend().start(),
            stop: () => ensureBackend().stop(),
            isHealthy: async () => {
                try {
                    const res = await fetch(`${backendUrl()}/health`, { signal: AbortSignal.timeout(2000) });
                    return res.ok;
                }
                catch {
                    return false;
                }
            },
            onEvent,
        });
    }
    // Serviço WhatsApp (Baileys). Health: GET /api/health.
    orchestrator.register({
        name: "whatsapp",
        start: () => ensureWaBridge().start(),
        stop: () => ensureWaBridge().stop(),
        isHealthy: async () => {
            try {
                const res = await fetch(`${waBaseUrl()}/api/health`, { signal: AbortSignal.timeout(2000) });
                return res.ok;
            }
            catch {
                return false;
            }
        },
        onEvent,
    });
    // Agente de integração (subprocesso Node, JSON-lines sobre stdio).
    // Health = processo vivo: o agente roda mesmo sem token configurado (só
    // loga aviso), então sair é o único sinal confiável de queda — e é
    // exatamente o caso que precisa de restart automático.
    orchestrator.register({
        name: "agent",
        start: () => ensureAgentBridge().start(),
        stop: () => ensureAgentBridge().stop(),
        isHealthy: async () => ensureAgentBridge().status().running,
        onEvent,
    });
    // Impressão (F10.7): worker que consome a fila do backend e manda os
    // bytes ESC/POS para a impressora USB desta máquina. Health = ticks
    // recentes; "doente" = parou de consultar a fila.
    orchestrator.register({
        name: "printer",
        start: async () => {
            ensurePrintWorker().start();
        },
        stop: async () => {
            printWorker?.stop();
        },
        isHealthy: async () => ensurePrintWorker().isHealthy(),
        onEvent,
    });
    return orchestrator;
}
function ensurePrintWorker() {
    if (!printWorker) {
        printWorker = new PrintWorker({
            baseUrl: backendUrl(),
            // Credencial própria do agente de impressão (escopo printer.agent).
            // Local = chave da instalação; central = credencial do dispositivo.
            // Em nenhum dos dois é a chave do WhatsApp: impressão não alcança
            // o gateway.
            serviceKey: printCredential(),
            printerName: settings.printerName || "",
            // Anti-duplicata: o backend devolve o job à fila quando o POST do
            // resultado se perde, e o cupom não pode sair duas vezes.
            ledgerPath: path.join(electron_1.app.getPath("userData"), "printed-jobs.json"),
            onEvent: (event) => {
                logger_1.logger.info("print", `${event.type}: ${event.detail}`);
                if (event.type === "failed") {
                    notify("GasFlow — falha na impressão", event.detail);
                }
                else if (event.type === "unauthorized") {
                    // 401/403 repetido a cada poll não pode virar "sem sinal":
                    // o operador precisa saber que a credencial foi recusada.
                    notify("GasFlow — credencial de impressão recusada", event.detail);
                }
                else if (event.type === "expired") {
                    // Cupom de dia anterior que não saiu: sem aviso, o pedido fica
                    // sem cupom e ninguém percebe (não sai papel, então não há erro).
                    notify("GasFlow — cupons não impressos", event.detail);
                }
            },
        });
    }
    else {
        // Configurações podem ter mudado sem reiniciar o app.
        printWorker.setPrinterName(settings.printerName || "");
    }
    return printWorker;
}
/** Boot de um serviço sob orquestração — nunca rejeita (log + notificação). */
function startOrchestrated(name) {
    const orch = ensureOrchestrator();
    return orch.start(name).catch((e) => {
        logger_1.logger.warn("orchestrator", `${name}: boot inicial falhou — o health loop vai tentar de novo (${e.message})`);
    });
}
// ── Fluxo nativo: health/readiness → login (padrão) ou restauração explícita ──
async function completeDesktopReadiness(showSplash = true) {
    if (desktopBootInProgress)
        return;
    desktopBootInProgress = true;
    try {
        if (showSplash)
            setShellState("splash", "Verificando serviços do GasFlow...");
        const readiness = await desktop_flow_1.checkReadiness(backendUrl(), { fetchImpl: fetch });
        if (!readiness.ok) {
            logger_1.logger.warn("app", `readiness falhou após ${readiness.attempts} tentativa(s): ${readiness.detail}`);
            setShellState("error", "Serviço indisponível no momento. Verifique o servidor e tente novamente.");
            return;
        }
        // Política explícita: default é mostrar login. Só restaura quando o
        // operador ligou restoreSession e o token guardado valida em /auth/me.
        if (settings.restoreSession !== true) {
            if (sessionState.token)
                clearDesktopSessionState();
            setShellState("login", "Entre com sua conta para acessar o painel interno.");
            return;
        }
        let validated = false;
        if (sessionState.token) {
            validated = await desktop_flow_1.validateSessionToken(backendUrl(), sessionState.token, fetch);
        }
        if (desktop_flow_1.shouldRestoreSession({
            restoreSession: settings.restoreSession === true,
            storedToken: sessionState.token,
            validated,
        })) {
            (0, ipc_permissions_1.registerTokenProvider)(() => sessionState.token);
            (0, ipc_permissions_1.clearPermissionCache)();
            logger_1.logger.info("app", "sessão restaurada (token validado em /auth/me)");
            enterApp(pendingDeepLink || "/app");
            return;
        }
        if (sessionState.token)
            clearDesktopSessionState();
        setShellState("login", "Entre com sua conta para acessar o painel interno.");
    }
    finally {
        desktopBootInProgress = false;
    }
}
async function handleShellLogin(payload) {
    const parsed = desktop_flow_1.validateLoginPayload(payload);
    if (!parsed.ok)
        return { ok: false, error: parsed.error };
    const base = backendUrl().replace(/\/+$/, "");
    try {
        const res = await fetch(`${base}/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username: parsed.username, password: parsed.password, platform: "desktop" }),
            signal: AbortSignal.timeout(desktop_flow_1.LOGIN_TIMEOUT_MS),
        });
        let data = null;
        try {
            data = await res.json();
        }
        catch {
            data = null;
        }
        const access = data?.access_token || data?.token || "";
        if (!res.ok || !data?.success || typeof access !== "string" || !access) {
            logger_1.logger.warn("auth", `login nativo recusado (HTTP ${res.status})`);
            return { ok: false, error: res.status === 401 ? "Usuário ou senha inválidos" : "Não foi possível entrar agora" };
        }
        sessionState = {
            token: access,
            refreshToken: typeof data.refresh_token === "string" ? data.refresh_token : "",
        };
        persistDesktopSession();
        (0, ipc_permissions_1.registerTokenProvider)(() => sessionState.token);
        (0, ipc_permissions_1.clearPermissionCache)();
        logger_1.logger.info("auth", "login nativo aceito");
        enterApp(pendingDeepLink || "/app");
        return { ok: true };
    }
    catch (e) {
        const timeout = e?.name === "TimeoutError" || e?.name === "AbortError";
        logger_1.logger.warn("auth", `login nativo indisponível: ${timeout ? "timeout" : "erro de conexão"}`);
        return { ok: false, error: timeout ? "Tempo esgotado ao conectar ao servidor" : "Não foi possível conectar ao servidor" };
    }
}
async function handleDesktopRefresh() {
    if (!sessionState.refreshToken)
        return { ok: false };
    const base = backendUrl().replace(/\/+$/, "");
    try {
        const res = await fetch(`${base}/auth/refresh`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ refresh_token: sessionState.refreshToken }),
            signal: AbortSignal.timeout(desktop_flow_1.LOGIN_TIMEOUT_MS),
        });
        if (!res.ok) {
            if (res.status === 401) {
                clearDesktopSessionState();
                showShell("login", "Sua sessão expirou. Entre novamente.");
            }
            return { ok: false };
        }
        const data = await res.json();
        const access = data?.access_token || data?.token || "";
        if (typeof access !== "string" || !access)
            return { ok: false };
        sessionState = {
            token: access,
            refreshToken: typeof data.refresh_token === "string" && data.refresh_token ? data.refresh_token : sessionState.refreshToken,
        };
        persistDesktopSession();
        (0, ipc_permissions_1.registerTokenProvider)(() => sessionState.token);
        (0, ipc_permissions_1.clearPermissionCache)();
        return { ok: true, token: access };
    }
    catch {
        return { ok: false };
    }
}
async function handleDesktopLogout() {
    const current = sessionState.token;
    clearDesktopSessionState();
    if (current) {
        try {
            await fetch(`${backendUrl().replace(/\/+$/, "")}/auth/logout`, {
                method: "POST",
                headers: { Authorization: `Bearer ${current}` },
                signal: AbortSignal.timeout(3000),
            });
        }
        catch { /* logout local já efetivado */ }
    }
    logger_1.logger.info("auth", "logout nativo concluído");
    showShell("login", "Sessão encerrada. Entre com sua conta para continuar.");
    return { ok: true };
}
function registerShellIpc() {
    electron_1.ipcMain.handle("shell:state", (event) => {
        if (!isShellSender(event))
            return null;
        return shellState;
    });
    electron_1.ipcMain.handle("shell:retry", (event) => {
        if (!isShellSender(event))
            return { ok: false };
        void completeDesktopReadiness(true);
        return { ok: true };
    });
    electron_1.ipcMain.handle("shell:login", async (event, payload) => {
        if (!isShellSender(event))
            return { ok: false, error: "origem não autorizada" };
        return handleShellLogin(payload);
    });
    electron_1.ipcMain.handle("shell:quit", (event) => {
        if (!isShellSender(event))
            return { ok: false };
        electron_1.app.quit();
        return { ok: true };
    });
    electron_1.ipcMain.handle("auth:desktop-session-token", (event) => {
        if (!isTrustedAppSender(event) || !sessionState.token)
            return null;
        return sessionState.token;
    });
    electron_1.ipcMain.handle("auth:desktop-refresh", async (event) => {
        if (!isTrustedAppSender(event))
            return { ok: false };
        return handleDesktopRefresh();
    });
    electron_1.ipcMain.handle("auth:desktop-logout", async (event) => {
        if (!isTrustedAppSender(event))
            return { ok: false };
        return handleDesktopLogout();
    });
}
// ── IPC protegido (P0 3.6) ─────────────────────────────────────
// O token de sessão vive no localStorage da janela (mesma origem do login
// web) — o renderer o reporta ao main a cada login/logout/change-password,
// e o gate consulta /auth/me no backend local com cache de 30s.
// handlers IPC protegidos (defesa em profundidade — a validação primária
// permanece no backend via require_permission).
function registerProtectedIpc() {
    electron_1.ipcMain.handle("auth:session-token", (event, token) => {
        // No fluxo Desktop seguro o main é a única fonte da sessão: o renderer
        // não pode sobrescrever o token do gate IPC. No modo web/legado o
        // token reportado precisa vir de uma rota interna da mesma origem.
        if (!isTrustedAppSender(event) || sessionState.token)
            return { ok: false };
        if (!(0, app_helpers_1.isSessionToken)(token))
            return { ok: false };
        (0, ipc_permissions_1.registerTokenProvider)(() => token);
        ipc_permissions_1.clearPermissionCache();
        logger_1.logger.info("ipc.permissions", "token de sessão atualizado");
        return { ok: true };
    });
    electron_1.ipcMain.handle("auth:session-changed", (event) => {
        if (!isTrustedAppSender(event))
            return { ok: false };
        // login/logout/change-password: força refetch de permissões.
        ipc_permissions_1.clearPermissionCache();
        return { ok: true };
    });
    // Instalação de credencial de serviço pelo administrador autenticado nesta
    // janela (rotação/recuperação). A chave vai direto para o cofre DPAPI e
    // nunca para settings.json/log. O `kind` limita onde ela é gravada:
    //   device → modo central (impressão + relay deste computador)
    //   print  → modo local (agente de impressão)
    //   relay  → modo local (ingestão de localização)
    (0, ipc_permissions_1.registerProtectedHandler)("settings:setServiceKey", "admin.settings", async (_event, args) => {
        const { isServiceKey } = require("./service-key");
        const kind = args?.kind;
        const key = args?.key;
        if (!["device", "print", "relay"].includes(kind)) {
            return { ok: false, error: "tipo de credencial inválido" };
        }
        if (!isServiceKey(key)) {
            return { ok: false, error: "credencial inválida: esperado base64url de 32 bytes" };
        }
        const field = kind === "device" ? "deviceServiceKey" : kind === "print" ? "printServiceKey" : "relayServiceKey";
        settings = { ...settings, [field]: String(key) };
        (0, config_1.saveSettings)(settings);
        logger_1.logger.info("settings", `credencial de serviço (${kind}) atualizada (valor não registrado)`);
        return { ok: true };
    });
    // reports:export-pdf (F9) → printToPDF da view atual: os gráficos da
    // ReportsPage já estão renderizados no DOM, então imprimimos a própria
    // janela (paisagem — gráficos lado a lado) e salvamos no tmp.
    // Permissão: finance.export_pdf.
    (0, ipc_permissions_1.registerProtectedHandler)("reports:export-pdf", "finance.export_pdf", async (event) => {
        const wc = event.sender;
        const pdf = await wc.printToPDF({
            landscape: true,
            printBackground: true,
            margins: { top: 0.4, bottom: 0.4, left: 0.4, right: 0.4 },
        });
        const { shell } = require("electron");
        const { writeFile } = require("node:fs/promises");
        const { tmpdir } = require("node:os");
        const { join } = require("node:path");
        const outPath = join(tmpdir(), `gasflow-relatorio-entregas-${Date.now()}.pdf`);
        await writeFile(outPath, pdf);
        await shell.openPath(outPath);
        return { ok: true, path: outPath };
    });
    // purchase:export-pdf → printToPDF do webContents (handler nativo).
    // Recebe HTML já autorizado (o backend só devolve html para purchase.read);
    // aqui o gate garante purchase.read também na barreira IPC.
    (0, ipc_permissions_1.registerProtectedHandler)("purchase:export-pdf", "purchase.read", async (_event, args) => {
        const html = args?.html;
        if (typeof html !== "string" || !html)
            throw new Error("html ausente");
        const { BrowserWindow } = require("electron");
        // Janela offscreen dedicada: o printToPDF usa o conteúdo da nota,
        // não a view atual do app.
        const win = new BrowserWindow({ show: false, webPreferences: { offscreen: true } });
        try {
            await win.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
            const pdf = await win.webContents.printToPDF({
                landscape: false,
                printBackground: true,
                margins: { top: 0.4, bottom: 0.4, left: 0.4, right: 0.4 },
            });
            const { shell } = require("electron");
            const { writeFile } = require("node:fs/promises");
            const { tmpdir } = require("node:os");
            const { join } = require("node:path");
            const safeName = (0, app_helpers_1.sanitizePdfFilename)(args?.filename);
            const outPath = join(tmpdir(), safeName);
            await writeFile(outPath, pdf);
            await shell.openPath(outPath);
            return { ok: true, path: outPath };
        }
        finally {
            win.destroy();
        }
    });
}
// ── IPC de settings ─────────────────────────────────────────────
// settings:setWaEnabled — liga/desliga o serviço WhatsApp em runtime.
// Persiste em settings.json e inicia/para o waBridge conforme o novo valor.
// ── IPC de settings ─────────────────────────────────────────────
// settings:setWaEnabled — liga/desliga o serviço WhatsApp em runtime.
// Persiste em settings.json e inicia/para o waBridge conforme o novo valor.
function registerSettingsIpc() {
    // ── Impressão (F10.7) ────────────────────────────────
    // Listar as impressoras INSTALADAS no Windows (só o Electron consegue).
    electron_1.ipcMain.handle("printer:list", async () => {
        try {
            const printers = await mainWindow.webContents.getPrintersAsync();
            return {
                ok: true,
                printers: printers.map((p) => ({
                    name: p.name,
                    displayName: p.displayName || p.name,
                    isDefault: p.isDefault === true,
                    status: p.status,
                })),
            };
        }
        catch (e) {
            return { ok: false, printers: [], error: String(e?.message ?? e) };
        }
    });
    // Escolher a impressora: persiste e troca em runtime (sem reiniciar).
    electron_1.ipcMain.handle("settings:setPrinterName", async (_event, name) => {
        const next = typeof name === "string" ? name.trim() : "";
        settings = { ...settings, printerName: next };
        (0, config_1.saveSettings)(settings);
        ensurePrintWorker().setPrinterName(next);
        logger_1.logger.info("print", `impressora definida: ${next || "(nenhuma)"}`);
        return { ok: true, printerName: next };
    });
    // Estado local do worker (impressora, contadores, último erro).
    electron_1.ipcMain.handle("printer:status", () => ({ ok: true, status: ensurePrintWorker().status() }));
    // Teste de impressão: manda o cupom de teste ESC/POS direto para a
    // impressora escolhida e devolve o erro real quando falha.
    electron_1.ipcMain.handle("printer:test", async () => {
        const printerName = settings.printerName || "";
        if (!printerName) {
            return { ok: false, error: "Escolha uma impressora antes de testar." };
        }
        // O cupom de teste é montado aqui (o desktop não importa o formatador
        // Python do backend): só precisa provar que sai papel.
        const testPayload = Buffer.from(app_helpers_1.TEST_RECEIPT_ESCPOS, "binary");
        const result = await printRawBytes(printerName, testPayload);
        return { ok: result.ok, error: result.error, printerName };
    });
}
// Assistente WhatsApp: usa o orquestrador central do backend (custo zero).
// Sem token válido o assistente não inicia — nunca há inferência local.
function ensureAssistant() {
    if (assistant)
        return assistant;
    const client = new gasflow_1.GasFlowClient({ baseUrl: backendUrl(), token: settings.gasflowToken });
    assistant = new assistant_1.AssistantEngine({
        client,
        bridge: ensureWaBridge(),
        chat: (prompt) => client.aiChat(prompt, { module: "whatsapp" }),
        autoReply: () => settings.waAutoReply,
    });
    return assistant;
}
// ── Janela ───────────────────────────────────────────────────────────
function describeUrlForLog(target) {
    try {
        const parsed = new URL(target);
        return `${parsed.origin}${parsed.pathname}`;
    }
    catch {
        return "url-invalida";
    }
}
function createWindow() {
    mainWindow = new electron_1.BrowserWindow({
        width: 1360,
        height: 860,
        minWidth: 1024,
        title: "GasFlow",
        backgroundColor: "#0f1117",
        show: false,
        webPreferences: {
            contextIsolation: true,
            nodeIntegration: false,
            // §8.3: sandbox explícito. O preload só usa `require("electron")`
            // (contextBridge/ipcRenderer), que continua disponível sob sandbox —
            // nenhuma API do Node precisa escapulir para o renderer.
            sandbox: true,
            webSecurity: true,
            webviewTag: false,
            // Ponte IPC (window.gasflow + window.gasflowUpdater + gasflowShell).
            preload: path_1.default.join(__dirname, "..", "preload", "index.js"),
        },
    });
    // ── Política de navegação (§8.3 + Onda 3) ───────────────────────
    // Só origem do backend e rotas internas (`/app`, `/admin`). Storefront
    // público (`/`, `/produtos`, `/pedir`...), origens externas e redirects
    // para fora são bloqueados. Popups são sempre negados; links externos
    // explícitos vão para o navegador do sistema.
    mainWindow.webContents.setWindowOpenHandler(({ url }) => {
        if (/^https:\/\//i.test(url))
            void electron_1.shell.openExternal(url);
        return { action: "deny" };
    });
    const guardNavigation = (event, url) => {
        if (String(url || "").startsWith("data:text/html"))
            return;
        if (!(0, desktop_flow_1.isInternalAppUrl)(url, backendUrl())) {
            event.preventDefault();
            logger_1.logger.warn("app", `navegação bloqueada: ${describeUrlForLog(url)}`);
            return;
        }
        try {
            const parsed = new URL(url, backendUrl());
            if (parsed.pathname === "/app/login" || parsed.pathname === "/login") {
                event.preventDefault();
                showShell("login", "Entre com sua conta para acessar o painel interno.");
            }
        }
        catch {
            event.preventDefault();
        }
    };
    mainWindow.webContents.on("will-navigate", guardNavigation);
    mainWindow.webContents.on("will-redirect", guardNavigation);
    mainWindow.webContents.on("will-attach-webview", (event) => event.preventDefault());
    // Permissões de dispositivo: negadas por padrão (o app não usa câmera, mic
    // nem geolocalização no renderer; o rastreio do entregador é no Mobile).
    mainWindow.webContents.session.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
    // Logger espelha linhas para o renderer (console de logs da UI).
    logger_1.setRendererSender((channel, payload) => {
        try {
            if (mainWindow && !mainWindow.isDestroyed())
                mainWindow.webContents.send(channel, payload);
        }
        catch { /* janela fechando */ }
    });
    mainWindow.webContents.on("did-finish-load", () => {
        const current = String(mainWindow?.webContents.getURL() || "");
        if (current.startsWith("data:text/html"))
            return;
        // Renderer do app pronto: registra handlers e inicia o auto-update.
        if (!updaterRegistered) {
            (0, updater_1.registerUpdateIpc)();
            updaterRegistered = true;
        }
        (0, updater_1.setupAutoUpdate)(() => settings.updateChannel);
    });
    mainWindow.once("ready-to-show", () => mainWindow?.show());
    // Boot: página local de splash + login nativo (nunca o storefront público).
    setShellState("splash", "Verificando serviços do GasFlow...");
    void mainWindow.loadURL(shellPageUrl());
    mainWindow.on("closed", () => {
        mainWindow = null;
    });
}
function handleDeepLink(link) {
    if (!link)
        return;
    pendingDeepLink = link;
    if (mainWindow && !mainWindow.isDestroyed()) {
        try {
            mainWindow.show();
            mainWindow.focus();
            const current = String(mainWindow.webContents.getURL() || "");
            if ((0, desktop_flow_1.isInternalAppUrl)(current, backendUrl())) {
                enterApp(link);
            }
        }
        catch { /* best-effort */ }
    }
}
// ── Lifecycle ────────────────────────────────────────────────────────
const gotLock = electron_1.app.requestSingleInstanceLock();
if (!gotLock) {
    electron_1.app.quit();
}
else {
    electron_1.app.on("second-instance", (_event, argv) => {
        const link = (0, desktop_flow_1.findDeepLink)(argv);
        if (link)
            handleDeepLink(link);
        else
            mainWindow?.focus();
    });
    electron_1.app.whenReady().then(async () => {
        const server = resolvedServer();
        // Modo central mal configurado é fail-closed: sem URL válida não existe
        // a quem se conectar, e cair para o backend local esconderia o erro
        // enquanto o operador acharia estar no banco central.
        if (server.mode === "central" && server.error) {
            const { dialog } = await Promise.resolve().then(() => __importStar(require("electron")));
            await dialog.showErrorBox("GasFlow Desktop — modo central", `Configuração inválida do Home Server:\n\n${server.error}\n\n` +
                "Ajuste `centralUrl` em settings.json (ex.: https://gasflow.exemplo.com) e abra o app novamente.");
            electron_1.app.quit();
            return;
        }
        logger_1.logger.info("app", `modo ${server.mode} → ${server.baseUrl}`);
        loadStoredDesktopSession();
        pendingDeepLink = (0, desktop_flow_1.findDeepLink)(process.argv);
        // Plano de serviços decidido uma vez (flags do settings.json) — as
        // decisões puras ficam em app-helpers.planServices (testadas sem GUI).
        // Em modo central, gateway WhatsApp e agente locais não sobem (§8.1).
        const plan = (0, app_helpers_1.planServicesForMode)(settings, server.runLocalServices);
        // Handlers registrados cedo — o shell/renderer podem chamar após o preload.
        registerSettingsIpc();
        // Gate de permissões IPC (P0 3.6).
        registerProtectedIpc();
        // Fluxo nativo: splash + login (Onda 3).
        registerShellIpc();
        // A janela nasce imediatamente no splash local; backend/readiness vêm depois.
        createWindow();
        if (server.runLocalServices) {
            // F10.3: backend sob orquestração — falha no boot não mata o app;
            // o shell mostra erro com retry limitado.
            await startOrchestrated("backend");
            logger_1.logger.info("app", "backend solicitado; aguardando health/readiness para liberar o login");
        }
        else {
            logger_1.logger.info("app", `cliente do Home Server: ${server.baseUrl}`);
        }
        // Serviços em segundo plano sob orquestração — independentes: falha
        // de um não trava o outro. waEnabled=false pula o WhatsApp.
        if (plan.whatsapp) {
            void startOrchestrated("whatsapp").then(() => {
                if (!plan.assistant)
                    return;
                if (!settings.gasflowToken) {
                    logger_1.logger.warn("ai.assistant", "sem gasflowToken — assistente não inicia (nenhuma inferência local)");
                    return;
                }
                ensureAssistant().start();
            });
        }
        else {
            logger_1.logger.info("wa.bridge.skipped", "waEnabled=false");
        }
        // F10.3: agente também sob orquestração (antes só havia retry no boot).
        void startOrchestrated("agent");
        // F10.7: worker de impressão (pula se desligado nas configurações).
        // Fail-closed: sem credencial não há como autenticar na fila. No modo
        // central isso é o esperado até o administrador registrar ESTE
        // dispositivo — subir o worker sem chave só produziria 401 silencioso.
        if (plan.printer && !printCredential()) {
            logger_1.logger.warn("print", server.runLocalServices
                ? "sem credencial de impressão nesta instalação — worker não iniciado"
                : "modo central: dispositivo sem credencial registrada — peça ao administrador " +
                    "POST /admin/service-credentials/devices e instale a chave nas configurações");
        }
        else if (plan.printer) {
            void startOrchestrated("printer");
        }
        else {
            logger_1.logger.info("print", "printerEnabled=false — worker de impressão não iniciado");
        }
        logger_1.logger.info("ai.setup", "IA local removida; apenas IA central de custo zero no backend");
        // App do Entregador (Fase 1): relay outbound p/ localização em tempo
        // real. Desligado por padrão (relayEnabled=false no settings.json).
        // A decisão (flag E url) vem do plano de serviços, a mesma testada em
        // app-helpers.planServices.
        if (plan.relay && !relayCredential()) {
            logger_1.logger.warn("relay", server.runLocalServices
                ? "sem credencial de relay nesta instalação — ingestão não iniciada"
                : "modo central: dispositivo sem credencial registrada — ingestão de posições não iniciada");
        }
        else if (plan.relay) {
            const relayIngest = new relay_ingest_1.IngestClient({
                baseUrl: backendUrl(),
                serviceKey: relayCredential(),
                tenantId: settings.relayTenant || "",
                log: (level, scope, message) => logger_1.logger[level](scope, message),
            });
            relayClient = new relay_client_1.RelayClient({
                relayUrl: settings.relayUrl,
                tenantId: settings.relayTenant || "default",
                token: settings.relayToken || "",
                log: (scope, message) => logger_1.logger.info(scope, message),
                onLocation: (payload) => {
                    // UI em tempo real (mapa vivo sem esperar o polling de 30s)
                    if (mainWindow && !mainWindow.isDestroyed())
                        mainWindow.webContents.send("gasflow:driver-location", payload);
                    // Persistência: backend → driver_locations → mapa
                    relayIngest.ingestDriverLocation(payload);
                },
                onStatus: (s) => logger_1.logger.info("relay", `status: ${s}`),
            });
            relayClient.start();
        }
        await completeDesktopReadiness(false);
        electron_1.app.on("activate", () => {
            if (electron_1.BrowserWindow.getAllWindows().length === 0) {
                createWindow();
                void completeDesktopReadiness(false);
            }
        });
    });
    electron_1.app.on("before-quit", () => {
        // F10.3: para os health loops e persiste o estado final.
        void orchestrator?.stopAll();
    });
    electron_1.app.on("window-all-closed", () => {
        void bridge?.stop();
        void waBridge?.stop();
        void backend?.stop();
        if (process.platform !== "darwin")
            electron_1.app.quit();
    });
}
//# sourceMappingURL=index.js.map