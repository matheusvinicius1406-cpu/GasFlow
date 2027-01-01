import { app, BrowserWindow, ipcMain } from "electron";
import { createHash, createPublicKey, verify as cryptoVerify } from "node:crypto";
import { createReadStream } from "node:fs";
import * as fs from "node:fs/promises";
import * as path from "node:path";
import { spawn, spawnSync } from "node:child_process";
import { logLine } from "./logger";

/**
 * Auto-update próprio do GasFlow Desktop.
 *
 * Não usa electron-updater nem GitHub Releases. A fonte é o próprio servidor
 * GasFlow:
 *   GET {baseUrl}/api/v1/system/updates/check?component=desktop&...
 *   GET {baseUrl}/api/v1/system/updates/manifest?component=desktop&channel=...
 *
 * Regras:
 * - consulta não bloqueante: timeout + retry/backoff exponencial + cache da
 *   última resposta válida;
 * - falha de rede nunca derruba/ trava o app; o usuário vê mensagem amigável;
 * - pacote só fica pronto depois de tamanho + SHA-256 + assinatura (quando
 *   configurada) + versão mínima/plataforma;
 * - instalação mantém o app atual funcionando se o instalador não abrir;
 * - canal beta pode solicitar rollback para o release estável.
 */

export type UpdateStatus =
    | "idle"
    | "checking"
    | "available"
    | "downloading"
    | "verifying"
    | "preparing"
    | "ready"
    | "installing"
    | "up-to-date"
    | "error"
    | "incompatible";

export interface UpdateSignature {
    alg: string;
    key_id?: string;
    signature?: string;
    value?: string;
}

export interface UpdateRelease {
    component: string;
    channel: string;
    version: string;
    build_id?: string | null;
    release_date?: string | null;
    published_at?: string | null;
    status?: string;
    mandatory?: boolean;
    minimum_supported_version?: string | null;
    sha256: string;
    size_bytes: number;
    url: string;
    notes?: string[];
    rollout?: { percentage?: number };
    platforms?: string[];
    version_code?: number;
    minimum_supported_version_code?: number;
    runtime_version?: string;
    minimum_supported_android?: number;
    signature?: UpdateSignature | null;
}

export interface UpdateState {
    status: UpdateStatus;
    /** Versão oferecida/baixada pelo updater (não é a instalada). */
    version: string | null;
    progress: number;
    error: string | null;
    /** Código técnico para logs/diagnóstico; nunca exibido cru ao usuário. */
    errorCode?: string | null;
    /** Versão instalada nesta máquina (`app.getVersion()`), quando legível. */
    currentVersion?: string | null;
    /** Canal de atualização em uso (`stable`, `beta`). */
    channel?: string | null;
    mandatory?: boolean;
    notes?: string[];
    reason?: string | null;
    release?: UpdateRelease | null;
    fromCache?: boolean;
    checkedAt?: string | null;
}

export interface CheckResponse {
    status: string;
    component?: string;
    channel?: string;
    current_version?: string | null;
    latest_version?: string | null;
    mandatory?: boolean;
    reason?: string;
    message?: string;
    release?: UpdateRelease | null;
    checked_at?: string;
}

export type UpdateLog = (level: "info" | "warn", scope: string, message: string) => void;

export interface AuthenticodeCheckResult {
    ok: boolean;
    reason?: string;
    publisher?: string | null;
}

export type AuthenticodeVerifier = (
    installerPath: string,
    expectedPublishers: string[],
) => Promise<AuthenticodeCheckResult>;

export interface UpdateManagerDeps {
    appVersion?: () => string | null;
    channel?: () => string;
    baseUrl?: () => string | null;
    fetchFn?: typeof fetch;
    downloadDir?: string;
    cacheFile?: string;
    timeoutMs?: number;
    downloadIdleTimeoutMs?: number;
    maxCheckAttempts?: number;
    retryBaseDelayMs?: number;
    sleep?: (ms: number) => Promise<void>;
    autoDownload?: boolean;
    now?: () => number;
    log?: UpdateLog;
    launchInstaller?: (installerPath: string) => void | Promise<void>;
    quit?: () => void;
    trustedKeys?: Record<string, string>;
    expectedPublishers?: string[];
    verifyAuthenticode?: AuthenticodeVerifier;
    platform?: string;
    clientId?: string;
}

export const FRIENDLY_CHECK_FAILED =
    "Não foi possível verificar atualizações agora. Tente novamente mais tarde.";
export const FRIENDLY_INCOMPATIBLE =
    "Esta atualização não é compatível com esta instalação.";
export const FRIENDLY_INVALID_PACKAGE =
    "O pacote de atualização disponível está inválido. Tente novamente mais tarde.";
export const FRIENDLY_DOWNLOAD_FAILED =
    "Não foi possível baixar a atualização. Verifique sua conexão e tente novamente.";
export const FRIENDLY_INTEGRITY_FAILED =
    "O pacote de atualização não passou na verificação de integridade.";
export const FRIENDLY_INSTALL_FAILED =
    "Não foi possível iniciar a instalação. O aplicativo continua funcionando normalmente.";

const UPDATE_COMPONENT = "desktop";
const UPDATE_PLATFORM = process.platform;

function normalizeChannel(raw: string | null | undefined): "stable" | "beta" {
    const value = (raw || "").trim().toLowerCase();
    return value === "beta" ? "beta" : "stable";
}

function normalizeSha(value: unknown): string {
    return typeof value === "string" ? value.replace(/[^0-9a-fA-F]/g, "").toLowerCase() : "";
}

function isValidSha(value: string): boolean {
    return value.length === 64 && /^[0-9a-f]+$/.test(value);
}

function parseSemver(value: unknown): number[] | null {
    if (typeof value !== "string") return null;
    const match = /^v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$/.exec(value.trim());
    if (!match) return null;
    return [Number(match[1]), Number(match[2]), Number(match[3])];
}

export function compareSemver(a: string, b: string): number {
    const left = parseSemver(a);
    const right = parseSemver(b);
    if (!left || !right) return 0;
    for (let index = 0; index < 3; index += 1) {
        if (left[index] !== right[index]) return left[index] - right[index];
    }
    return 0;
}

function isAllowedPackageUrl(rawUrl: string, baseUrl: string | null): boolean {
    try {
        const parsed = new URL(rawUrl, baseUrl ? `${baseUrl.replace(/\/+$/, "")}/` : undefined);
        if (parsed.username || parsed.password) return false;
        if (parsed.protocol === "https:") return true;
        // HTTP só para loopback (desenvolvimento/homologação local).
        return parsed.protocol === "http:" && (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1");
    } catch {
        return false;
    }
}

function defaultSleep(ms: number): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

async function hashFile(filePath: string): Promise<string> {
    return new Promise((resolve, reject) => {
        const hash = createHash("sha256");
        const stream = createReadStream(filePath);
        stream.on("data", (chunk) => hash.update(chunk));
        stream.on("error", reject);
        stream.on("end", () => resolve(hash.digest("hex").toLowerCase()));
    });
}

function safeFileName(version: string, sha: string): string {
    const safeVersion = version.replace(/[^A-Za-z0-9._-]/g, "_").slice(0, 40) || "update";
    return `GasFlow-Desktop-Setup-${safeVersion}-${sha.slice(0, 8)}.exe`;
}

function loadPublicKey(value: string) {
    const trimmed = value.trim();
    if (trimmed.startsWith("-----BEGIN")) return createPublicKey(trimmed);
    return createPublicKey({ key: Buffer.from(trimmed, "base64"), format: "der", type: "spki" });
}

function normalizePublisherSubject(value: string): string {
    return value
        .split(",")
        .map((part) => part.trim().replace(/\s+/g, " "))
        .filter(Boolean)
        .join(",");
}

function publisherMatches(subject: string, expected: string[]): boolean {
    const normalizedSubject = normalizePublisherSubject(subject).toLowerCase();
    if (!normalizedSubject) return false;
    const subjectCnMatch = /(?:^|,)cn=([^,]+)/i.exec(normalizedSubject);
    const subjectCn = subjectCnMatch ? subjectCnMatch[1].trim().toLowerCase() : "";
    for (const raw of expected) {
        const wanted = normalizePublisherSubject(String(raw || ""));
        if (!wanted) continue;
        const wantedLower = wanted.toLowerCase();
        if (wantedLower === normalizedSubject) return true;
        if (!wantedLower.includes("=") && subjectCn && wantedLower === subjectCn) return true;
    }
    return false;
}

/**
 * Verifica a assinatura Authenticode do instalador no Windows antes de
 * executá-lo: `Get-AuthenticodeSignature` valida a assinatura e a cadeia de
 * confiança do SO; o publisher (Subject/CN) precisa constar da lista
 * configurada. Falha fechada em qualquer erro.
 */
export const defaultVerifyAuthenticode: AuthenticodeVerifier = async (installerPath, expectedPublishers) => {
    if (process.platform !== "win32") return { ok: false, reason: "authenticode_platform_unsupported" };
    if (!Array.isArray(expectedPublishers) || expectedPublishers.length === 0) {
        return { ok: false, reason: "authenticode_publisher_unconfigured" };
    }
    const script = [
        "$ErrorActionPreference = 'Stop'",
        "$sig = Get-AuthenticodeSignature -LiteralPath $env:GASFLOW_AUTHENTICODE_PATH",
        "$cert = $sig.SignerCertificate",
        "[pscustomobject]@{",
        "  status = [string]$sig.Status;",
        "  subject = if ($cert) { [string]$cert.Subject } else { '' };",
        "  thumbprint = if ($cert) { [string]$cert.Thumbprint } else { '' };",
        "  timestamp = [bool]$sig.TimeStamperCertificate",
        "} | ConvertTo-Json -Compress",
    ].join("; ");
    const result = spawnSync("powershell.exe", ["-NoProfile", "-NonInteractive", "-Command", script], {
        encoding: "utf8",
        timeout: 30_000,
        windowsHide: true,
        env: { ...process.env, GASFLOW_AUTHENTICODE_PATH: installerPath },
    });
    if (result.error || result.status !== 0) {
        return { ok: false, reason: "authenticode_check_failed" };
    }
    let parsed: { status?: string; subject?: string; thumbprint?: string; timestamp?: boolean };
    try {
        const line = String(result.stdout || "")
            .trim()
            .split(/\r?\n/)
            .filter(Boolean)
            .pop();
        parsed = JSON.parse(line || "{}");
    } catch {
        return { ok: false, reason: "authenticode_check_failed" };
    }
    const status = String(parsed.status || "");
    if (status !== "Valid") return { ok: false, reason: "authenticode_invalid", publisher: parsed.subject || null };
    const subject = String(parsed.subject || "");
    if (!subject || !String(parsed.thumbprint || "").trim()) {
        return { ok: false, reason: "authenticode_invalid", publisher: subject || null };
    }
    if (!publisherMatches(subject, expectedPublishers)) {
        return { ok: false, reason: "authenticode_publisher_mismatch", publisher: subject };
    }
    return { ok: true, publisher: subject };
}

async function verifyPackageSignature(
    filePath: string,
    release: UpdateRelease,
    trustedKeys: Record<string, string>,
): Promise<{ ok: boolean; reason?: string }> {
    const signature = release.signature;
    if (!signature) return { ok: true };
    const keyId = String(signature.key_id || "");
    const rawKey = keyId ? trustedKeys[keyId] : undefined;
    if (!rawKey) return { ok: false, reason: "signature_key_unknown" };
    const encoded = signature.signature || signature.value || "";
    if (!encoded) return { ok: false, reason: "signature_missing" };
    try {
        const alg = String(signature.alg || "").toLowerCase();
        const data = await fs.readFile(filePath);
        const signatureBytes = Buffer.from(encoded, "base64");
        if (!signatureBytes.length) return { ok: false, reason: "signature_invalid" };
        const key = loadPublicKey(rawKey);
        let valid = false;
        if (alg === "ed25519") {
            valid = cryptoVerify(null, data, key, signatureBytes);
        } else if (alg === "rsa-sha256" || alg === "sha256-rsa") {
            valid = cryptoVerify("sha256", data, key, signatureBytes);
        } else if (alg === "ecdsa-p256-sha256" || alg === "sha256") {
            valid = cryptoVerify("sha256", data, { key, dsaEncoding: "der" }, signatureBytes);
        } else {
            return { ok: false, reason: "signature_alg_unsupported" };
        }
        return valid ? { ok: true } : { ok: false, reason: "signature_invalid" };
    } catch {
        return { ok: false, reason: "signature_invalid" };
    }
}

export function createUpdateManager(initialDeps: UpdateManagerDeps = {}) {
    let deps: UpdateManagerDeps = { ...initialDeps };
    const log: UpdateLog = (level, scope, message) => {
        const logger = deps.log ?? logLine;
        try {
            logger(level, scope, message);
        } catch {
            /* logging nunca deve derrubar o updater */
        }
    };
    let state: UpdateState = {
        status: "idle",
        version: null,
        progress: 0,
        error: null,
        errorCode: null,
        mandatory: false,
        notes: [],
        reason: null,
        release: null,
        fromCache: false,
        checkedAt: null,
    };
    const listeners = new Set<(state: UpdateState) => void>();
    let activeCheck: Promise<UpdateState> | null = null;
    let activeDownload: Promise<UpdateState> | null = null;
    let forcedChannel: "stable" | "beta" | null = null;

    function get(): UpdateState {
        return { ...state, release: state.release ? { ...state.release } : state.release };
    }

    function set(patch: Partial<UpdateState>): UpdateState {
        state = { ...state, ...patch };
        for (const listener of listeners) {
            try {
                listener(get());
            } catch {
                // Um listener quebrado não deve derrubar o updater.
            }
        }
        return get();
    }

    function subscribe(fn: (s: UpdateState) => void): () => boolean {
        listeners.add(fn);
        return () => listeners.delete(fn);
    }

    function configure(patch: UpdateManagerDeps): void {
        deps = { ...deps, ...patch };
    }

    function currentVersion(): string | null {
        try {
            const version = deps.appVersion?.();
            return typeof version === "string" && version.length > 0 ? version : null;
        } catch {
            return null;
        }
    }

    function currentChannel(): "stable" | "beta" {
        try {
            return normalizeChannel(deps.channel?.());
        } catch {
            return "stable";
        }
    }

    function baseUrl(): string | null {
        try {
            const value = deps.baseUrl?.();
            return typeof value === "string" && value.trim().length > 0 ? value.replace(/\/+$/, "") : null;
        } catch {
            return null;
        }
    }

    function cacheFilePath(): string | null {
        if (deps.cacheFile) return deps.cacheFile;
        try {
            const userData = app.getPath("userData");
            return path.join(userData, "updates", "desktop-check-cache.json");
        } catch {
            return null;
        }
    }

    function downloadDirectory(): string {
        if (deps.downloadDir) return deps.downloadDir;
        try {
            return path.join(app.getPath("userData"), "updates", "downloads");
        } catch {
            return path.join(process.cwd(), ".gasflow-updates");
        }
    }

    async function readCache(channel: string): Promise<CheckResponse | null> {
        const file = cacheFilePath();
        if (!file) return null;
        try {
            const raw = await fs.readFile(file, "utf8");
            const parsed = JSON.parse(raw) as { channel?: string; response?: CheckResponse };
            if (!parsed || parsed.channel !== channel || !parsed.response) return null;
            return parsed.response;
        } catch {
            return null;
        }
    }

    async function writeCache(channel: string, response: CheckResponse): Promise<void> {
        const file = cacheFilePath();
        if (!file) return;
        try {
            await fs.mkdir(path.dirname(file), { recursive: true });
            const tmp = `${file}.${process.pid}.tmp`;
            await fs.writeFile(tmp, JSON.stringify({ channel, savedAt: new Date().toISOString(), response }), "utf8");
            await fs.rename(tmp, file);
        } catch (error) {
            log("warn", "updater", `cache não gravado: ${error instanceof Error ? error.message : String(error)}`);
        }
    }

    interface FetchOutcome {
        ok: boolean;
        response?: CheckResponse;
        error?: string;
        httpStatus?: number;
    }

    async function requestCheck(
        channel: "stable" | "beta",
        options: { allowDowngrade?: boolean } = {},
    ): Promise<FetchOutcome> {
        const base = baseUrl();
        if (!base) return { ok: false, error: "base_url_unavailable" };
        const params = new URLSearchParams({
            component: UPDATE_COMPONENT,
            channel,
            platform: deps.platform ?? UPDATE_PLATFORM,
        });
        const version = currentVersion();
        if (version) params.set("current_version", version);
        if (deps.clientId) params.set("client_id", deps.clientId);
        if (options.allowDowngrade) params.set("allow_downgrade", "true");
        const url = `${base}/api/v1/system/updates/check?${params.toString()}`;
        const fetchFn = deps.fetchFn ?? fetch;
        const timeoutMs = deps.timeoutMs ?? 8_000;
        const attempts = Math.max(1, deps.maxCheckAttempts ?? 3);
        const baseDelay = Math.max(0, deps.retryBaseDelayMs ?? 400);
        const sleep = deps.sleep ?? defaultSleep;

        let lastError = "network_error";
        let lastStatus: number | undefined;
        for (let attempt = 1; attempt <= attempts; attempt += 1) {
            const controller = new AbortController();
            const timer = setTimeout(() => controller.abort(), timeoutMs);
            try {
                const response = await fetchFn(url, {
                    method: "GET",
                    headers: { Accept: "application/json", "Cache-Control": "no-cache" },
                    signal: controller.signal,
                });
                lastStatus = response.status;
                if (!response.ok) {
                    lastError = `http_${response.status}`;
                    // 4xx (exceto timeout/too many requests) não melhora com retry.
                    if (response.status >= 400 && response.status < 500 && response.status !== 408 && response.status !== 429) {
                        return { ok: false, error: lastError, httpStatus: response.status };
                    }
                    throw new Error(lastError);
                }
                const payload = (await response.json()) as CheckResponse;
                if (!payload || typeof payload !== "object" || typeof payload.status !== "string") {
                    return { ok: false, error: "invalid_response" };
                }
                return { ok: true, response: payload };
            } catch (error) {
                const detail = error instanceof Error ? (error.message || "network_error") : "network_error";
                // Código técnico normalizado: detalhes de rede (hosts, portas,
                // stack) ficam só no log, nunca no estado exibido ao usuário.
                lastError = controller.signal.aborted
                    ? "timeout"
                    : /^http_\d+$/.test(detail)
                      ? detail
                      : detail.startsWith("invalid_response")
                        ? "invalid_response"
                        : "network_error";
                log("info", "updater", `consulta falhou (${detail})`);
                if (attempt < attempts) {
                    const delay = baseDelay * 2 ** (attempt - 1);
                    log("info", "updater", `consulta falhou (${lastError}); retry ${attempt}/${attempts - 1} em ${delay}ms`);
                    if (delay > 0) await sleep(delay);
                }
            } finally {
                clearTimeout(timer);
            }
        }
        return { ok: false, error: lastError, httpStatus: lastStatus };
    }

    function applyCheckResponse(response: CheckResponse, channel: "stable" | "beta", fromCache = false): UpdateState {
        const checkedAt = response.checked_at ?? new Date().toISOString();
        const base = {
            currentVersion: currentVersion(),
            channel: response.channel || channel,
            checkedAt,
            fromCache,
            progress: 0,
        };
        if (response.status === "up_to_date") {
            return set({
                ...base,
                status: "up-to-date",
                version: response.latest_version ?? null,
                error: null,
                errorCode: null,
                mandatory: false,
                notes: [],
                reason: response.reason ?? "up_to_date",
                release: null,
            });
        }
        if (response.status === "update_available" || response.status === "mandatory_update") {
            const release = response.release;
            if (!release || typeof release !== "object") {
                return set({
                    ...base,
                    status: "error",
                    error: FRIENDLY_INVALID_PACKAGE,
                    errorCode: "release_missing",
                    reason: "release_missing",
                    release: null,
                });
            }
            return set({
                ...base,
                status: "available",
                version: release.version || response.latest_version || null,
                error: null,
                errorCode: null,
                mandatory: Boolean(
                    release.mandatory === true ||
                        response.mandatory === true ||
                        response.status === "mandatory_update",
                ),
                notes: Array.isArray(release.notes) ? release.notes : [],
                reason: response.reason ?? "new_version",
                release,
            });
        }
        if (response.status === "incompatible") {
            return set({
                ...base,
                status: "incompatible",
                version: response.latest_version ?? null,
                error: FRIENDLY_INCOMPATIBLE,
                errorCode: response.reason ?? "incompatible",
                reason: response.reason ?? "incompatible",
                release: null,
            });
        }
        if (response.status === "invalid_package") {
            return set({
                ...base,
                status: "error",
                version: response.latest_version ?? null,
                error: FRIENDLY_INVALID_PACKAGE,
                errorCode: "invalid_package",
                reason: response.reason ?? "package_invalid",
                release: null,
            });
        }
        // unavailable (manifesto ausente, release não publicada, etc.)
        return set({
            ...base,
            status: "error",
            version: null,
            error: FRIENDLY_CHECK_FAILED,
            errorCode: response.reason ?? "unavailable",
            reason: response.reason ?? "unavailable",
            release: null,
        });
    }

    async function checkForUpdates(
        options: { channelOverride?: "stable" | "beta"; allowDowngrade?: boolean } = {},
    ): Promise<UpdateState> {
        if (activeCheck) return activeCheck;
        if (
            state.status === "downloading" ||
            state.status === "verifying" ||
            state.status === "preparing" ||
            state.status === "installing" ||
            state.status === "ready"
        ) {
            return get();
        }
        const channel = options.channelOverride ?? forcedChannel ?? currentChannel();
        set({
            status: "checking",
            progress: 0,
            error: null,
            errorCode: null,
            currentVersion: currentVersion(),
            channel,
        });
        log("info", "updater", `verificando atualizações (canal ${channel})…`);
        activeCheck = (async () => {
            const outcome = await requestCheck(channel, { allowDowngrade: options.allowDowngrade });
            if (outcome.ok && outcome.response) {
                const response = outcome.response;
                if (
                    response.status === "up_to_date" ||
                    response.status === "update_available" ||
                    response.status === "mandatory_update"
                ) {
                    await writeCache(channel, response);
                }
                const result = applyCheckResponse(response, channel, false);
                if (result.status === "available" && deps.autoDownload && result.release) {
                    void downloadUpdate();
                }
                return result;
            }

            log("warn", "updater", `consulta falhou: ${outcome.error ?? "desconhecido"}`);
            const cached = await readCache(channel);
            if (cached) {
                const cachedRelease = cached.release;
                const version = currentVersion();
                const isNewer =
                    cachedRelease &&
                    typeof cachedRelease.version === "string" &&
                    (version === null ||
                        options.allowDowngrade
                        ? true
                        : compareSemver(cachedRelease.version, version) > 0);
                if (
                    cachedRelease &&
                    isNewer &&
                    (cached.status === "update_available" || cached.status === "mandatory_update")
                ) {
                    log("info", "updater", `usando última consulta válida em cache (${cachedRelease.version})`);
                    return applyCheckResponse(cached, channel, true);
                }
            }
            return set({
                currentVersion: currentVersion(),
                channel,
                status: "error",
                version: null,
                progress: 0,
                error: FRIENDLY_CHECK_FAILED,
                errorCode: outcome.error ?? "check_failed",
                reason: outcome.error ?? "check_failed",
                release: null,
                checkedAt: new Date().toISOString(),
            });
        })();
        try {
            return await activeCheck;
        } finally {
            activeCheck = null;
        }
    }

    async function downloadUpdate(): Promise<UpdateState> {
        if (activeDownload) return activeDownload;
        const release = state.release;
        if (!release || state.status !== "available") return get();
        const base = baseUrl();
        if (!isAllowedPackageUrl(release.url, base)) {
            log("warn", "updater", `URL de pacote recusada: ${release.url}`);
            return set({
                status: "error",
                error: FRIENDLY_INVALID_PACKAGE,
                errorCode: "package_url_invalid",
                reason: "package_url_invalid",
            });
        }
        const expectedSha = normalizeSha(release.sha256);
        if (!isValidSha(expectedSha) || typeof release.size_bytes !== "number" || release.size_bytes <= 0) {
            return set({
                status: "error",
                error: FRIENDLY_INVALID_PACKAGE,
                errorCode: "package_metadata_invalid",
                reason: "package_metadata_invalid",
            });
        }
        if (release.platforms && Array.isArray(release.platforms) && release.platforms.length > 0) {
            const platform = deps.platform ?? UPDATE_PLATFORM;
            if (!release.platforms.includes(platform)) {
                return set({
                    status: "incompatible",
                    error: FRIENDLY_INCOMPATIBLE,
                    errorCode: "platform_unsupported",
                    reason: "platform_unsupported",
                });
            }
        }

        const dir = downloadDirectory();
        const target = path.join(dir, safeFileName(release.version, expectedSha));
        const part = `${target}.part`;

        activeDownload = (async () => {
            try {
                set({ status: "downloading", progress: 0, error: null, errorCode: null, reason: null });
                log("info", "updater", `baixando v${release.version}…`);

                // Retomada segura: arquivo completo e íntegro já existente não
                // precisa ser baixado de novo (reinício do app, retry de instalação).
                let alreadyComplete = false;
                try {
                    const stat = await fs.stat(target);
                    if (stat.isFile() && stat.size === release.size_bytes) {
                        const existingSha = await hashFile(target);
                        alreadyComplete = existingSha === expectedSha;
                    }
                } catch {
                    alreadyComplete = false;
                }

                if (!alreadyComplete) {
                    await fs.mkdir(dir, { recursive: true });
                    try {
                        await fs.unlink(part);
                    } catch {
                        /* parte antiga não existe */
                    }
                    const fetchFn = deps.fetchFn ?? fetch;
                    const controller = new AbortController();
                    const idleTimeout = Math.max(1_000, deps.downloadIdleTimeoutMs ?? 30_000);
                    let idleTimer: ReturnType<typeof setTimeout> | null = null;
                    const resetIdle = () => {
                        if (idleTimer) clearTimeout(idleTimer);
                        idleTimer = setTimeout(() => controller.abort(), idleTimeout);
                    };
                    try {
                        resetIdle();
                        const response = await fetchFn(release.url, {
                            method: "GET",
                            headers: { Accept: "application/octet-stream" },
                            signal: controller.signal,
                        });
                        if (!response.ok) throw new Error(`http_${response.status}`);
                        const totalBytes =
                            typeof release.size_bytes === "number" && release.size_bytes > 0
                                ? release.size_bytes
                                : Number(response.headers?.get?.("content-length") ?? 0) || 0;
                        const handle = await fs.open(part, "w");
                        let written = 0;
                        try {
                            const body: any = (response as any).body;
                            if (body && typeof body.getReader === "function") {
                                const reader = body.getReader();
                                // eslint-disable-next-line no-constant-condition
                                while (true) {
                                    const { done, value } = await reader.read();
                                    if (done) break;
                                    resetIdle();
                                    const chunk = Buffer.from(value);
                                    if (chunk.length === 0) continue;
                                    await handle.write(chunk);
                                    written += chunk.length;
                                    const percent =
                                        totalBytes > 0
                                            ? Math.min(99, Math.floor((written / totalBytes) * 100))
                                            : 0;
                                    set({ status: "downloading", progress: percent });
                                }
                            } else {
                                const buffer = Buffer.from(await response.arrayBuffer());
                                await handle.write(buffer);
                                written = buffer.length;
                                set({ status: "downloading", progress: 99 });
                            }
                        } finally {
                            await handle.close();
                        }
                        if (written !== release.size_bytes) {
                            throw Object.assign(new Error("download_interrupted"), {
                                code: "download_interrupted",
                            });
                        }
                        await fs.rename(part, target);
                    } catch (error) {
                        if (idleTimer) clearTimeout(idleTimer);
                        try {
                            await fs.unlink(part);
                        } catch {
                            /* nada a limpar */
                        }
                        throw error;
                    } finally {
                        if (idleTimer) clearTimeout(idleTimer);
                    }
                }

                set({ status: "verifying", progress: 100, error: null, errorCode: null });
                log("info", "updater", `verificando integridade de v${release.version}…`);
                let stat;
                try {
                    stat = await fs.stat(target);
                } catch {
                    throw Object.assign(new Error("file_missing"), { code: "file_missing" });
                }
                if (stat.size !== release.size_bytes) {
                    await fs.unlink(target).catch(() => undefined);
                    throw Object.assign(new Error("size_mismatch"), { code: "size_mismatch" });
                }
                const digest = await hashFile(target);
                if (digest !== expectedSha) {
                    await fs.unlink(target).catch(() => undefined);
                    throw Object.assign(new Error("hash_mismatch"), { code: "hash_mismatch" });
                }
                const signature = await verifyPackageSignature(
                    target,
                    release,
                    deps.trustedKeys ?? {},
                );
                if (!signature.ok) {
                    await fs.unlink(target).catch(() => undefined);
                    throw Object.assign(new Error(signature.reason ?? "signature_invalid"), {
                        code: signature.reason ?? "signature_invalid",
                    });
                }

                set({ status: "preparing", progress: 100, error: null, errorCode: null, reason: null });
                return set({ status: "ready", progress: 100, error: null, errorCode: null, reason: null });
            } catch (error) {
                const integrityCodes = new Set([
                    "size_mismatch",
                    "hash_mismatch",
                    "signature_invalid",
                    "signature_key_unknown",
                    "signature_missing",
                    "signature_alg_unsupported",
                ]);
                const rawCode =
                    (error as { code?: string })?.code ??
                    (error instanceof Error ? error.message.split(":")[0] : "");
                const code = integrityCodes.has(rawCode)
                    ? rawCode
                    : /^http_\d+$/.test(rawCode)
                      ? rawCode
                      : "download_interrupted";
                const isIntegrity = integrityCodes.has(code);
                log(
                    "warn",
                    "updater",
                    `download/verificação falhou: ${code} (${error instanceof Error ? error.message : String(error)})`,
                );
                return set({
                    status: "error",
                    progress: 0,
                    error: isIntegrity ? FRIENDLY_INTEGRITY_FAILED : FRIENDLY_DOWNLOAD_FAILED,
                    errorCode: code,
                    reason: code,
                });
            }
        })();
        try {
            return await activeDownload;
        } finally {
            activeDownload = null;
        }
    }

    async function installUpdate(): Promise<{ ok: boolean; error?: string }> {
        if (state.status !== "ready" && state.status !== "preparing") {
            return { ok: false, error: FRIENDLY_INSTALL_FAILED };
        }
        const release = state.release;
        if (!release) return { ok: false, error: FRIENDLY_INSTALL_FAILED };
        const expectedSha = normalizeSha(release.sha256);
        const target = path.join(downloadDirectory(), safeFileName(release.version, expectedSha));
        set({ status: "installing", error: null, errorCode: null });
        log("info", "updater", `instalando v${release.version}…`);
        try {
            // Reverifica antes de executar: o arquivo pode ter sido trocado
            // entre a verificação e o clique em "Reiniciar e instalar".
            const stat = await fs.stat(target);
            if (stat.size !== release.size_bytes) throw new Error("size_mismatch");
            const digest = await hashFile(target);
            if (digest !== expectedSha) throw new Error("hash_mismatch");
            const signature = await verifyPackageSignature(target, release, deps.trustedKeys ?? {});
            if (!signature.ok) throw new Error(signature.reason ?? "signature_invalid");

            // Windows: exige Authenticode válido (assinatura + cadeia confiável)
            // e publisher esperado antes de executar o instalador baixado.
            const expectedPublishers =
                deps.expectedPublishers ?? defaultExpectedPublishers();
            const authenticode = await (deps.verifyAuthenticode ?? defaultVerifyAuthenticode)(
                target,
                expectedPublishers,
            );
            if (!authenticode.ok) {
                throw new Error(authenticode.reason ?? "authenticode_invalid");
            }

            if (deps.launchInstaller) {
                await deps.launchInstaller(target);
            } else {
                await new Promise<void>((resolve, reject) => {
                    const child = spawn(target, [], { detached: true, stdio: "ignore" });
                    child.once("error", reject);
                    child.once("spawn", () => resolve());
                    child.unref();
                });
            }
            if (deps.quit) deps.quit();
            else {
                try {
                    app.quit();
                } catch {
                    /* ambiente de teste sem app real */
                }
            }
            return { ok: true };
        } catch (error) {
            const code = error instanceof Error ? error.message : String(error);
            log("warn", "updater", `instalação falhou: ${code}`);
            set({
                status: "error",
                error: FRIENDLY_INSTALL_FAILED,
                errorCode: "install_failed",
                reason: code,
            });
            return { ok: false, error: FRIENDLY_INSTALL_FAILED };
        }
    }

    async function rollbackToStable(): Promise<UpdateState> {
        log("info", "updater", "solicitando rollback para o canal estável…");
        forcedChannel = "stable";
        // Permite sair de "ready" de uma versão beta com problema e voltar
        // para o release estável publicado no servidor.
        if (state.status === "ready" || state.status === "installing") {
            set({ status: "idle", version: null, progress: 0, error: null, errorCode: null, release: null });
        }
        return checkForUpdates({ channelOverride: "stable", allowDowngrade: true });
    }

    return {
        get,
        set,
        subscribe,
        configure,
        checkForUpdates,
        downloadUpdate,
        installUpdate,
        rollbackToStable,
        currentVersion,
        currentChannel,
    };
}

export type UpdateManager = ReturnType<typeof createUpdateManager>;

/**
 * Chaves públicas confiáveis para a assinatura do instalador (`release.signature`).
 * A chave privada correspondente vive FORA do repositório (máquina/cofre de
 * quem publica) e é usada por `scripts/updates/generate-updates-store.mjs`.
 * Formato: SPKI DER em base64 (ou PEM) indexado pelo `key_id`.
 */
export const DEFAULT_TRUSTED_KEYS: Record<string, string> = {
    "ota-2027-1":
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE1MDRutsIADEmdSe2aWvUqsud7z/URUgpjel7ihane/FruScuKW6e9/kLw7AuITEIG/cEM+t4hDq07HdTqA0ygw==",
};

/**
 * Publishers Authenticode aceitos por padrão. O certificado de code signing
 * do GasFlow precisa ter Subject ou CN iguais a um destes valores. Pode ser
 * sobrescrito por `GASFLOW_WINDOWS_PUBLISHER` (lista separada por `;`).
 */
export const DEFAULT_EXPECTED_PUBLISHERS: string[] = ["GasFlow"];

export function defaultExpectedPublishers(): string[] {
    const raw = String(process.env.GASFLOW_WINDOWS_PUBLISHER ?? "").trim();
    if (!raw) return DEFAULT_EXPECTED_PUBLISHERS;
    const parsed = raw
        .split(";")
        .map((item) => item.trim())
        .filter(Boolean);
    return parsed.length > 0 ? parsed : DEFAULT_EXPECTED_PUBLISHERS;
}

export function getAppVersion(): string | null {
    try {
        const getVersion = (app as unknown as { getVersion?: () => string }).getVersion;
        if (typeof getVersion !== "function") return null;
        const version = getVersion.call(app);
        return typeof version === "string" && version.length > 0 ? version : null;
    } catch {
        return null;
    }
}

const updateManager = createUpdateManager({
    appVersion: getAppVersion,
    channel: () => {
        try {
            const configured = (globalThis as any).__gasflowUpdateChannel;
            return typeof configured === "function" ? configured() : "latest";
        } catch {
            return "latest";
        }
    },
    baseUrl: () => {
        try {
            const configured = (globalThis as any).__gasflowUpdateBaseUrl;
            return typeof configured === "function" ? configured() : "http://localhost:8000";
        } catch {
            return "http://localhost:8000";
        }
    },
    trustedKeys: DEFAULT_TRUSTED_KEYS,
    log: (level, scope, message) => logLine(level, scope, message),
});

let ipcRegistered = false;
let checkTimer: ReturnType<typeof setInterval> | null = null;
let autoUpdateInitialized = false;

function errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : String(error);
}

function broadcastUpdateState(manager: UpdateManager = updateManager): void {
    try {
        for (const win of BrowserWindow.getAllWindows()) {
            if (!win.isDestroyed()) win.webContents.send("update:state", manager.get());
        }
    } catch (error) {
        logLine("warn", "updater", `broadcast falhou: ${errorMessage(error)}`);
    }
}

export function registerUpdateIpc(customManager?: UpdateManager): void {
    if (ipcRegistered) return;
    ipcRegistered = true;
    const manager = customManager ?? updateManager;
    ipcMain.handle("update:check", async () => {
        try {
            const state = await manager.checkForUpdates();
            return { ok: true, state };
        } catch (error) {
            logLine("warn", "updater", `check falhou: ${errorMessage(error)}`);
            return { ok: false, error: FRIENDLY_CHECK_FAILED };
        }
    });
    ipcMain.handle("update:install", async () => {
        try {
            return await manager.installUpdate();
        } catch (error) {
            logLine("warn", "updater", `install falhou: ${errorMessage(error)}`);
            return { ok: false, error: FRIENDLY_INSTALL_FAILED };
        }
    });
    ipcMain.handle("update:rollback", async () => {
        try {
            const state = await manager.rollbackToStable();
            return { ok: true, state };
        } catch (error) {
            logLine("warn", "updater", `rollback falhou: ${errorMessage(error)}`);
            return { ok: false, error: FRIENDLY_CHECK_FAILED };
        }
    });
    ipcMain.handle("update:state", async () => ({
        ...manager.get(),
        currentVersion: manager.currentVersion(),
        channel: manager.currentChannel(),
    }));
    ipcMain.handle("update:info", async () => ({
        currentVersion: manager.currentVersion(),
        channel: manager.currentChannel(),
    }));
}

/**
 * Liga o auto-update próprio. Só atua com app empacotado (dev não tem release).
 * Idempotente: chamado em cada did-finish-load, mas o interval é único.
 */
export function setupAutoUpdate(
    getChannel?: () => string | undefined,
    getBaseUrl?: () => string | undefined,
): void {
    if (!app.isPackaged) {
        logLine("info", "updater", "app não empacotado — auto-update desligado (dev)");
        return;
    }
    const channelFn = () => normalizeChannel(getChannel?.());
    const baseFn = () => getBaseUrl?.() || "http://localhost:8000";
    updateManager.configure({
        appVersion: getAppVersion,
        channel: channelFn,
        baseUrl: baseFn,
        trustedKeys: DEFAULT_TRUSTED_KEYS,
        expectedPublishers: defaultExpectedPublishers(),
        autoDownload: true,
        launchInstaller: async (installerPath: string) => {
            await new Promise<void>((resolve, reject) => {
                const child = spawn(installerPath, [], { detached: true, stdio: "ignore" });
                child.once("error", reject);
                child.once("spawn", () => resolve());
                child.unref();
            });
        },
        quit: () => {
            try {
                app.quit();
            } catch {
                /* noop */
            }
        },
    });
    // setupAutoUpdate é chamado a cada did-finish-load; reconfigure as funções
    // acima, mas assine o broadcast e crie os timers só uma vez.
    if (autoUpdateInitialized) return;
    autoUpdateInitialized = true;
    updateManager.subscribe(() => broadcastUpdateState(updateManager));

    setTimeout(() => {
        updateManager.checkForUpdates().catch((error: unknown) => {
            logLine("warn", "updater", `checagem inicial falhou: ${errorMessage(error)}`);
        });
    }, 15_000);

    if (checkTimer === null) {
        checkTimer = setInterval(
            () => {
                const status = updateManager.get().status;
                if (
                    status === "downloading" ||
                    status === "verifying" ||
                    status === "preparing" ||
                    status === "ready" ||
                    status === "installing"
                ) {
                    return;
                }
                updateManager.checkForUpdates().catch(() => undefined);
            },
            6 * 60 * 60 * 1000,
        );
    }
}
