/**
 * Helpers puros do main process (index.ts).
 *
 * Motivo da separação: index.ts aciona o boot do Electron no require, então
 * nada nele é importável num teste. Aqui ficam as decisões de configuração e
 * formatação — todas sem dependência do Electron (fs/path entram injetados),
 * de modo que tests/app-helpers.test.ts cubra o comportamento sem GUI.
 */
import * as path from "node:path";

/** Porta do backend a partir de settings.gasflowApiUrl (default 8000). */
export function backendPort(apiUrl: string): number {
    const m = (apiUrl || "").match(/:(\d+)/);
    return m ? Number.parseInt(m[1], 10) : 8000;
}

/** Base URL local do backend FastAPI. */
export function backendUrl(apiUrl: string): string {
    return `http://127.0.0.1:${backendPort(apiUrl)}`;
}

// ── Modo operacional: Home Server (central) x instalação local ─────────
//
// O Desktop nasceu como instalação autossuficiente: subia o uvicorn em
// 127.0.0.1 com SQLite no userData e carregava o frontend servido por ele.
// `backendUrl()` forçava loopback e **descartava o host** da URL configurada,
// então era impossível apontar o app para o Home Server.
//
// Agora a escolha é explícita (`mode`) e as duas modalidades não se misturam:
//   - "central": cliente do Home Server (HTTPS, PostgreSQL central). Nenhum
//     backend local sobe; um banco central e um local na mesma máquina é
//     exatamente a confusão que este modo evita.
//   - "local": comportamento histórico, inalterado (backend + SQLite locais).

export type DesktopMode = "central" | "local";

/** Hosts considerados locais (loopback). */
export function isLoopbackHost(hostname: string): boolean {
    const h = (hostname || "").toLowerCase();
    return h === "localhost" || h === "127.0.0.1" || h === "::1" || h === "[::1]" || h === "0.0.0.0";
}

export interface NormalizedUrl {
    baseUrl: string;
    isRemote: boolean;
    error?: string;
}

/**
 * Normaliza a URL do servidor central.
 *
 * Regras (uma URL de servidor é configuração de infraestrutura, não texto
 * livre):
 * - apenas http/https — `file:`, `javascript:`, `data:` etc. recusados;
 * - sem credenciais embutidas (`user:pass@host`) — ficariam expostas em log;
 * - sem query/hash;
 * - host remoto **exige** HTTPS: tráfego de operação (pedidos, clientes,
 *   financeiro) não trafega em claro fora da máquina;
 * - barra final removida para as junções de path serem previsíveis.
 */
export function normalizeServerUrl(raw: string): NormalizedUrl {
    const value = (raw || "").trim();
    if (!value) return { baseUrl: "", isRemote: false, error: "URL vazia" };

    let url: URL;
    try {
        url = new URL(value);
    } catch {
        return { baseUrl: "", isRemote: false, error: "URL inválida" };
    }

    if (url.protocol !== "http:" && url.protocol !== "https:") {
        return { baseUrl: "", isRemote: false, error: `protocolo não suportado: ${url.protocol}` };
    }
    if (url.username || url.password) {
        return { baseUrl: "", isRemote: false, error: "a URL não pode conter credenciais" };
    }
    if (url.search || url.hash) {
        return { baseUrl: "", isRemote: false, error: "a URL não pode conter query string ou fragmento" };
    }

    const isRemote = !isLoopbackHost(url.hostname);
    if (isRemote && url.protocol !== "https:") {
        return { baseUrl: "", isRemote, error: "acesso remoto exige HTTPS" };
    }

    // Remove barra final (e mantém barra raiz).
    const pathname = url.pathname.replace(/\/+$/, "");
    return { baseUrl: `${url.protocol}//${url.host}${pathname}`, isRemote };
}

export interface ResolvedServer {
    mode: DesktopMode;
    /** Base URL que o renderer, o cliente HTTP e o agente usam. */
    baseUrl: string;
    /** `true` quando o servidor está fora desta máquina. */
    isRemote: boolean;
    /** `true` quando o app deve subir backend/WhatsApp/watchdog locais. */
    runLocalServices: boolean;
    error?: string;
}

/**
 * Decide a base URL e o que subir, a partir das configurações.
 *
 * Central: usa a URL configurada (sem forçar loopback) e **não** sobe o
 * backend local. Local: mantém exatamente o comportamento histórico.
 */
export function resolveServer(mode: DesktopMode, apiUrl: string, centralUrl?: string): ResolvedServer {
    if (mode === "central") {
        // Somente `centralUrl`. Cair para `gasflowApiUrl` (que é
        // `http://localhost:8000` por default) reconectaria o app ao backend
        // local sem o operador perceber — o oposto do que o modo central quer.
        const normalized = normalizeServerUrl((centralUrl || "").trim());
        if (normalized.error || !normalized.baseUrl) {
            return {
                mode,
                baseUrl: "",
                isRemote: normalized.isRemote,
                runLocalServices: false,
                error: normalized.error || "servidor central não configurado",
            };
        }
        return {
            mode,
            baseUrl: normalized.baseUrl,
            isRemote: normalized.isRemote,
            // Central = cliente. Subir um uvicorn local criaria um segundo
            // banco (SQLite) e o operador passaria a ver dados divergentes.
            runLocalServices: false,
        };
    }
    return { mode: "local", baseUrl: backendUrl(apiUrl), isRemote: false, runLocalServices: true };
}

/** Base URL local do serviço WhatsApp (porta vinda de settings.waPort). */
export function waBaseUrl(waPort: number | string): string {
    return `http://127.0.0.1:${waPort}`;
}

/** URL SQLAlchemy do SQLite embutido no userData (separador sempre "/"). */
export function sqliteDatabaseUrl(userData: string): string {
    return `sqlite:///${path.join(userData, "gasflow.db").replace(/\\/g, "/")}`;
}

export interface FrontendDistOptions {
    isPackaged: boolean;
    resourcesPath: string;
    devDist: string;
    exists: (p: string) => boolean;
}

/** Frontend servido pelo backend: recursos do pacote em prod, dist local em dev. */
export function resolveFrontendDist(opts: FrontendDistOptions): string {
    if (opts.isPackaged) {
        return path.join(opts.resourcesPath, "frontend");
    }
    return opts.exists(opts.devDist) ? opts.devDist : "";
}

export interface PythonLaunch {
    command: string;
    args: string[];
    cwd: string;
}

export interface PythonOptions {
    isPackaged: boolean;
    resourcesPath: string;
    backendDir: string;
    exists: (p: string) => boolean;
    cwd: string;
}

/** Python do backend: binário empacotado → venv local → python do PATH. */
export function resolvePython(opts: PythonOptions): PythonLaunch {
    if (opts.isPackaged) {
        const packagedBackend = path.join(opts.backendDir, "gasflow-backend.exe");
        if (opts.exists(packagedBackend)) {
            return { command: packagedBackend, args: [], cwd: opts.backendDir };
        }
    }
    const venvPython = path.join(opts.backendDir, ".venv", "Scripts", "python.exe");
    const cwd = opts.exists(path.join(opts.backendDir, "app", "main.py")) ? opts.backendDir : opts.cwd;
    const args = ["-m", "uvicorn", "app.main:app"];
    if (opts.exists(venvPython)) {
        return { command: venvPython, args, cwd };
    }
    return { command: "python", args, cwd };
}

/**
 * Nome de arquivo do PDF de compra: só [a-zA-Z0-9._-], restante vira "_" (evita
 * path traversal no caminho do tmp). Valor vazio/não-string cai no fallback.
 */
export function sanitizePdfFilename(filename: unknown, fallback = "nota-compra.pdf"): string {
    const name = typeof filename === "string" && filename ? filename : fallback;
    return name.replace(/[^a-zA-Z0-9._-]/g, "_");
}

/** Token de sessão reportado pelo renderer é válido só quando é string. */
export function isSessionToken(token: unknown): token is string {
    return typeof token === "string";
}

/** Cupom de teste em ESC/POS (80mm): inicializa, escreve e corta. */
export const TEST_RECEIPT_ESCPOS = "\x1b@" + "\x1b\x21\x10" + "        GASFLOW         \n" + "\x1b\x21\x00" +
    "------------------------------------------\n" +
    "     TESTE DE IMPRESSORA\n" +
    "------------------------------------------\n" +
    "Se este cupom saiu, a impressora esta\n" +
    "configurada e os cupons de pedido vao\n" +
    "sair automaticamente.\n" +
    "------------------------------------------\n" +
    "\n\n\n" + "\x1bi";

export interface ServicePlanSettings {
    waEnabled?: boolean;
    waAutoReply?: boolean;
    printerEnabled?: boolean;
    waWebPanel?: { enabled?: boolean } | undefined;
    relayEnabled?: boolean;
    relayUrl?: string;
}

export interface ServicePlan {
    whatsapp: boolean;
    assistant: boolean;
    printer: boolean;
    waWebPanel: boolean;
    relay: boolean;
}

/**
 * Quais serviços o boot deve subir. Flags default OFF só quando explícitas
 * (`!== false`), preservando instalações antigas sem a chave no settings.json.
 */
export function planServices(settings: ServicePlanSettings): ServicePlan {
    const whatsapp = settings.waEnabled !== false;
    return {
        whatsapp,
        assistant: whatsapp && Boolean(settings.waAutoReply),
        printer: settings.printerEnabled !== false,
        waWebPanel: settings.waWebPanel?.enabled === true,
        relay: Boolean(settings.relayEnabled && settings.relayUrl),
    };
}

/**
 * Plano de serviços ajustado pelo modo operacional.
 *
 * Em modo central o gateway WhatsApp e o agente **locais** não sobem: o Home
 * Server já tem o seu, e dois gateways na mesma empresa significam duas
 * sessões do mesmo número disputando o WhatsApp. Impressão continua local por
 * natureza (a impressora está na máquina do operador), e o relay também — ele
 * escuta o App do Entregador, não o banco central.
 */
export function planServicesForMode(settings: ServicePlanSettings, localServices: boolean): ServicePlan {
    const plan = planServices(settings);
    if (localServices) return plan;
    return { ...plan, whatsapp: false, assistant: false };
}
