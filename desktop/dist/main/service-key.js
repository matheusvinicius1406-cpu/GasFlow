"use strict";
/**
 * Geração das credenciais de SERVIÇO do Desktop (impressão e relay).
 *
 * Antes estas chaves vinham de `generateKey()` em `config.ts`, que combinava
 * `Math.random()` com `Date.now()`: ~52 bits de estado do PRNG do V8, sem
 * garantia criptográfica e com formato previsível. Uma credencial de máquina
 * é um segredo de autenticação — precisa da mesma entropia de uma chave de
 * API.
 *
 * Aqui a fonte é `node:crypto.randomBytes(32)` (CSPRNG do sistema operacional:
 * `BCryptGenRandom` no Windows, `getrandom(2)`/`/dev/urandom` no Linux,
 * `SecRandomCopyBytes` no macOS). 32 bytes = 256 bits, codificados em base64url
 * sem padding (43 caracteres), que atravessa header HTTP e JSON sem escape.
 *
 * Só é importado pelo main process (`config.ts`). O renderer não tem acesso a
 * `node:crypto` (contextIsolation + sandbox), então não existe caminho para a
 * UI gerar ou ler segredos.
 *
 * Chaves geradas por versões antigas (`print-...`, `relay-...`) continuam
 * válidas: a migração não regera um segredo já registrado no servidor, porque
 * isso produziria 401. A rotação é operação administrativa explícita.
 */
Object.defineProperty(exports, "__esModule", { value: true });
exports.SERVICE_KEY_PATTERN = exports.SERVICE_KEY_ENTROPY_BYTES = void 0;
exports.generateServiceKey = generateServiceKey;
exports.isServiceKey = isServiceKey;
const node_crypto_1 = require("node:crypto");
/** 32 bytes = 256 bits de entropia. */
exports.SERVICE_KEY_ENTROPY_BYTES = 32;
/** base64url de 32 bytes, sem padding: exatamente 43 caracteres. */
exports.SERVICE_KEY_PATTERN = /^[A-Za-z0-9_-]{43}$/;
/** Gera uma credencial de serviço criptograficamente segura. */
function generateServiceKey() {
    return (0, node_crypto_1.randomBytes)(exports.SERVICE_KEY_ENTROPY_BYTES).toString("base64url");
}
/** Valida o formato de uma chave provisionada (ex.: colada no app). */
function isServiceKey(value) {
    return typeof value === "string" && exports.SERVICE_KEY_PATTERN.test(value);
}
//# sourceMappingURL=service-key.js.map