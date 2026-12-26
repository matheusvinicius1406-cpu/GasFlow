"use strict";
var __importDefault = (this && this.__importDefault) || function (mod) {
    return (mod && mod.__esModule) ? mod : { "default": mod };
};
Object.defineProperty(exports, "__esModule", { value: true });
exports.logger = void 0;
exports.setRendererSender = setRendererSender;
exports.logLine = logLine;
const electron_log_1 = __importDefault(require("electron-log"));
/**
 * Logger do main process: escreve em electron-log (arquivo em userData) e
 * espelha cada linha para o renderer via webContents (console de logs da UI).
 */
// Em execuções sem terminal (atalho, empacotado, processo pai encerrado), o
// stdout/stderr pode ser um pipe fechado. O console do Node emite EPIPE nesse
// caso e, sem tratamento, o Electron mostra "A JavaScript error occurred in
// the main process". O log em arquivo continua sendo gravado normalmente.
function silenceBrokenStream(stream) {
    if (!stream || typeof stream.on !== "function")
        return;
    stream.on("error", (err) => {
        if (err?.code === "EPIPE" || err?.code === "EIO" || err?.code === "ERR_STREAM_DESTROYED")
            return;
        // Erros de console nunca devem derrubar o processo principal.
    });
}
silenceBrokenStream(process.stdout);
silenceBrokenStream(process.stderr);
// Sem TTY não há console útil: desliga só o transporte de console do
// electron-log (o arquivo em userData permanece). Também protege contra uma
// exceção síncrona de console em qualquer ambiente.
const consoleTransport = electron_log_1.default.transports?.console;
if (consoleTransport) {
    if (!process.stdout?.isTTY)
        consoleTransport.level = false;
    const originalWrite = consoleTransport.writeFn;
    if (typeof originalWrite === "function") {
        consoleTransport.writeFn = (options) => {
            try {
                originalWrite.call(consoleTransport, options);
            }
            catch {
                /* console indisponível: o arquivo de log já recebeu a linha */
            }
        };
    }
}
let send = null;
/** Registra a função que entrega linhas ao renderer (chamado no webContents did-finish-load). */
function setRendererSender(fn) {
    send = fn;
}
function logLine(level, scope, message) {
    const text = `[${new Date().toISOString()}] [${scope}] ${message}`;
    if (level === "error")
        electron_log_1.default.error(text);
    else if (level === "warn")
        electron_log_1.default.warn(text);
    else
        electron_log_1.default.info(text);
    send?.("gasflow:log", { level, scope, message: text, ts: Date.now() });
}
exports.logger = {
    info: (scope, message) => logLine("info", scope, message),
    warn: (scope, message) => logLine("warn", scope, message),
    error: (scope, message) => logLine("error", scope, message),
};
//# sourceMappingURL=logger.js.map