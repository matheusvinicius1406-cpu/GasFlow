"use strict";
/**
 * Proteção das credenciais do Desktop.
 *
 * Problema encontrado na auditoria: `settings.json` guardava `gasflowToken`,
 * `backendAdminPassword`, `waApiKey` e `relayToken` em **texto puro**, e a senha
 * do admin ainda era escrita em `LOGIN.txt`, no mesmo diretório, legível por
 * qualquer processo do usuário. Qualquer backup do perfil, sincronização de
 * pasta ou leitura casual entrega todos os segredos.
 *
 * Solução: os segredos saem do `settings.json` e vão para `secrets.bin`,
 * cifrado pelo `safeStorage` do Electron (DPAPI no Windows). O `settings.json`
 * continua legível e não-sensível.
 *
 * Por que a criptografia é injetada (`SecretCrypto`) em vez de importar o
 * Electron aqui: estes caminhos precisam ser testáveis sem GUI, e um teste não
 * deve depender de um chaveiro do sistema operacional.
 *
 * O que este módulo **não** faz: autenticar ninguém. `safeStorage` protege o
 * segredo em repouso; a autenticação continua sendo do servidor (JWT) — é
 * exatamente o erro que a documentação do Electron alerta para não cometer.
 */
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.LOGIN_NOTICE_TEXT = exports.SECRETS_FILENAME = exports.SECRET_FIELDS = void 0;
exports.secretsPath = secretsPath;
exports.readSecrets = readSecrets;
exports.writeSecrets = writeSecrets;
exports.stripPlaintextSecrets = stripPlaintextSecrets;
exports.extractPlaintextSecrets = extractPlaintextSecrets;
const path = __importStar(require("node:path"));
/** Nome dos campos sensíveis tratados por este módulo. */
exports.SECRET_FIELDS = [
    "gasflowToken",
    "backendAdminPassword",
    "waApiKey",
    "relayToken",
    // Credenciais de serviço INDEPENDENTES da chave WhatsApp (menor privilégio):
    // o agente de impressão e o relay de localização não herdam `waApiKey`.
    "printServiceKey",
    "relayServiceKey",
    // Credencial de serviço do AGENTE de integrações (escopo integration.agent):
    // única identidade que recebe auth_config cifrado do backend para scraping.
    "agentServiceKey",
    // Credencial de DISPOSITIVO (modo central): emitida pelo administrador do
    // Home Server, nunca gerada nesta máquina. Substitui as chaves locais
    // quando o Desktop é cliente do servidor central.
    "deviceServiceKey",
];
/** Arquivo onde ficam os segredos cifrados (ao lado do settings.json). */
exports.SECRETS_FILENAME = "secrets.bin";
function secretsPath(userData) {
    return path.join(userData, exports.SECRETS_FILENAME);
}
/** Formato do arquivo: `{ "<campo>": "<base64>", ... }`. */
function parseSecretsFile(raw) {
    if (!raw)
        return {};
    try {
        const parsed = JSON.parse(raw);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
            return {};
        const out = {};
        for (const [key, value] of Object.entries(parsed)) {
            if (typeof value === "string" && value.length > 0)
                out[key] = value;
        }
        return out;
    }
    catch {
        // Arquivo corrompido: melhor perder o segredo (reauth) que travar o app.
        return {};
    }
}
/**
 * Lê os segredos cifrados e devolve o mapa em claro.
 *
 * Devolve `{}` quando o armazenamento seguro não está disponível ou o arquivo
 * não existe — nunca lança, porque o boot do app não pode depender disso.
 */
function readSecrets(userData, crypto, io) {
    if (!crypto.isAvailable())
        return {};
    const file = secretsPath(userData);
    if (!io.exists(file))
        return {};
    const stored = parseSecretsFile(io.readText(file));
    const out = {};
    for (const field of exports.SECRET_FIELDS) {
        const encoded = stored[field];
        if (!encoded)
            continue;
        try {
            const plain = crypto.decrypt(encoded);
            if (plain)
                out[field] = plain;
        }
        catch {
            // Segredo de outra máquina/usuário (DPAPI é por perfil): descarta só ele.
        }
    }
    return out;
}
/**
 * Grava os segredos cifrados e devolve `true` em caso de sucesso.
 *
 * Campos vazios são removidos do arquivo (não grava ciphertext de string vazia).
 */
function writeSecrets(userData, secrets, crypto, io) {
    if (!crypto.isAvailable())
        return false;
    const payload = {};
    for (const field of exports.SECRET_FIELDS) {
        const value = secrets[field];
        if (typeof value === "string" && value.length > 0) {
            payload[field] = crypto.encrypt(value);
        }
    }
    try {
        io.writeText(secretsPath(userData), JSON.stringify(payload));
        return true;
    }
    catch {
        return false;
    }
}
/**
 * Remove os segredos em claro do objeto de configuração.
 *
 * `blocked=true` significa: havia segredo em texto puro, o armazenamento seguro
 * não está disponível e — por isso — o valor foi **mantido** onde já estava.
 * Apagar sem conseguir cifrar deixaria o usuário sem acesso; manter é o mal
 * menor, mas o chamador deve registrar o aviso.
 */
function stripPlaintextSecrets(settings, cryptoAvailable) {
    const next = { ...settings };
    let changed = false;
    let blocked = false;
    for (const field of exports.SECRET_FIELDS) {
        const value = next[field];
        if (typeof value !== "string" || value.length === 0)
            continue;
        if (cryptoAvailable) {
            delete next[field];
            changed = true;
        }
        else {
            blocked = true;
        }
    }
    return { settings: next, changed, blocked };
}
/** Extrai os segredos presentes em claro na configuração. */
function extractPlaintextSecrets(settings) {
    const out = {};
    for (const field of exports.SECRET_FIELDS) {
        const value = settings[field];
        if (typeof value === "string" && value.length > 0)
            out[field] = value;
    }
    return out;
}
/**
 * Conteúdo do `LOGIN.txt` **sem a senha**.
 *
 * Antes o arquivo trazia a senha do admin em texto puro. Ele existia para o
 * operador descobrir a senha gerada no primeiro boot — isso agora é feito uma
 * única vez na tela de configurações, a partir do armazenamento seguro.
 */
exports.LOGIN_NOTICE_TEXT = "GasFlow Desktop\n\n" +
    "A senha do painel não é mais gravada em disco em texto puro.\n" +
    "Use o botão \"Mostrar senha do painel\" nas configurações do app\n" +
    "(disponível após desbloquear o cofre local do Windows).\n";
//# sourceMappingURL=secrets-store.js.map